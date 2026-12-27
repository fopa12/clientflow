"""
Réception des achats envoyés par les deux autres applications.
- Kamershoes  : chaque commande payée sur le site (ATK-…).
- StockMaster : chaque vente directe (SM-…). Les commandes du site n'y passent pas : elles arrivent déjà de Kamershoes.

ClientFlow :
  1. vérifie la signature et la fraîcheur du message (pas de faux message, pas de rejeu) ;
  2. garde une trace du message (IntegrationEvent), une seule fois par numéro ;
  3. retrouve le client par son e-mail, ou crée sa fiche ;
  4. enregistre l'achat et le consentement tacite qui en découle.
Un achat sans e-mail reste visible, « à relier » à la main : rien n'est perdu et rien n'est deviné.
"""
import hashlib
import hmac
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import HTTPException, status
from pydantic import AwareDatetime, BaseModel, BeforeValidator, EmailStr, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Contact, ContactStatus, IntegrationEvent, Purchase, Source
from app.schemas import BlankToNone, Province
from app.services.consent import PURCHASE_MONTHS, grant_implied

MAX_AGE_SECONDS = 300
REF_PATTERNS = {Source.KAMERSHOES: r"ATK-\d+", Source.STOCKMASTER: r"SM-\d{4}-\d+"}
# États d'un message : applied (fiche à jour), needs_contact (à relier), anonymous (client de passage),
# cancelled (vente annulée), erased (client effacé à sa demande), failed (message illisible)
FINAL = ("applied", "cancelled", "erased")


# ---------- Format du message ----------

def _clean(value):
    """Retire les caractères invisibles, que PostgreSQL refuse."""
    return re.sub(r"[\x00-\x1f\x7f]", " ", value).strip() if isinstance(value, str) else value


class LineIn(BaseModel):
    label: str = Field(max_length=200)
    quantity: int = Field(gt=0, le=1000)
    unit_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class OrderIn(BaseModel):
    """Même message que celui envoyé par Kamershoes à StockMaster, avec quelques champs facultatifs en plus."""
    external_ref: str
    status: Literal["paid", "cancelled"] = "paid"
    customer_name: Annotated[Annotated[str, Field(max_length=150)] | None, BeforeValidator(_clean)] = None
    customer_email: Annotated[EmailStr | None, BlankToNone] = None
    province: Annotated[str | None, BlankToNone] = None
    language: Literal["fr", "en"] | None = None
    purchased_at: AwareDatetime | None = None
    lines: list[LineIn] = Field(min_length=1, max_length=100)


# ---------- Signature ----------

def secret_for(source: Source) -> str | None:
    if settings.demo_mode:
        return None  # la démo ne reçoit aucun achat réel
    return {Source.KAMERSHOES: settings.kamershoes_webhook_secret,
            Source.STOCKMASTER: settings.stockmaster_webhook_secret}.get(source)


def sign(secret: str, timestamp: str, body: bytes) -> str:
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(source: Source, body: bytes, timestamp: str | None, signature: str | None) -> None:
    secret = secret_for(source)
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Lien non configuré")
    if not timestamp or not signature or not re.fullmatch(r"[0-9]{1,12}", timestamp):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature manquante")
    if abs(time.time() - int(timestamp)) > MAX_AGE_SECONDS:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Message trop ancien ou horloge décalée")
    if not hmac.compare_digest(sign(secret, timestamp, body).encode(), signature.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature invalide")


# ---------- Traitement ----------

def _province(value: str | None) -> str | None:
    value = (value or "").strip().upper()
    return value if value in Province.__args__ else None


async def _find_or_create(session: AsyncSession, source: Source, order: OrderIn) -> Contact:
    """Une seule fiche par e-mail, même si deux messages du même client arrivent au même instant."""
    email = order.customer_email.lower()
    province = _province(order.province)
    # Langue inconnue : français au Québec ou sans province, anglais ailleurs. Modifiable sur la fiche.
    language = order.language or ("fr" if province in ("QC", None) else "en")
    await session.execute(
        insert(Contact).values(
            full_name=order.customer_name or email.split("@")[0], email=email, province=province,
            language=language, source=source, status=ContactStatus.CUSTOMER,
        ).on_conflict_do_nothing())
    return await session.scalar(select(Contact).where(func.lower(Contact.email) == email)
                                .with_for_update().execution_options(populate_existing=True))


async def _record_purchase(session: AsyncSession, event: IntegrationEvent, order: OrderIn, contact: Contact) -> None:
    now = datetime.now(timezone.utc)
    purchased_at = min(order.purchased_at or event.created_at, now)
    purchase = Purchase(
        contact_id=contact.id, source=event.source, external_ref=event.external_ref,
        subtotal=sum(line.unit_price * line.quantity for line in order.lines), province=_province(order.province),
        lines=[line.model_dump(mode="json") for line in order.lines], purchased_at=purchased_at,
    )
    session.add(purchase)
    # On complète la fiche sans écraser ce que l'équipe a saisi. « Inactif » est un choix de l'équipe : on le garde.
    contact.province = contact.province or purchase.province
    if contact.status == ContactStatus.PROSPECT:
        contact.status = ContactStatus.CUSTOMER
    if contact.email:
        grant_implied(session, contact, f"achat {event.external_ref}", purchased_at, PURCHASE_MONTHS)
    await session.flush()
    event.status, event.purchase_id, event.message = "applied", purchase.id, f"Achat ajouté à la fiche n° {contact.id}"


async def _cancel(session: AsyncSession, event: IntegrationEvent) -> None:
    """Vente annulée : l'achat sort de l'historique et des totaux. La fiche du client reste."""
    purchase = await session.get(Purchase, event.purchase_id) if event.purchase_id else None
    if purchase:
        contact = await session.get(Contact, purchase.contact_id, with_for_update=True)
        await session.delete(purchase)
        await session.flush()
        others = await session.scalar(select(func.count(Purchase.id)).where(Purchase.contact_id == contact.id))
        if not others and contact.status == ContactStatus.CUSTOMER:
            contact.status = ContactStatus.PROSPECT
    event.status, event.purchase_id, event.message = "cancelled", None, "Vente annulée"


def _parse(event: IntegrationEvent) -> OrderIn | None:
    try:
        return OrderIn.model_validate(event.payload)
    except ValidationError as err:
        first = err.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        event.status, event.message = "failed", f"Message illisible : {field} : {first['msg']}"
        return None


async def apply_event(session: AsyncSession, event: IntegrationEvent) -> None:
    """Le résultat est écrit dans l'événement, visible dans l'écran des liens."""
    if event.status in FINAL or (order := _parse(event)) is None:
        return
    if order.customer_email:
        contact = await _find_or_create(session, event.source, order)
        await _record_purchase(session, event, order, contact)
    elif order.customer_name:
        event.status, event.message = "needs_contact", f"Pas d'e-mail : à relier à la fiche de {order.customer_name}"
    else:
        event.status, event.message = "anonymous", "Client de passage : ni nom, ni e-mail"


async def receive_order(session: AsyncSession, source: Source, payload: dict) -> IntegrationEvent:
    """Idempotent : le même numéro reçu dix fois = un seul achat."""
    ref = payload.get("external_ref")
    if not isinstance(ref, str) or len(ref) > 50 or not re.fullmatch(REF_PATTERNS[source], ref):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "external_ref manquant ou invalide")
    # Création « si absente », puis verrou : deux envois simultanés sont traités l'un après l'autre
    created = await session.scalar(
        insert(IntegrationEvent)
        .values(source=source, external_ref=ref, status="received", payload=payload, attempts=1)
        .on_conflict_do_nothing(index_elements=["source", "external_ref"])
        .returning(IntegrationEvent.id))
    event = await session.scalar(
        select(IntegrationEvent).where(IntegrationEvent.source == source, IntegrationEvent.external_ref == ref)
        .with_for_update().execution_options(populate_existing=True))
    if payload.get("status") == "cancelled":
        if event.status not in ("cancelled", "erased"):
            await _cancel(session, event)
    else:
        if created is None and event.status not in FINAL:
            event.payload, event.attempts = payload, event.attempts + 1
        await apply_event(session, event)
    await session.commit()
    return event


async def link_event(session: AsyncSession, event: IntegrationEvent, contact: Contact) -> None:
    """Un gérant relie à la main un achat sans e-mail."""
    if event.status not in ("needs_contact", "anonymous"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce message n'est pas à relier")
    if order := _parse(event):
        await _record_purchase(session, event, order, contact)


async def erase_contact_events(session: AsyncSession, contact: Contact) -> None:
    """Droit à l'effacement : vide les messages reçus. Le numéro reste, pour que la fiche ne soit pas recréée."""
    purchases = select(Purchase.id).where(Purchase.contact_id == contact.id)
    await session.execute(
        update(IntegrationEvent).where(IntegrationEvent.purchase_id.in_(purchases))
        .values(status="erased", payload={}, message="Client effacé à sa demande")
        .execution_options(synchronize_session=False))
