"""Démo publique : remplissage, comptes partagés, aucun effet réel, et refus de toucher une vraie base."""
import asyncio

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app import demo
from app.config import settings
from app.database import SessionLocal
from app.models import Contact, User
from app.services import mailer


@pytest_asyncio.fixture
async def demo_on(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)
    async with SessionLocal() as s:  # la base de tests contient d'autres comptes : on part d'une base vide
        await s.execute(delete(User))
        await s.commit()
    return (await client.get("/api/config")).json()


@pytest_asyncio.fixture
async def visitor(client, demo_on):
    async def login(index=0):
        r = await client.post("/api/auth/login", data={"username": demo_on["accounts"][index]["email"], "password": demo_on["password"]})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return login


async def test_production_reveals_nothing(client):
    assert (await client.get("/api/config")).json() == {"demo": False}
    with pytest.raises(Exception, match="Pas une démo"):
        await demo.reset()


async def test_every_screen_has_something_to_show(client, visitor):
    for index in (0, 1):
        h = await visitor(index)
        assert (await client.get("/api/contacts", headers=h)).json()["total"] >= 5
        assert (await client.get("/api/tasks", headers=h, params={"view": "late"})).json()["total"] >= 1
        assert (await client.get("/api/deals/stats", headers=h)).json()["created"] >= 3
    h = await visitor(0)
    assert (await client.get("/api/emails/queue", headers=h)).json()["total"] == 3
    links = (await client.get("/api/integrations/status", headers=h)).json()
    assert links["kamershoes"]["configured"] and links["stockmaster"]["counts"]["needs_contact"] == 1


async def test_shared_accounts_are_locked(client, visitor):
    h = await visitor()
    user = {"email": "x@test.ca", "full_name": "Visiteur", "password": "MotDePasse1"}
    assert (await client.post("/api/users", headers=h, json=user)).status_code == 403
    assert (await client.patch("/api/users/2", headers=h, json={"is_active": False})).status_code == 403
    change = {"current_password": demo.PASSWORD, "new_password": "MotDePasse1"}
    assert (await client.post("/api/auth/me/password", headers=h, json=change)).status_code == 403


async def test_a_visitor_cannot_lock_the_others_out(client, demo_on, visitor):
    email = demo_on["accounts"][0]["email"]
    for _ in range(7):
        await client.post("/api/auth/login", data={"username": email, "password": "faux"}, headers={"X-Forwarded-For": "9.9.9.9"})
    await visitor()


async def test_no_real_email_even_with_smtp_settings(client, visitor, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("connexion SMTP dans la démo")
    monkeypatch.setattr(mailer.smtplib, "SMTP", forbidden)
    monkeypatch.setattr(settings, "email_mode", "smtp")
    h = await visitor()
    contact = (await client.get("/api/contacts", headers=h, params={"q": "tremblay"})).json()["items"][0]
    template = (await client.get("/api/emails/templates", headers=h)).json()[0]
    r = await client.post(f"/api/emails/send/{contact['id']}", headers=h, json={"template_id": template["id"]})
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert (await client.get("/api/emails/status", headers=h)).json()["mode"] == "demo"


async def test_no_real_purchase_is_received(client, demo_on):
    assert (await client.post("/api/integrations/kamershoes/orders", json={})).status_code == 503


async def test_nightly_reset(client, visitor):
    h = await visitor()
    await client.post("/api/contacts", headers=h, json={"full_name": "Laissé par un visiteur", "phone": "204 555 0000"})
    assert (await client.get("/api/emails/cron")).status_code == 401
    results = await asyncio.gather(*(client.get("/api/emails/cron", headers={"Authorization": f"Bearer {settings.cron_secret}"}) for _ in range(2)))
    assert [r.status_code for r in results] == [200, 200]
    async with SessionLocal() as s:
        assert await s.scalar(select(func.count(Contact.id))) == len(demo.CONTACTS)
        assert await s.scalar(select(func.count(User.id))) == len(demo.ACCOUNTS)


async def test_refuses_a_database_with_real_accounts(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)
    assert (await client.get("/api/config")).status_code == 409
    r = await client.get("/api/emails/cron", headers={"Authorization": f"Bearer {settings.cron_secret}"})
    assert r.status_code == 409
    async with SessionLocal() as s:
        assert await s.scalar(select(func.count(User.id))) == 3  # rien n'a été effacé
