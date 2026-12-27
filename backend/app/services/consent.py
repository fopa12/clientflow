"""
Consentement aux e-mails publicitaires (loi canadienne anti-pourriel, LCAP).
- Exprès : la personne a dit oui. Valable jusqu'à ce qu'elle se désabonne.
- Tacite : relation d'affaires. Il expire 24 mois après un achat, 6 mois après une demande de renseignements.
- Retiré : la personne s'est désabonnée. Seul un nouveau « oui » clair de sa part peut le rouvrir.
Chaque changement est inscrit dans consent_events : c'est la preuve en cas de plainte.
"""
import calendar
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Consent, ConsentEvent, Contact

PURCHASE_MONTHS = 24
INQUIRY_MONTHS = 6


def add_months(date: datetime, months: int) -> datetime:
    """31 août + 6 mois = 28 (ou 29) février."""
    index = date.month - 1 + months
    year, month = date.year + index // 12, index % 12 + 1
    return date.replace(year=year, month=month, day=min(date.day, calendar.monthrange(year, month)[1]))


def can_receive_marketing(contact: Contact, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if not contact.email:
        return False
    if contact.consent == Consent.EXPRESS:
        return True
    return contact.consent == Consent.IMPLIED and contact.consent_expires_at is not None and contact.consent_expires_at > now


def set_consent(session: AsyncSession, contact: Contact, consent: Consent, reason: str,
                user_id: int | None = None, expires_at: datetime | None = None) -> None:
    contact.consent = consent
    contact.consent_expires_at = expires_at if consent == Consent.IMPLIED else None
    session.add(ConsentEvent(contact_id=contact.id, consent=consent, reason=reason[:200], created_by=user_id))


def grant_implied(session: AsyncSession, contact: Contact, reason: str, since: datetime, months: int,
                  user_id: int | None = None) -> bool:
    """Donne ou prolonge un consentement tacite. N'affaiblit jamais un « oui » et n'annule jamais un « non »."""
    if contact.consent in (Consent.EXPRESS, Consent.WITHDRAWN):
        return False
    expires_at = add_months(since, months)
    if expires_at <= datetime.now(timezone.utc):
        return False
    if contact.consent == Consent.IMPLIED and contact.consent_expires_at and contact.consent_expires_at >= expires_at:
        return False
    set_consent(session, contact, Consent.IMPLIED, reason, user_id, expires_at)
    return True
