"""
Export en LECTURE SEULE pour DataVision (analyse des données).

- Ni nom, ni e-mail, ni téléphone, ni note, ni titre de vente : seulement de quoi compter.
- Un client devient un code (customer_key), le MÊME que dans StockMaster : DataVision peut relier
  ses achats et ses ventes en cours sans savoir qui il est.
- La clé qui fabrique ce code (CUSTOMER_KEY_SECRET) n'est jamais donnée à DataVision.
- Sans DATAVISION_SECRET et CUSTOMER_KEY_SECRET, l'export est fermé. Il l'est toujours dans la démo.
"""
import hashlib
import hmac
import re
import time
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Contact, Deal
from app.services.integration import MAX_AGE_SECONDS, sign
from app.services.search import plain

PAGE = 500
# La raison d'un échec est un texte libre, où un nom peut se glisser : on n'exporte qu'une catégorie
REASONS = {
    "prix trop eleve": "price", "price too high": "price",
    "delai trop long": "delay", "delivery too slow": "delay",
    "pointure indisponible": "size", "size unavailable": "size",
    "sans reponse": "no_answer", "no answer": "no_answer",
}


def configured() -> bool:
    return bool(settings.datavision_secret and settings.customer_key_secret and not settings.demo_mode)


def verify(body: bytes, timestamp: str | None, signature: str | None) -> None:
    if not timestamp or not signature or not re.fullmatch(r"[0-9]{1,12}", timestamp):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature manquante")
    if abs(time.time() - int(timestamp)) > MAX_AGE_SECONDS:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Message trop ancien ou horloge décalée")
    if not hmac.compare_digest(sign(settings.datavision_secret, timestamp, body).encode(), signature.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature invalide")


def customer_key(email: str | None) -> str | None:
    email = (email or "").strip().lower()
    return hmac.new(settings.customer_key_secret.encode(), email.encode(), hashlib.sha256).hexdigest() if email else None


async def export_customers(session: AsyncSession, cursor: int) -> tuple[list[dict], int, int]:
    """Sans e-mail, aucun code possible : ces fiches ne sont pas envoyées."""
    rows = (await session.execute(
        select(Contact.id, Contact.email, Contact.province, Contact.language, Contact.created_at)
        .where(Contact.id > cursor).order_by(Contact.id).limit(PAGE))).all()
    return [{"customer_key": customer_key(r.email), "province": r.province, "language": r.language,
             "created_at": r.created_at.isoformat()} for r in rows if r.email], len(rows), rows[-1].id if rows else cursor


async def export_deals(session: AsyncSession, cursor: int) -> tuple[list[dict], int, int]:
    rows = (await session.execute(
        select(Deal, Contact.email).join(Contact, Contact.id == Deal.contact_id)
        .where(Deal.id > cursor).order_by(Deal.id).limit(PAGE))).all()
    return [{"source_id": d.id, "customer_key": customer_key(email), "stage": d.stage.value, "amount": str(d.amount),
             "opened_at": d.created_at.isoformat(), "closed_at": d.closed_at.isoformat() if d.closed_at else None,
             "lost_reason": REASONS.get(plain(d.lost_reason).strip(), "other") if d.lost_reason else None}
            for d, email in rows], len(rows), rows[-1][0].id if rows else cursor


EXPORTS = {"customers": export_customers, "deals": export_deals}


async def export_page(session: AsyncSession, kind: str, cursor: int) -> dict:
    items, read, last = await EXPORTS[kind](session, cursor)
    return {"kind": kind, "items": items, "next_cursor": last if read == PAGE else None,
            "exported_at": datetime.now(timezone.utc).isoformat()}
