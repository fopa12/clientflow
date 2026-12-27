"""Liens Kamershoes et StockMaster : signature, doublons, fiches et effacement."""
import asyncio
import json
import time

import pytest

from app.config import settings
from app.services.integration import sign

WEB = {"external_ref": "ATK-0042", "province": "MB", "customer_name": "Marc Dubois", "customer_email": "marc@exemple.ca",
       "lines": [{"external_variant_id": "7", "label": "Bonanjo · 42", "quantity": 2, "unit_price": "124.99"}]}
STORE = {"external_ref": "SM-2026-00007", "customer_name": "Marc Dubois", "customer_email": "MARC@exemple.ca",
         "lines": [{"label": "Babouche · 42", "quantity": 1, "unit_price": "60.00"}]}


@pytest.fixture
def send(client):
    async def _send(payload, source="kamershoes", secret=None, age=0, body=None):
        body = body if body is not None else json.dumps(payload).encode()
        ts = str(int(time.time()) - age)
        secret = secret or getattr(settings, f"{source}_webhook_secret")
        return await client.post(f"/api/integrations/{source}/orders", content=body, headers={
            "X-ClientFlow-Timestamp": ts, "X-ClientFlow-Signature": sign(secret, ts, body)})
    return _send


@pytest.fixture
def contacts(client, auth):
    async def _contacts():
        return (await client.get("/api/contacts", headers=await auth("gerant"))).json()["items"]
    return _contacts


@pytest.fixture
def events(client, auth):
    async def _events():
        return (await client.get("/api/integrations/events", headers=await auth("gerant"))).json()["items"]
    return _events


async def test_web_order_creates_customer(send, contacts):
    r = await send(WEB)
    assert r.status_code == 200 and r.json()["status"] == "applied"
    [c] = await contacts()
    assert (c["full_name"], c["status"], c["source"], c["province"]) == ("Marc Dubois", "customer", "kamershoes", "MB")
    assert (c["purchase_count"], c["total_spent"]) == (1, "249.98")
    assert c["consent"] == "implied" and c["can_receive_marketing"] is True
    assert c["language"] == "en"  # Manitoba, langue non précisée


async def test_both_apps_feed_the_same_contact(send, contacts):
    await send(WEB | {"language": "fr"})
    await send(STORE, "stockmaster")
    [c] = await contacts()
    assert (c["purchase_count"], c["total_spent"], c["language"]) == (2, "309.98", "fr")


async def test_same_order_sent_many_times_at_once(send, contacts):
    results = await asyncio.gather(*(send(WEB) for _ in range(5)))
    assert {r.json()["status"] for r in results} == {"applied"}
    assert [c["purchase_count"] for c in await contacts()] == [1]


async def test_two_first_orders_at_once_make_one_contact(send, contacts):
    results = await asyncio.gather(*(send(WEB | {"external_ref": f"ATK-00{i}"}) for i in range(5)))
    assert all(r.status_code == 200 for r in results)
    assert [c["purchase_count"] for c in await contacts()] == [5]


async def test_existing_prospect_becomes_customer_without_losing_edits(client, auth, send, contacts):
    await client.post("/api/contacts", headers=await auth("vendeur"),
                      json={"full_name": "M. Marc Dubois", "email": "marc@exemple.ca", "language": "fr"})
    await send(WEB | {"language": "en"})
    [c] = await contacts()
    assert (c["full_name"], c["status"], c["language"]) == ("M. Marc Dubois", "customer", "fr")
    assert c["province"] == "MB" and c["owner_name"] == "Vendeur"


async def test_unsubscribed_customer_stays_unsubscribed(client, auth, send, contacts):
    await send(WEB)
    [c] = await contacts()
    await client.post(f"/api/contacts/{c['id']}/consent", headers=await auth("gerant"),
                      json={"kind": "withdrawn", "reason": "lien de désabonnement"})
    await send(WEB | {"external_ref": "ATK-0043"})
    [c] = await contacts()
    assert c["purchase_count"] == 2 and c["can_receive_marketing"] is False


# ---------- Sécurité ----------

@pytest.mark.parametrize("options", [{"secret": "mauvais"}, {"age": 600}, {"age": -600},
                                     {"secret": "secret-de-test-stockmaster"}])
async def test_bad_signature_refused(send, contacts, options):
    assert (await send(WEB, **options)).status_code == 401
    assert await contacts() == []


async def test_modified_message_refused(client):
    ts = str(int(time.time()))
    signature = sign(settings.kamershoes_webhook_secret, ts, json.dumps(WEB).encode())
    r = await client.post("/api/integrations/kamershoes/orders", json=WEB | {"external_ref": "ATK-9"},
                          headers={"X-ClientFlow-Timestamp": ts, "X-ClientFlow-Signature": signature})
    assert r.status_code == 401
    assert (await client.post("/api/integrations/kamershoes/orders", json=WEB)).status_code == 401


async def test_link_disabled_without_secret(send, monkeypatch):
    monkeypatch.setattr(settings, "kamershoes_webhook_secret", None)
    assert (await send(WEB, secret="x")).status_code == 503


@pytest.mark.parametrize("body,code", [(b"pas du json", 400), (b"[1]", 400), (b"{}", 422), (b" " * 100_001, 413),
                                       (b'{"external_ref": "SM-2026-00001"}', 422)])
async def test_unusable_messages(send, body, code):
    assert (await send(None, body=body)).status_code == code


async def test_unreadable_order_is_kept_then_fixed(send, contacts, events):
    assert (await send(WEB | {"customer_email": "pas-un-email"})).json()["status"] == "failed"
    assert (await events())[0]["status"] == "failed" and await contacts() == []
    assert (await send(WEB)).json()["status"] == "applied"
    [event] = await events()
    assert event["attempts"] == 2


# ---------- Ventes sans e-mail ----------

async def test_sale_without_email_is_linked_by_hand(client, auth, send, contacts, events):
    r = await send(STORE | {"customer_email": None}, "stockmaster")
    assert r.json()["status"] == "needs_contact" and await contacts() == []
    h = await auth("gerant")
    c = (await client.post("/api/contacts", headers=h, json={"full_name": "Marc", "phone": "204 555 0199"})).json()
    [event] = await events()
    url = f"/api/integrations/events/{event['id']}/link"
    assert (await client.post(url, headers=h, json={"contact_id": 999})).status_code == 404
    assert (await client.post(url, headers=h, json={"contact_id": c["id"]})).json()["status"] == "applied"
    assert (await client.post(url, headers=h, json={"contact_id": c["id"]})).status_code == 409
    [c] = await contacts()
    assert (c["purchase_count"], c["status"], c["consent"]) == (1, "customer", "none")


async def test_anonymous_sale(send):
    r = await send(STORE | {"customer_email": "", "customer_name": None}, "stockmaster")
    assert r.json()["status"] == "anonymous"


# ---------- Annulation et effacement ----------

async def test_cancelled_sale_leaves_totals(send, contacts):
    await send(STORE, "stockmaster")
    cancel = STORE | {"status": "cancelled"}
    assert (await send(cancel, "stockmaster")).json()["status"] == "cancelled"
    assert (await send(cancel, "stockmaster")).json()["status"] == "cancelled"
    assert (await send(STORE, "stockmaster")).json()["status"] == "cancelled"  # message en retard : sans effet
    [c] = await contacts()
    assert (c["purchase_count"], c["total_spent"], c["status"]) == (0, "0.00", "prospect")


async def test_erased_customer_does_not_come_back(client, auth, send, contacts, events):
    await send(WEB)
    [c] = await contacts()
    await client.delete(f"/api/contacts/{c['id']}", headers=await auth("gerant"))
    [event] = await events()
    assert event["status"] == "erased" and event["payload"] == {}
    assert (await send(WEB)).json()["status"] == "erased"
    assert await contacts() == []


# ---------- Écran de suivi ----------

async def test_status_screen(client, auth, send):
    await send(WEB)
    r = (await client.get("/api/integrations/status", headers=await auth("gerant"))).json()
    assert r["kamershoes"]["configured"] is True and r["kamershoes"]["counts"] == {"applied": 1}
    assert r["stockmaster"]["counts"] == {} and r["stockmaster"]["last_event_at"] is None


async def test_seller_cannot_see_links(client, auth):
    h = await auth("vendeur")
    for path in ("status", "events"):
        assert (await client.get(f"/api/integrations/{path}", headers=h)).status_code == 403
    assert (await client.post("/api/integrations/events/1/link", headers=h, json={"contact_id": 1})).status_code == 403
