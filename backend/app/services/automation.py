"""
Relances automatiques, en deux temps :
  1. plan()     : cherche ce que les règles actives demandent aujourd'hui et remplit la file d'attente ;
  2. send_due() : envoie les e-mails dus, un par un.

Garanties :
- jamais deux fois la même relance (clé unique en base) ;
- le consentement est vérifié au moment de remplir la file ET juste avant l'envoi ;
- au plus un e-mail publicitaire automatique tous les MIN_GAP_DAYS jours par personne ;
- activer une règle ne relance pas tout l'historique : seulement les WINDOW_DAYS derniers jours.
"""
import asyncio
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Activity, ActivityType, AutomationRule, Contact, ContactStatus, Deal, DealStageChange, EmailStatus,
    EmailTemplate, Purchase, ScheduledEmail, Trigger,
)
from app.services.consent import can_receive_marketing
from app.services.mailer import Mailer, build_message

WINDOW_DAYS = 7
MIN_GAP_DAYS = 2
MAX_ATTEMPTS = 3
RETRY_DELAY = timedelta(hours=1)


def blocked_reason(contact: Contact, template: EmailTemplate, now: datetime) -> str | None:
    if not contact.email:
        return "pas d'adresse e-mail"
    if contact.status == ContactStatus.INACTIVE:
        return "contact inactif"
    if template.is_marketing and not can_receive_marketing(contact, now):
        return "pas de consentement valide"
    return None


def _candidates(rule: AutomationRule, now: datetime):
    """Requête (contact_id, clé) : qui est concerné aujourd'hui par cette règle ?"""
    due = now - timedelta(days=rule.delay_days)
    since = due - timedelta(days=WINDOW_DAYS)

    if rule.trigger == Trigger.CONTACT_CREATED:
        return select(Contact.id, func.concat("contact:", Contact.id)).where(
            Contact.status == ContactStatus.PROSPECT, Contact.created_at > since, Contact.created_at <= due)

    if rule.trigger == Trigger.PURCHASE:
        return select(Purchase.contact_id, func.concat("purchase:", Purchase.id)).where(
            Purchase.purchased_at > since, Purchase.purchased_at <= due)

    if rule.trigger == Trigger.NO_PURCHASE:
        # Le dernier achat de chaque client : un nouvel achat remet le compteur à zéro
        last = (select(Purchase.contact_id, Purchase.id, Purchase.purchased_at).ext(distinct_on(Purchase.contact_id))
                .order_by(Purchase.contact_id, Purchase.purchased_at.desc(), Purchase.id.desc()).subquery())
        return select(last.c.contact_id, func.concat("last-purchase:", last.c.id)).where(
            last.c.purchased_at > since, last.c.purchased_at <= due)

    # DEAL_STALE : vente encore ouverte, restée à la même étape
    moved = (select(DealStageChange.deal_id, func.max(DealStageChange.id).label("id"),
                    func.max(DealStageChange.changed_at).label("at")).group_by(DealStageChange.deal_id).subquery())
    return (select(Deal.contact_id, func.concat("deal-step:", moved.c.id)).join(moved, moved.c.deal_id == Deal.id)
            .where(Deal.closed_at.is_(None), moved.c.at > since, moved.c.at <= due))


async def plan(session: AsyncSession, now: datetime | None = None) -> int:
    """Remplit la file d'attente. Peut être lancé dix fois par jour : aucune relance en double."""
    now = now or datetime.now(timezone.utc)
    rules = (await session.scalars(select(AutomationRule).where(AutomationRule.is_active)
                                   .options(selectinload(AutomationRule.template)).order_by(AutomationRule.id))).all()
    created = 0
    for rule in rules:
        found = (await session.execute(_candidates(rule, now))).all()
        ids = {contact_id for contact_id, _ in found}
        contacts = {c.id: c for c in await session.scalars(select(Contact).where(Contact.id.in_(ids)))} if ids else {}
        for contact_id, key in found:
            if blocked_reason(contacts[contact_id], rule.template, now):
                continue
            new_id = await session.scalar(
                insert(ScheduledEmail).values(
                    dedupe_key=f"rule:{rule.id}:{key}", contact_id=contact_id, template_id=rule.template_id,
                    rule_id=rule.id, status=EmailStatus.PENDING, send_at=now, attempts=0,
                ).on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(ScheduledEmail.id))
            created += new_id is not None
    await session.commit()
    return created


async def deliver(session: AsyncSession, email: ScheduledEmail, mailer: Mailer, now: datetime) -> EmailStatus:
    """
    Envoie un e-mail déjà verrouillé. Il est marqué « envoyé » AVANT de partir : en cas de coupure en plein
    envoi, mieux vaut un e-mail perdu qu'un client qui le reçoit deux fois.
    """
    contact, template = email.contact, email.template
    if reason := blocked_reason(contact, template, now):
        email.status, email.last_error = EmailStatus.CANCELLED, reason
        await session.commit()
        return email.status

    if email.rule_id and template.is_marketing:
        last = await session.scalar(
            select(func.max(ScheduledEmail.sent_at)).join(EmailTemplate, EmailTemplate.id == ScheduledEmail.template_id)
            .where(ScheduledEmail.contact_id == contact.id, ScheduledEmail.status == EmailStatus.SENT, EmailTemplate.is_marketing))
        if last and last > now - timedelta(days=MIN_GAP_DAYS):
            email.send_at = last + timedelta(days=MIN_GAP_DAYS)
            await session.commit()
            return email.status

    message = build_message(template, contact)
    email.status, email.sent_at, email.attempts, email.last_error = EmailStatus.SENT, now, email.attempts + 1, None
    await session.commit()
    try:
        await asyncio.to_thread(mailer.send, message)
    except Exception as err:
        email.sent_at, email.last_error = None, f"{type(err).__name__} : {err}"[:500]
        if email.attempts >= MAX_ATTEMPTS:
            email.status = EmailStatus.FAILED
        else:
            email.status, email.send_at = EmailStatus.PENDING, now + RETRY_DELAY * email.attempts
    else:
        session.add(Activity(contact_id=contact.id, type=ActivityType.EMAIL, content=message["Subject"]))
    await session.commit()
    return email.status


async def send_due(session: AsyncSession, now: datetime | None = None, limit: int = 100, seconds: float = 40) -> dict:
    """Traite la file. S'arrête après « seconds » : le reste partira au prochain passage."""
    now = now or datetime.now(timezone.utc)
    stop, counts, mailer = time.monotonic() + seconds, {}, Mailer()
    try:
        for _ in range(limit):
            if time.monotonic() > stop:
                break
            # SKIP LOCKED : deux passages en même temps se partagent la file sans jamais prendre le même e-mail
            email = await session.scalar(
                select(ScheduledEmail).where(ScheduledEmail.status == EmailStatus.PENDING, ScheduledEmail.send_at <= now)
                .order_by(ScheduledEmail.send_at, ScheduledEmail.id).limit(1).with_for_update(skip_locked=True)
                .options(selectinload(ScheduledEmail.contact), selectinload(ScheduledEmail.template))
                .execution_options(populate_existing=True))
            if email is None:
                break
            result = await deliver(session, email, mailer, now)
            counts[result.value] = counts.get(result.value, 0) + 1
    finally:
        await asyncio.to_thread(mailer.close)
    return {"sent": counts.get("sent", 0), "cancelled": counts.get("cancelled", 0),
            "postponed": counts.get("pending", 0), "failed": counts.get("failed", 0)}


async def cancel_pending_marketing(session: AsyncSession, contact_id: int) -> None:
    marketing = select(EmailTemplate.id).where(EmailTemplate.is_marketing)
    await session.execute(
        update(ScheduledEmail).where(ScheduledEmail.contact_id == contact_id, ScheduledEmail.status == EmailStatus.PENDING,
                                     ScheduledEmail.template_id.in_(marketing))
        .values(status=EmailStatus.CANCELLED, last_error="désabonné").execution_options(synchronize_session=False))
