"""Modèles d'e-mails, règles de relance, file d'attente, et désabonnement (public)."""
import hmac
import html
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.demo import reset
from app.deps import get_current_user, require_roles
from app.models import (
    AutomationRule, Consent, Contact, EmailStatus, EmailTemplate, Role, ScheduledEmail, Trigger, User,
)
from app.routers.contacts import get_visible_contact
from app.schemas import Limit, Offset, text
from app.services.automation import blocked_reason, cancel_pending_marketing, deliver, plan, send_due
from app.services.consent import set_consent
from app.services.mailer import Mailer, mail_problem, render, unknown_variables

router = APIRouter(prefix="/emails", tags=["E-mails et relances"])
public = APIRouter(tags=["Public"])
can_manage = require_roles(Role.MANAGER)


# ---------- Schémas ----------

class TemplateIn(BaseModel):
    """Variables permises : {{first_name}}, {{full_name}}, {{company}}."""
    name: text(100, 2)
    subject_fr: text(200)
    body_fr: text(10_000)
    subject_en: text(200)
    body_en: text(10_000)
    is_marketing: bool = True

    @model_validator(mode="after")
    def only_known_variables(self):
        if unknown := unknown_variables(self.subject_fr, self.body_fr, self.subject_en, self.body_en):
            raise ValueError("Variable inconnue : " + ", ".join(unknown))
        return self


class TemplateOut(TemplateIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class Preview(BaseModel):
    subject: str
    text: str
    html: str


class RuleIn(BaseModel):
    name: text(100, 2)
    trigger: Trigger
    delay_days: Annotated[int, Field(ge=0, le=730)]
    template_id: int
    is_active: bool = False


class RuleOut(RuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class EmailOut(BaseModel):
    id: int
    contact_id: int
    contact_name: str
    template_name: str
    rule_name: str | None
    status: EmailStatus
    send_at: datetime
    sent_at: datetime | None
    attempts: int
    last_error: str | None


class EmailPage(BaseModel):
    total: int
    items: list[EmailOut]


class RunResult(BaseModel):
    planned: int
    sent: int
    cancelled: int
    postponed: int
    failed: int


class ManualIn(BaseModel):
    template_id: int


# ---------- Modèles ----------

async def _get(session: AsyncSession, model, item_id: int, label: str):
    item = await session.get(model, item_id)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} introuvable")
    return item


async def _save(session: AsyncSession, message: str):
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message)


@router.get("/templates", response_model=list[TemplateOut])
async def list_templates(_: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    return (await session.scalars(select(EmailTemplate).order_by(EmailTemplate.name))).all()


@router.post("/templates", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
async def create_template(data: TemplateIn, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    template = EmailTemplate(**data.model_dump())
    session.add(template)
    await _save(session, "Un modèle porte déjà ce nom")
    return template


@router.put("/templates/{template_id}", response_model=TemplateOut)
async def update_template(template_id: int, data: TemplateIn, _: User = Depends(can_manage),
                          session: AsyncSession = Depends(get_session)):
    template = await _get(session, EmailTemplate, template_id, "Modèle")
    for field, value in data.model_dump().items():
        setattr(template, field, value)
    await _save(session, "Un modèle porte déjà ce nom")
    return template


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(template_id: int, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    await session.delete(await _get(session, EmailTemplate, template_id, "Modèle"))
    await _save(session, "Ce modèle sert à une règle ou à des e-mails déjà envoyés : il ne peut pas être supprimé")


@router.get("/templates/{template_id}/preview", response_model=Preview)
async def preview_template(template_id: int, language: Literal["fr", "en"] = "fr", _: User = Depends(get_current_user),
                           session: AsyncSession = Depends(get_session)):
    """L'e-mail tel qu'un client fictif le recevrait."""
    template = await _get(session, EmailTemplate, template_id, "Modèle")
    example = Contact(full_name="Hélène Tremblay", email="helene@example.com", language=language, unsubscribe_token="exemple")
    return render(template, example, language)


# ---------- Règles ----------

@router.get("/rules", response_model=list[RuleOut])
async def list_rules(_: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    return (await session.scalars(select(AutomationRule).order_by(AutomationRule.name))).all()


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(data: RuleIn, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    await _get(session, EmailTemplate, data.template_id, "Modèle")
    rule = AutomationRule(**data.model_dump())
    session.add(rule)
    await _save(session, "Une règle porte déjà ce nom")
    return rule


@router.put("/rules/{rule_id}", response_model=RuleOut)
async def update_rule(rule_id: int, data: RuleIn, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    rule = await _get(session, AutomationRule, rule_id, "Règle")
    await _get(session, EmailTemplate, data.template_id, "Modèle")
    for field, value in data.model_dump().items():
        setattr(rule, field, value)
    await _save(session, "Une règle porte déjà ce nom")
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: int, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    await session.delete(await _get(session, AutomationRule, rule_id, "Règle"))
    await session.commit()


# ---------- File d'attente et envoi ----------

async def _load_out(session: AsyncSession, *where, limit=None, offset=None) -> list[EmailOut]:
    rows = await session.execute(
        select(ScheduledEmail, Contact.full_name, EmailTemplate.name, AutomationRule.name)
        .join(Contact, Contact.id == ScheduledEmail.contact_id).join(EmailTemplate, EmailTemplate.id == ScheduledEmail.template_id)
        .outerjoin(AutomationRule, AutomationRule.id == ScheduledEmail.rule_id)
        .where(*where).order_by(ScheduledEmail.id.desc()).limit(limit).offset(offset))
    return [EmailOut(id=e.id, contact_id=e.contact_id, contact_name=contact, template_name=template, rule_name=rule,
                     status=e.status, send_at=e.send_at, sent_at=e.sent_at, attempts=e.attempts, last_error=e.last_error)
            for e, contact, template, rule in rows]


@router.get("/status")
async def sending_status(_: User = Depends(can_manage)):
    problem = mail_problem()
    return {"mode": "demo" if settings.demo_mode else settings.email_mode, "ready": problem is None, "problem": problem}


@router.get("/queue", response_model=EmailPage)
async def queue(email_status: EmailStatus | None = None, limit: Limit = 50, offset: Offset = 0,
                _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    where = [ScheduledEmail.status == email_status] if email_status else []
    total = await session.scalar(select(func.count(ScheduledEmail.id)).where(*where))
    return EmailPage(total=total, items=await _load_out(session, *where, limit=limit, offset=offset))


@router.post("/queue/{email_id}/cancel", response_model=EmailOut)
async def cancel_email(email_id: int, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    email = await session.get(ScheduledEmail, email_id, with_for_update=True)
    if not email:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "E-mail introuvable")
    if email.status != EmailStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cet e-mail n'est plus en attente")
    email.status, email.last_error = EmailStatus.CANCELLED, "annulé à la main"
    await session.commit()
    return (await _load_out(session, ScheduledEmail.id == email_id))[0]


async def _run(session: AsyncSession) -> RunResult:
    if problem := mail_problem():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, problem)
    planned = await plan(session)
    return RunResult(planned=planned, **await send_due(session))


@router.post("/run", response_model=RunResult)
async def run_now(_: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    """Lance les relances du jour sans attendre le passage automatique."""
    return await _run(session)


@router.get("/cron", response_model=RunResult, include_in_schema=False)
async def run_daily(authorization: str = Header(""), session: AsyncSession = Depends(get_session)):
    """Appelée chaque jour par l'hébergeur, avec « Authorization: Bearer CRON_SECRET »."""
    if not settings.cron_secret or not hmac.compare_digest(authorization.encode(), f"Bearer {settings.cron_secret}".encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Non autorisé")
    if settings.demo_mode:
        await reset()
    if settings.demo_mode or settings.email_mode == "off":  # rien à faire : ce n'est pas une panne
        return RunResult(planned=0, sent=0, cancelled=0, postponed=0, failed=0)
    return await _run(session)


@router.post("/send/{contact_id}", response_model=EmailOut)
async def send_to_contact(contact_id: int, data: ManualIn, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    """Envoie tout de suite un modèle à un contact, avec les mêmes règles de consentement."""
    contact = await get_visible_contact(contact_id, user, session)
    template = await _get(session, EmailTemplate, data.template_id, "Modèle")
    if problem := mail_problem():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, problem)
    now = datetime.now(timezone.utc)
    if reason := blocked_reason(contact, template, now):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Envoi impossible : {reason}")
    email = ScheduledEmail(dedupe_key=f"manual:{uuid4()}", contact=contact, template=template, send_at=now,
                           status=EmailStatus.PENDING, attempts=0)
    session.add(email)
    await session.flush()
    mailer = Mailer()
    try:
        await deliver(session, email, mailer, now)
    finally:
        mailer.close()
    return (await _load_out(session, ScheduledEmail.id == email.id))[0]


# ---------- Désabonnement (public, sans connexion) ----------

PAGES = {
    "fr": {"title": "Se désabonner", "ask": "Voulez-vous ne plus recevoir nos e-mails ?", "button": "Me désabonner",
           "done": "C'est fait. Vous ne recevrez plus nos e-mails publicitaires.", "bad": "Ce lien n'est pas valide."},
    "en": {"title": "Unsubscribe", "ask": "Do you want to stop receiving our emails?", "button": "Unsubscribe me",
           "done": "Done. You will no longer receive our marketing emails.", "bad": "This link is not valid."},
}


def _page(lang: str, message: str, form: bool = False, code: int = 200) -> HTMLResponse:
    words = PAGES[lang]
    button = (f'<form method="post"><button style="font-size:16px;padding:12px 20px;background:#222;color:#fff;border:0;'
              f'border-radius:6px;cursor:pointer">{words["button"]}</button></form>') if form else ""
    return HTMLResponse(
        f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<meta name="robots" content="noindex"><title>{words["title"]}</title></head>'
        f'<body style="font-family:Arial,sans-serif;max-width:480px;margin:15vh auto;padding:0 20px;color:#222">'
        f'<h1 style="font-size:22px">{html.escape(settings.company_name)}</h1><p style="font-size:17px">{message}</p>{button}</body></html>',
        status_code=code, headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


async def _by_token(session: AsyncSession, token: str) -> Contact | None:
    return await session.scalar(select(Contact).where(Contact.unsubscribe_token == token[:64]).with_for_update())


def _lang(contact: Contact) -> str:
    return "en" if contact.language == "en" else "fr"


@public.get("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe_page(token: str, session: AsyncSession = Depends(get_session)):
    """Affiche un bouton sans rien changer : les antivirus ouvrent parfois tous les liens d'un e-mail."""
    contact = await _by_token(session, token)
    if not contact:
        return _page("fr", f"{PAGES['fr']['bad']}<br>{PAGES['en']['bad']}", code=404)
    lang = _lang(contact)
    if contact.consent == Consent.WITHDRAWN:
        return _page(lang, PAGES[lang]["done"])
    return _page(lang, PAGES[lang]["ask"], form=True)


@public.post("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe(token: str, session: AsyncSession = Depends(get_session)):
    """Bouton de la page, ou désabonnement en un clic de Gmail et Outlook."""
    contact = await _by_token(session, token)
    if not contact:
        return _page("fr", f"{PAGES['fr']['bad']}<br>{PAGES['en']['bad']}", code=404)
    if contact.consent != Consent.WITHDRAWN:
        set_consent(session, contact, Consent.WITHDRAWN, "lien de désabonnement")
        await cancel_pending_marketing(session, contact.id)
        await session.commit()
    lang = _lang(contact)
    return _page(lang, PAGES[lang]["done"])
