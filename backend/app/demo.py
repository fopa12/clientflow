"""
Démo publique : données fictives, remises à zéro chaque nuit.
- Aucun e-mail ne part et aucun achat réel n'est reçu, quels que soient les autres réglages.
- Les comptes sont partagés par tous les visiteurs : on ne peut ni les modifier, ni en créer.
- La remise à zéro refuse de toucher une base qui contient un seul vrai compte.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import engine
from app.models import (
    Activity, AutomationRule, Base, Company, Consent, ConsentEvent, Contact, Deal, DealStageChange, EmailTemplate,
    IntegrationEvent, Purchase, Role, ScheduledEmail, Source, Task, User,
)
from app.security import hash_password
from app.seed_emails import ITEMS
from app.services.consent import PURCHASE_MONTHS, add_months
from app.services.search import plain

DOMAIN = "@demo.kamershoes.ca"
PASSWORD = "demo-clientflow"  # publique : affichée sur la page de connexion de la démo
ACCOUNTS = [("gerante", "Camille Roy", Role.ADMIN), ("vendeur", "Alex Martin", Role.SALES)]
LOCK = 20270101  # verrou PostgreSQL : une seule remise à zéro à la fois


def forbid_in_demo():
    if settings.demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Désactivé dans la démo : les comptes sont partagés par tous les visiteurs")


async def _is_ready(conn) -> bool:
    """Vrai si la démo est déjà remplie. Refuse net une base qui n'est pas celle de la démo."""
    if not await conn.scalar(text("SELECT to_regclass('public.users')")):
        return False
    total, real = (await conn.execute(
        select(func.count(User.id), func.count(User.id).filter(User.email.not_like(f"%{DOMAIN}"))))).one()
    if real:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette base contient de vrais comptes : la démo refuse d'y toucher")
    return total > 0


async def reset(only_if_empty: bool = False) -> bool:
    """Recrée les tables et les données fictives, en une seule transaction."""
    if not settings.demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas une démo")
    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK})
        if await _is_ready(conn) and only_if_empty:
            return False
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        async with AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint") as session:
            await _fill(session, datetime.now(timezone.utc))
            await session.commit()
    return True


# ---------- Données fictives ----------

COMPANIES = [("Boutique Érable", "Montréal", "QC"), ("Prairie Leather Co.", "Winnipeg", "MB"), ("Maison Lagacé", "Québec", "QC")]

# nom, ville, province, langue, origine, statut, entreprise, responsable (0 = gérante, 1 = vendeur), ajouté il y a (jours)
CONTACTS = [
    ("Hélène Tremblay", "Montréal", "QC", "fr", "kamershoes", "customer", None, 0, 96),
    ("James Miller", "Winnipeg", "MB", "en", "kamershoes", "customer", None, 1, 71),
    ("Sophie Gagnon", "Montréal", "QC", "fr", "manual", "prospect", 0, 0, 24),
    ("Olivia Chen", "Vancouver", "BC", "en", "kamershoes", "customer", None, 1, 45),
    ("Daniel Kowalski", "Winnipeg", "MB", "en", "manual", "customer", 1, 0, 60),
    ("Fatou Ndiaye", "Ottawa", "ON", "fr", "kamershoes", "customer", None, 1, 33),
    ("Marc-André Lagacé", "Québec", "QC", "fr", "manual", "prospect", 2, 1, 12),
    ("Priya Sharma", "Toronto", "ON", "en", "kamershoes", "customer", None, 0, 16),
    ("Rosalie Bouchard", "Winnipeg", "MB", "fr", "stockmaster", "customer", None, 1, 9),
    ("Thomas Wright", "Calgary", "AB", "en", "manual", "prospect", None, 0, 6),
    ("Émilie Fortin", "Gatineau", "QC", "fr", "kamershoes", "customer", None, 0, 3),
    ("Noah Campbell", "Halifax", "NS", "en", "manual", "inactive", None, 1, 120),
]
# contact, origine, numéro, il y a (jours), articles
PURCHASES = [
    (0, "kamershoes", "ATK-001012", 95, [("Mocassin Bonanjo · 39 · Bordeaux", 1, "124.99")]),
    (0, "kamershoes", "ATK-001031", 20, [("Babouche Wouri · 39", 1, "79.99"), ("Ceinture tressée", 1, "45.00")]),
    (1, "kamershoes", "ATK-001019", 70, [("Mocassin Bonanjo · 43 · Noir", 1, "124.99")]),
    (3, "kamershoes", "ATK-001024", 44, [("Sac Akwa · Camel", 1, "189.00")]),
    (3, "stockmaster", "SM-2026-00041", 8, [("Babouche Wouri · 38", 2, "79.99")]),
    (4, "stockmaster", "SM-2026-00036", 58, [("Mocassin Bonanjo · 42 · Noir", 6, "99.00")]),
    (5, "kamershoes", "ATK-001027", 32, [("Mocassin Deïdo · 40 · Cognac", 1, "134.99")]),
    (7, "kamershoes", "ATK-001033", 15, [("Sac Akwa · Noir", 1, "189.00"), ("Mocassin Deïdo · 38 · Noir", 1, "134.99")]),
    (8, "stockmaster", "SM-2026-00040", 9, [("Ceinture tressée", 2, "45.00")]),
    (10, "kamershoes", "ATK-001038", 3, [("Mocassin Bonanjo · 37 · Bordeaux", 1, "124.99")]),
]
# contact, titre, montant, étapes parcourues avec leur ancienneté en jours, raison de l'échec
DEALS = [
    (2, "20 paires Bonanjo pour la vitrine", "2100.00", [("new", 23), ("contacted", 19), ("proposal", 12), ("negotiation", 2)], None),
    (4, "Réassort de printemps", "3450.00", [("new", 14), ("contacted", 11), ("proposal", 7)], None),
    (6, "Sacs Akwa en dépôt-vente", "1890.00", [("new", 11), ("contacted", 4)], None),
    (9, "Cadeaux d'entreprise, 15 ceintures", "675.00", [("new", 5)], None),
    (7, "Sac sur mesure", "320.00", [("new", 13), ("contacted", 12), ("won", 6)], None),
    (4, "6 paires pour l'équipe de vente", "594.00", [("new", 64), ("proposal", 61), ("won", 58)], None),
    (1, "Mocassins de mariage, 5 paires", "560.00", [("new", 40), ("proposal", 33), ("lost", 21)], "Délai trop long"),
    (11, "10 babouches", "640.00", [("new", 50), ("contacted", 30), ("lost", 18)], "Sans réponse"),
]
# contact, type, texte, il y a (jours), auteur
ACTIVITIES = [
    (0, "whatsapp", "Adore la babouche. Demande si elle existe en 38 pour sa sœur.", 18, 0),
    (0, "call", "Taille confirmée : 38. Je la préviens dès l'arrivage de Douala.", 4, 0),
    (2, "meeting", "Visite de la boutique. La vitrine change le 15 du mois, il faut livrer avant.", 12, 0),
    (2, "call", "Le prix par 20 paires lui convient. Hésite encore sur les pointures.", 2, 0),
    (4, "note", "Prefers one invoice per month. Ask for Daniel, not the front desk.", 11, 0),
    (6, "email", "Envoyé les photos des sacs et les conditions de dépôt-vente.", 4, 1),
    (3, "note", "Very happy with the bag. Would like matching shoes.", 7, 1),
]
# titre, contact, vente (titre), dans combien d'heures, personne
TASKS = [
    ("Confirmer les pointures avec Sophie", 2, 0, -20, 0),
    ("Prévenir Hélène : babouches en 38 arrivées", 0, None, 2, 0),
    ("Envoyer le devis des 15 ceintures", 9, 3, 26, 0),
    ("Relancer Daniel sur le réassort", 4, 1, 73, 0),
    ("Rappeler Marc-André pour le dépôt-vente", 6, 2, -3, 1),
    ("Proposer des chaussures assorties à Olivia", 3, None, 50, 1),
]


async def _fill(session: AsyncSession, now: datetime) -> None:
    ago = lambda days: now - timedelta(days=days)  # noqa: E731
    hashed = hash_password(PASSWORD)
    users = [User(email=f"{login}{DOMAIN}", full_name=name, role=role, hashed_password=hashed) for login, name, role in ACCOUNTS]
    companies = [Company(name=n, city=c, province=p) for n, c, p in COMPANIES]
    session.add_all([*users, *companies])
    await session.flush()

    contacts = []
    for i, (name, city, province, lang, source, state, company, owner, days) in enumerate(CONTACTS):
        email = "".join(c for c in plain(name).replace(" ", ".") if c.isascii() and (c.isalnum() or c == ".")) + "@example.com"
        contacts.append(Contact(
            full_name=name, email=email, phone=f"(204) 555-01{i + 10}", city=city, province=province, language=lang,
            source=source, status=state, company_id=companies[company].id if company is not None else None,
            owner_id=users[owner].id, created_at=ago(days)))
    session.add_all(contacts)
    await session.flush()

    for index, source, ref, days, items in PURCHASES:
        contact, when = contacts[index], ago(days)
        lines = [{"label": label, "quantity": q, "unit_price": price} for label, q, price in items]
        purchase = Purchase(contact_id=contact.id, source=source, external_ref=ref, lines=lines, province=contact.province,
                            subtotal=sum(Decimal(price) * q for _, q, price in items), purchased_at=when)
        session.add(purchase)
        await session.flush()
        contact.consent, contact.consent_expires_at = Consent.IMPLIED, add_months(when, PURCHASE_MONTHS)
        session.add_all([
            ConsentEvent(contact_id=contact.id, consent=Consent.IMPLIED, reason=f"achat {ref}", created_at=when),
            IntegrationEvent(source=source, external_ref=ref, status="applied", purchase_id=purchase.id, created_at=when,
                             message=f"Achat ajouté à la fiche n° {contact.id}",
                             payload={"external_ref": ref, "customer_name": contact.full_name, "customer_email": contact.email, "lines": lines}),
        ])
    for index, consent, reason, days, author in ((2, Consent.EXPRESS, "accord donné en boutique", 12, 0), (1, Consent.WITHDRAWN, "lien de désabonnement", 21, None)):
        contacts[index].consent, contacts[index].consent_expires_at = consent, None
        session.add(ConsentEvent(contact_id=contacts[index].id, consent=consent, reason=reason, created_at=ago(days),
                                 created_by=users[author].id if author is not None else None))
    session.add(IntegrationEvent(  # une vente sans e-mail, à relier à la main
        source=Source.STOCKMASTER, external_ref="SM-2026-00042", status="needs_contact", created_at=ago(1),
        message="Pas d'e-mail : à relier", payload={"external_ref": "SM-2026-00042", "customer_name": "Mme Bouchard",
        "lines": [{"label": "Babouche Wouri · 40", "quantity": 1, "unit_price": "79.99"}]}))

    deals = []
    for index, title, amount, steps, reason in DEALS:
        contact, stage = contacts[index], steps[-1][0]
        closed = ago(steps[-1][1]) if stage in ("won", "lost") else None
        deal = Deal(title=title, contact_id=contact.id, owner_id=contact.owner_id, stage=stage, amount=Decimal(amount),
                    lost_reason=reason, created_at=ago(steps[0][1]), updated_at=ago(steps[-1][1]), closed_at=closed)
        previous = None
        for step, days in steps:
            deal.history.append(DealStageChange(from_stage=previous, to_stage=step, changed_by=contact.owner_id, changed_at=ago(days)))
            previous = step
        deals.append(deal)
        session.add(deal)
    session.add_all(Activity(contact_id=contacts[i].id, type=kind, content=content, created_at=ago(days), created_by=users[who].id)
                    for i, kind, content, days, who in ACTIVITIES)
    await session.flush()
    session.add_all(Task(title=title, contact_id=contacts[i].id, deal_id=deals[d].id if d is not None else None,
                         due_at=now + timedelta(hours=hours), assigned_to=users[who].id) for title, i, d, hours, who in TASKS)

    for name, trigger, delay, subject_fr, body_fr, subject_en, body_en in ITEMS:
        template = EmailTemplate(name=name, subject_fr=subject_fr, body_fr=body_fr, subject_en=subject_en, body_en=body_en)
        session.add(template)
        await session.flush()
        rule = AutomationRule(name=name, trigger=trigger, delay_days=delay, template_id=template.id, is_active=name == "Demande d'avis")
        session.add(rule)
        await session.flush()
        if rule.is_active:
            for index, days in ((3, 30), (5, 18), (7, 1)):
                contact = contacts[index]
                session.add_all([
                    ScheduledEmail(dedupe_key=f"demo:{index}", contact_id=contact.id, template_id=template.id, rule_id=rule.id,
                                   status="sent", send_at=ago(days), sent_at=ago(days), attempts=1),
                    Activity(contact_id=contact.id, type="email", created_at=ago(days),
                             content=(subject_en if contact.language == "en" else subject_fr).replace("{{first_name}}", contact.full_name.split()[0])),
                ])
