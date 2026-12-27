"""E-mails : modèles, consentement, relances sans doublon, pannes et désabonnement."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.database import SessionLocal
from app.models import Consent, Contact, DealStageChange, EmailStatus, Purchase, ScheduledEmail, Source
from app.services import mailer
from app.services.automation import plan, send_due

NOW = datetime.now(timezone.utc)
TEMPLATE = {"name": "Avis", "subject_fr": "Merci {{first_name}}", "body_fr": "Bonjour {{full_name}},\n\nMerci.",
            "subject_en": "Thanks {{first_name}}", "body_en": "Hello {{full_name}}", "is_marketing": True}


@pytest.fixture
def outbox(monkeypatch):
    """Active l'envoi et garde les messages en mémoire."""
    sent = []
    monkeypatch.setattr(settings, "email_mode", "folder")
    monkeypatch.setattr(mailer.Mailer, "send", lambda self, message: sent.append(message))
    return sent


@pytest.fixture
def template(client, auth):
    async def create(**changes):
        r = await client.post("/api/emails/templates", headers=await auth("gerant"), json=TEMPLATE | changes)
        assert r.status_code == 201, r.text
        return r.json()["id"]
    return create


@pytest.fixture
def rule(client, auth, template):
    async def create(trigger="purchase", delay=7, name="Règle", **changes):
        template_id = await template(name=f"Modèle {name}", **changes)
        r = await client.post("/api/emails/rules", headers=await auth("gerant"), json={
            "name": name, "trigger": trigger, "delay_days": delay, "template_id": template_id, "is_active": True})
        assert r.status_code == 201, r.text
        return r.json()
    return create


async def person(name="Hélène Tremblay", email="helene@exemple.ca", consent=Consent.EXPRESS, bought=None, **data):
    """Crée un contact, avec un achat il y a « bought » jours."""
    async with SessionLocal() as s:
        c = Contact(full_name=name, email=email, consent=consent, owner_id=3, **data)
        s.add(c)
        await s.flush()
        if bought is not None:
            s.add(Purchase(contact_id=c.id, source=Source.KAMERSHOES, external_ref=f"ATK-{c.id}", subtotal=Decimal("100"),
                           lines=[], purchased_at=NOW - timedelta(days=bought)))
        await s.commit()
        return c.id


async def run(now=None):
    async with SessionLocal() as s:
        planned = await plan(s, now)
    async with SessionLocal() as s:
        return {"planned": planned} | await send_due(s, now)


async def token(contact_id):
    async with SessionLocal() as s:
        return (await s.get(Contact, contact_id)).unsubscribe_token


# ---------- Modèles et contenu ----------

async def test_only_managers_write_templates(client, auth, template):
    template_id = await template()
    h = await auth("vendeur")
    assert (await client.get("/api/emails/templates", headers=h)).status_code == 200
    assert (await client.post("/api/emails/templates", headers=h, json=TEMPLATE)).status_code == 403
    for path in ("rules", "queue", "status"):
        assert (await client.get(f"/api/emails/{path}", headers=h)).status_code == 403
    assert (await client.post("/api/emails/run", headers=h)).status_code == 403
    assert (await client.delete(f"/api/emails/templates/{template_id}", headers=await auth("gerant"))).status_code == 204


async def test_template_checks(client, auth, template, rule):
    h = await auth("gerant")
    await template()
    assert (await client.post("/api/emails/templates", headers=h, json=TEMPLATE)).status_code == 409
    r = await client.post("/api/emails/templates", headers=h, json=TEMPLATE | {"name": "Autre", "body_fr": "{{prenom}}"})
    assert r.status_code == 422 and "prenom" in r.text
    used = (await rule())["template_id"]
    assert (await client.delete(f"/api/emails/templates/{used}", headers=h)).status_code == 409


async def test_message_content_is_safe_and_legal(client, auth, template, outbox):
    contact = await person("<b>Zoé</b>\nBcc: x@y.z Roy", language="fr")
    r = await client.post(f"/api/emails/send/{contact}", headers=await auth("vendeur"), json={"template_id": await template()})
    assert r.json()["status"] == "sent", r.text
    [m] = outbox
    page, plain = (m.get_body((kind,)).get_content() for kind in ("html", "plain"))
    link = f"/api/unsubscribe/{await token(contact)}"
    assert "<b>Zoé" not in page and "&lt;b&gt;Zoé" in page
    assert m["Bcc"] is None and "\n" not in m["Subject"]
    assert link in page and link in plain and link in m["List-Unsubscribe"]
    assert m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


async def test_language_of_the_contact(client, auth, template, outbox):
    contact = await person(language="en")
    await client.post(f"/api/emails/send/{contact}", headers=await auth("vendeur"), json={"template_id": await template()})
    assert outbox[0]["Subject"] == "Thanks Hélène"
    items = (await client.get(f"/api/contacts/{contact}/timeline", headers=await auth("vendeur"))).json()
    assert (items[0]["title"], items[0]["detail"]) == ("email", "Thanks Hélène")


async def test_preview(client, auth, template):
    r = await client.get(f"/api/emails/templates/{await template()}/preview", headers=await auth("vendeur"), params={"language": "en"})
    assert r.json()["subject"] == "Thanks Hélène"


# ---------- Consentement ----------

@pytest.mark.parametrize("data,sent", [
    ({}, 1), ({"consent": Consent.NONE}, 0), ({"consent": Consent.WITHDRAWN}, 0), ({"email": None}, 0), ({"status": "inactive"}, 0),
    ({"consent": Consent.IMPLIED, "consent_expires_at": NOW + timedelta(days=1)}, 1),
    ({"consent": Consent.IMPLIED, "consent_expires_at": NOW - timedelta(days=1)}, 0),
])
async def test_marketing_needs_consent(client, auth, rule, outbox, data, sent):
    r = await rule()
    contact = await person(bought=8, **data)
    assert (await run())["sent"] == sent == len(outbox)
    r = await client.post(f"/api/emails/send/{contact}", headers=await auth("vendeur"), json={"template_id": r["template_id"]})
    assert r.status_code == (200 if sent else 409)


async def test_service_message_does_not_need_marketing_consent(rule, outbox):
    await rule(is_marketing=False)
    await person(bought=8, consent=Consent.NONE)
    assert (await run())["sent"] == 1


async def test_consent_checked_again_just_before_sending(rule, outbox):
    await rule()
    contact = await person(bought=8)
    async with SessionLocal() as s:
        assert await plan(s) == 1
        await s.execute(update(Contact).where(Contact.id == contact).values(consent=Consent.WITHDRAWN))
        await s.commit()
    async with SessionLocal() as s:
        assert (await send_due(s))["cancelled"] == 1
    assert outbox == []


# ---------- Déclencheurs ----------

@pytest.mark.parametrize("bought,sent", [(6, 0), (7, 1), (13, 1), (15, 0)])
async def test_purchase_window(rule, outbox, bought, sent):
    """7 jours après l'achat. Un vieil achat n'est pas relancé quand on active la règle."""
    await rule()
    await person(bought=bought)
    assert (await run())["sent"] == sent


async def test_no_purchase_uses_the_last_purchase(rule, outbox):
    await rule("no_purchase", 90)
    await person(bought=91)
    active = await person("Awa", "awa@exemple.ca", bought=91)
    async with SessionLocal() as s:
        s.add(Purchase(contact_id=active, source=Source.KAMERSHOES, external_ref="ATK-99", subtotal=Decimal("50"), lines=[], purchased_at=NOW))
        await s.commit()
    await run()
    assert [m["To"] for m in outbox] == ["helene@exemple.ca"]


async def test_new_prospect_welcome(rule, outbox):
    await rule("contact_created", 1)
    await person(created_at=NOW - timedelta(days=2))
    await person("Client", "client@exemple.ca", created_at=NOW - timedelta(days=2), status="customer")
    await run()
    assert [m["To"] for m in outbox] == ["helene@exemple.ca"]


async def test_stale_deal(client, auth, rule, outbox):
    await rule("deal_stale", 5)
    contact = await person()
    h = await auth("vendeur")
    ids = [(await client.post("/api/deals", headers=h, json={"contact_id": contact, "title": t})).json()["id"] for t in ("ouverte", "perdue")]
    await client.post(f"/api/deals/{ids[1]}/move", headers=h, json={"stage": "lost", "lost_reason": "prix"})
    async with SessionLocal() as s:
        await s.execute(update(DealStageChange).values(changed_at=NOW - timedelta(days=6)))
        await s.commit()
    assert await run() == {"planned": 1, "sent": 1, "cancelled": 0, "postponed": 0, "failed": 0}


async def test_inactive_rule_does_nothing(client, auth, rule, outbox):
    r = await rule()
    await client.put(f"/api/emails/rules/{r['id']}", headers=await auth("gerant"), json=r | {"is_active": False})
    await person(bought=8)
    assert (await run())["planned"] == 0


# ---------- Doublons, espacement, pannes ----------

async def test_never_twice_even_with_simultaneous_runs(rule, outbox):
    await rule()
    for i in range(6):
        await person(f"Client {i}", f"c{i}@exemple.ca", bought=8)
    await asyncio.gather(*(run() for _ in range(4)))
    await run()
    assert sorted(m["To"] for m in outbox) == [f"c{i}@exemple.ca" for i in range(6)]


async def test_two_rules_are_spaced_out(rule, outbox):
    await rule(name="Règle A")
    await rule(name="Règle B", delay=8)
    await person(bought=8)
    first = await run()
    assert (first["planned"], first["sent"], first["postponed"]) == (2, 1, 1)
    assert (await run(NOW + timedelta(days=1)))["sent"] == 0
    assert (await run(NOW + timedelta(days=2, minutes=5)))["sent"] == 1
    assert len(outbox) == 2


async def test_failure_is_retried_then_abandoned(rule, outbox, monkeypatch):
    await rule()
    await person(bought=8)

    def broken(self, message):
        raise ConnectionError("serveur injoignable")
    monkeypatch.setattr(mailer.Mailer, "send", broken)
    assert (await run())["postponed"] == 1
    assert (await run())["postponed"] == 0  # pas de nouvel essai immédiat
    await run(NOW + timedelta(hours=2))
    assert (await run(NOW + timedelta(hours=5)))["failed"] == 1
    async with SessionLocal() as s:
        email = await s.scalar(select(ScheduledEmail))
        assert (email.status, email.attempts, email.sent_at) == (EmailStatus.FAILED, 3, None)
        assert "injoignable" in email.last_error


# ---------- Désabonnement ----------

async def test_unsubscribe(client, auth, rule, outbox):
    await rule()
    contact = await person(bought=8, language="en")
    async with SessionLocal() as s:
        await plan(s)
    url = f"/api/unsubscribe/{await token(contact)}"
    page = await client.get(url)
    assert page.status_code == 200 and "Unsubscribe me" in page.text
    async with SessionLocal() as s:  # ouvrir la page ne suffit pas
        assert (await s.get(Contact, contact)).consent == Consent.EXPRESS
    assert "no longer receive" in (await client.post(url)).text
    assert (await client.post(url)).status_code == 200
    assert (await run())["sent"] == 0 and outbox == []
    titles = [i["title"] for i in (await client.get(f"/api/contacts/{contact}/timeline", headers=await auth("vendeur"))).json()]
    assert titles.count("withdrawn") == 1
    queue = (await client.get("/api/emails/queue", headers=await auth("gerant"))).json()
    assert [(e["status"], e["last_error"]) for e in queue["items"]] == [("cancelled", "désabonné")]


async def test_bad_unsubscribe_link(client):
    assert (await client.get("/api/unsubscribe/faux")).status_code == 404
    assert (await client.post("/api/unsubscribe/faux")).status_code == 404


# ---------- Réglages et passage automatique ----------

async def test_nothing_leaves_when_off_or_incomplete(client, auth, template, monkeypatch):
    h = await auth("gerant")
    assert (await client.post("/api/emails/run", headers=h)).status_code == 503
    contact = await person()
    r = await client.post(f"/api/emails/send/{contact}", headers=h, json={"template_id": await template()})
    assert r.status_code == 503
    monkeypatch.setattr(settings, "email_mode", "smtp")
    r = await client.post("/api/emails/run", headers=h)
    assert r.status_code == 503 and "MAILING_ADDRESS" in r.json()["detail"]


async def test_cron_needs_its_secret(client, outbox):
    assert (await client.get("/api/emails/cron")).status_code == 401
    assert (await client.get("/api/emails/cron", headers={"Authorization": "Bearer faux"})).status_code == 401
    r = await client.get("/api/emails/cron", headers={"Authorization": f"Bearer {settings.cron_secret}"})
    assert r.status_code == 200 and r.json()["sent"] == 0


async def test_cron_is_quiet_when_emails_are_off(client, rule):
    await rule()
    await person(bought=8)
    r = await client.get("/api/emails/cron", headers={"Authorization": f"Bearer {settings.cron_secret}"})
    assert r.status_code == 200 and r.json()["planned"] == 0


async def test_cancel_a_queued_email(client, auth, rule):
    await rule()
    await person(bought=8)
    async with SessionLocal() as s:
        await plan(s)
    h = await auth("gerant")
    [email] = (await client.get("/api/emails/queue", headers=h, params={"email_status": "pending"})).json()["items"]
    url = f"/api/emails/queue/{email['id']}/cancel"
    assert (await client.post(url, headers=h)).json()["status"] == "cancelled"
    assert (await client.post(url, headers=h)).status_code == 409


async def test_smtp_uses_one_connection_for_all(rule, monkeypatch):
    log = []

    class FakeSMTP:
        def __init__(self, host, port, timeout): log.append("connexion")
        def starttls(self): log.append("chiffrement")
        def login(self, user, password): log.append(f"identification {user}")
        def send_message(self, message): log.append(message["To"])
        def quit(self): log.append("fin")

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    for name, value in {"email_mode": "smtp", "smtp_user": "boutique@exemple.ca", "smtp_password": "x"}.items():
        monkeypatch.setattr(settings, name, value)
    await rule()
    await person("Awa", "awa@exemple.ca", bought=9)
    await person("Marc", "marc@exemple.ca", bought=8)
    assert (await run())["sent"] == 2
    assert log == ["connexion", "chiffrement", "identification boutique@exemple.ca", "awa@exemple.ca", "marc@exemple.ca", "fin"]
