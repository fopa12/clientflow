"""
Fiches clients et prospects.
Droits : l'admin et le gérant voient toutes les fiches ; un vendeur ne voit que les siennes.
Une fiche hors de portée répond « introuvable » (404) : on ne révèle même pas qu'elle existe.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, EmailStr, model_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_session
from app.deps import get_current_user, require_roles
from app.models import (
    Activity, ActivityType, Company, Consent, ConsentEvent, Contact, ContactStatus, Deal,
    DealStageChange, Purchase, Role, Source, User,
)
from app.schemas import BlankToNone, Language, Limit, Name, Offset, Phone, Province, text
from app.services.consent import INQUIRY_MONTHS, can_receive_marketing, grant_implied, set_consent
from app.services.integration import erase_contact_events
from app.services.search import matches, phone_matches

router = APIRouter(prefix="/contacts", tags=["Contacts"])


# ---------- Schémas ----------

class ContactCreate(BaseModel):
    full_name: Name
    email: Annotated[EmailStr | None, BlankToNone] = None
    phone: Annotated[Phone | None, BlankToNone] = None
    city: Annotated[text(100) | None, BlankToNone] = None
    province: Annotated[Province | None, BlankToNone] = None
    language: Language = "fr"
    company_id: int | None = None
    owner_id: int | None = None  # réservé au gérant ; un vendeur reçoit d'office ses propres fiches


class ContactUpdate(BaseModel):
    """Seuls les champs envoyés sont modifiés. Envoyer null efface un champ facultatif."""
    full_name: Name | None = None
    email: Annotated[EmailStr | None, BlankToNone] = None
    phone: Annotated[Phone | None, BlankToNone] = None
    city: Annotated[text(100) | None, BlankToNone] = None
    province: Annotated[Province | None, BlankToNone] = None
    language: Language | None = None
    status: ContactStatus | None = None
    company_id: int | None = None
    owner_id: int | None = None

    @model_validator(mode="after")
    def required_fields_stay_filled(self):
        for field in ("full_name", "language", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} ne peut pas être vide")
        return self


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str | None
    phone: str | None
    city: str | None
    province: str | None
    language: str
    status: ContactStatus
    source: Source
    company_id: int | None
    company_name: str | None = None
    owner_id: int | None
    owner_name: str | None = None
    consent: Consent
    consent_expires_at: datetime | None
    can_receive_marketing: bool = False
    purchase_count: int = 0
    total_spent: Decimal = Decimal("0.00")  # avant taxes
    last_purchase_at: datetime | None = None
    created_at: datetime


class ContactPage(BaseModel):
    total: int
    items: list[ContactOut]


class ConsentIn(BaseModel):
    kind: Literal["express", "inquiry", "withdrawn"]  # inquiry = demande de renseignements (tacite, 6 mois)
    reason: text(200, 3)  # la preuve, ex. « case cochée au salon de Winnipeg »


class ActivityIn(BaseModel):
    type: ActivityType
    content: text(5000)


class TimelineItem(BaseModel):
    kind: Literal["activity", "purchase", "consent", "deal"]
    at: datetime
    title: str           # valeur technique (« call », « ATK-0042 »...), traduite par l'interface
    detail: str | None = None
    amount: Decimal | None = None
    author: str | None = None


# ---------- Outils ----------

def _visible(user: User):
    """Filtre à ajouter à toute requête sur les contacts."""
    return Contact.owner_id == user.id if user.role == Role.SALES else True


async def get_visible_contact(contact_id: int, user: User, session: AsyncSession) -> Contact:
    contact = await session.scalar(select(Contact).where(Contact.id == contact_id, _visible(user)))
    if not contact:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact introuvable")
    return contact


async def _check_links(session: AsyncSession, company_id: int | None, owner_id: int | None):
    if company_id is not None and not await session.get(Company, company_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Entreprise introuvable")
    if owner_id is not None:
        owner = await session.get(User, owner_id)
        if not owner or not owner.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Responsable introuvable ou désactivé")


async def _commit_or_409(session: AsyncSession):
    try:
        await session.commit()
    except IntegrityError as err:
        await session.rollback()
        if "uq_contacts_email_lower" in str(err.orig):
            raise HTTPException(status.HTTP_409_CONFLICT, "Une fiche existe déjà avec cet e-mail. Vois avec ton gérant si tu ne la trouves pas")
        raise


async def _load_out(session: AsyncSession, query) -> list[ContactOut]:
    """Complète les fiches avec les totaux d'achats, en une seule requête (pas une par fiche)."""
    stats = (select(Purchase.contact_id, func.count().label("n"), func.sum(Purchase.subtotal).label("total"),
                    func.max(Purchase.purchased_at).label("last"))
             .group_by(Purchase.contact_id).subquery())
    query = (query.outerjoin(stats, stats.c.contact_id == Contact.id)
             .add_columns(stats.c.n, stats.c.total, stats.c.last)
             .options(selectinload(Contact.company), selectinload(Contact.owner))
             .execution_options(populate_existing=True))
    out = []
    for contact, n, total, last in await session.execute(query):
        item = ContactOut.model_validate(contact)
        item.company_name = contact.company.name if contact.company else None
        item.owner_name = contact.owner.full_name if contact.owner else None
        item.can_receive_marketing = can_receive_marketing(contact)
        item.purchase_count, item.last_purchase_at = n or 0, last
        item.total_spent = total or Decimal("0.00")
        out.append(item)
    return out


async def _one_out(session: AsyncSession, contact_id: int) -> ContactOut:
    return (await _load_out(session, select(Contact).where(Contact.id == contact_id)))[0]


# ---------- Liste, recherche et fiche ----------

@router.get("", response_model=ContactPage)
async def list_contacts(
    q: str | None = Query(None, max_length=100, description="Nom, e-mail, téléphone, ville ou entreprise"),
    status_: ContactStatus | None = Query(None, alias="status"),
    source: Source | None = None,
    province: Province | None = None,
    company_id: int | None = None,
    owner_id: int | None = None,
    sort: Literal["recent", "name"] = "recent",
    limit: Limit = 25,
    offset: Offset = 0,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    filters = [_visible(user)]
    if q and q.strip():
        q = q.strip()
        choices = [matches(c, q) for c in (Contact.full_name, Contact.email, Contact.city)]
        choices.append(Contact.company.has(matches(Company.name, q)))
        if (by_phone := phone_matches(Contact.phone, q)) is not None:
            choices.append(by_phone)
        filters.append(or_(*choices))
    for column, value in ((Contact.status, status_), (Contact.source, source), (Contact.province, province),
                          (Contact.company_id, company_id), (Contact.owner_id, owner_id)):
        if value is not None:
            filters.append(column == value)

    total = await session.scalar(select(func.count(Contact.id)).where(*filters))
    order = (func.lower(Contact.full_name), Contact.id) if sort == "name" else (Contact.created_at.desc(), Contact.id.desc())
    items = await _load_out(session, select(Contact).where(*filters).order_by(*order).limit(limit).offset(offset))
    return ContactPage(total=total, items=items)


@router.post("", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
async def create_contact(data: ContactCreate, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    if not data.email and not data.phone:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Il faut au moins un e-mail ou un téléphone")
    values = data.model_dump()
    if user.role == Role.SALES:
        values["owner_id"] = user.id
    if values["email"]:
        values["email"] = values["email"].lower()
    await _check_links(session, values["company_id"], values["owner_id"])
    contact = Contact(**values, source=Source.MANUAL)
    session.add(contact)
    await _commit_or_409(session)
    return await _one_out(session, contact.id)


@router.get("/{contact_id}", response_model=ContactOut)
async def get_contact(contact_id: int, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    await get_visible_contact(contact_id, user, session)
    return await _one_out(session, contact_id)


@router.patch("/{contact_id}", response_model=ContactOut)
async def update_contact(contact_id: int, data: ContactUpdate, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    contact = await get_visible_contact(contact_id, user, session)
    changes = data.model_dump(exclude_unset=True)

    if user.role == Role.SALES and changes.get("owner_id", contact.owner_id) != contact.owner_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul un gérant peut changer le responsable")
    if changes.get("email"):
        changes["email"] = changes["email"].lower()
    if not changes.get("email", contact.email) and not changes.get("phone", contact.phone):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Il faut au moins un e-mail ou un téléphone")
    if changes.get("status") == ContactStatus.PROSPECT and await session.scalar(
            select(Purchase.id).where(Purchase.contact_id == contact_id).limit(1)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce contact a déjà acheté : il ne peut pas redevenir prospect")
    await _check_links(session, changes.get("company_id"), changes.get("owner_id"))

    # Le consentement vaut pour une adresse précise : une nouvelle adresse repart de zéro (sauf un « non », qui reste)
    new_email = "email" in changes and (changes["email"] or "") != (contact.email or "").lower()
    if new_email and contact.consent in (Consent.EXPRESS, Consent.IMPLIED):
        set_consent(session, contact, Consent.NONE, "adresse e-mail modifiée", user.id)

    if "owner_id" in changes and changes["owner_id"] != contact.owner_id:
        # Les ventes en cours suivent la fiche ; celles déjà fermées restent à qui les a conclues
        await session.execute(update(Deal).where(Deal.contact_id == contact_id, Deal.closed_at.is_(None))
                              .values(owner_id=changes["owner_id"]).execution_options(synchronize_session=False))

    for field, value in changes.items():
        setattr(contact, field, value)
    await _commit_or_409(session)
    return await _one_out(session, contact_id)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contact(contact_id: int, user: User = Depends(require_roles(Role.MANAGER)),
                         session: AsyncSession = Depends(get_session)):
    """Efface la fiche et tout son historique (droit à l'effacement des renseignements personnels)."""
    contact = await get_visible_contact(contact_id, user, session)
    await erase_contact_events(session, contact)  # les messages reçus contiennent aussi son nom et son e-mail
    await session.delete(contact)
    await session.commit()


# ---------- Consentement, activités, historique ----------

@router.post("/{contact_id}/consent", response_model=ContactOut)
async def record_consent(contact_id: int, data: ConsentIn, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    contact = await get_visible_contact(contact_id, user, session)
    if data.kind == "inquiry":
        if not grant_implied(session, contact, data.reason, datetime.now(timezone.utc), INQUIRY_MONTHS, user.id):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Sans effet : ce contact s'est désabonné, ou a déjà un consentement plus fort")
    else:
        if data.kind == "express" and not contact.email:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce contact n'a pas d'adresse e-mail")
        set_consent(session, contact, Consent(data.kind), data.reason, user.id)
    await session.commit()
    return await _one_out(session, contact_id)


@router.post("/{contact_id}/activities", response_model=TimelineItem, status_code=status.HTTP_201_CREATED)
async def add_activity(contact_id: int, data: ActivityIn, user: User = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    await get_visible_contact(contact_id, user, session)
    activity = Activity(contact_id=contact_id, type=data.type, content=data.content, created_by=user.id)
    session.add(activity)
    await session.commit()
    await session.refresh(activity)
    return TimelineItem(kind="activity", at=activity.created_at, title=activity.type.value,
                        detail=activity.content, author=user.full_name)


@router.get("/{contact_id}/timeline", response_model=list[TimelineItem])
async def timeline(contact_id: int, limit: Limit = 50, user: User = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session)):
    """Tout ce qui s'est passé avec ce contact, du plus récent au plus ancien."""
    await get_visible_contact(contact_id, user, session)
    items = []

    rows = await session.execute(
        select(Activity, User.full_name).outerjoin(User, User.id == Activity.created_by)
        .where(Activity.contact_id == contact_id).order_by(Activity.created_at.desc()).limit(limit))
    items += [TimelineItem(kind="activity", at=a.created_at, title=a.type.value, detail=a.content, author=name)
              for a, name in rows]

    rows = await session.scalars(
        select(Purchase).where(Purchase.contact_id == contact_id).order_by(Purchase.purchased_at.desc()).limit(limit))
    items += [TimelineItem(kind="purchase", at=p.purchased_at, title=p.external_ref, amount=p.subtotal,
                           detail=", ".join(f"{line.get('quantity')} × {line.get('label')}" for line in p.lines) or None)
              for p in rows]

    rows = await session.execute(
        select(ConsentEvent, User.full_name).outerjoin(User, User.id == ConsentEvent.created_by)
        .where(ConsentEvent.contact_id == contact_id).order_by(ConsentEvent.created_at.desc()).limit(limit))
    items += [TimelineItem(kind="consent", at=e.created_at, title=e.consent.value, detail=e.reason, author=name)
              for e, name in rows]

    rows = await session.execute(
        select(DealStageChange, Deal, User.full_name).join(Deal, Deal.id == DealStageChange.deal_id)
        .outerjoin(User, User.id == DealStageChange.changed_by)
        .where(Deal.contact_id == contact_id).order_by(DealStageChange.changed_at.desc()).limit(limit))
    items += [TimelineItem(kind="deal", at=c.changed_at, title=c.to_stage.value, detail=d.title, amount=d.amount, author=name)
              for c, d, name in rows]

    return sorted(items, key=lambda i: i.at, reverse=True)[:limit]
