"""Export signé et anonyme pour DataVision."""
import hashlib
import hmac
import json
import time

import pytest

from app.config import settings
from app.services.integration import sign

URL = "/api/integrations/datavision/export"
SECRET, KEY = "secret-de-test-datavision", "cle-de-test-clients"


@pytest.fixture(autouse=True)
def link(monkeypatch):
    monkeypatch.setattr(settings, "datavision_secret", SECRET)
    monkeypatch.setattr(settings, "customer_key_secret", KEY)


async def ask(client, body, secret=SECRET, age=0):
    raw, stamp = json.dumps(body).encode(), str(int(time.time()) - age)
    return await client.post(URL, content=raw, headers={
        "X-DataVision-Timestamp": stamp, "X-DataVision-Signature": sign(secret, stamp, raw)})


@pytest.fixture
def add(client, auth):
    async def _add(**contact):
        r = await client.post("/api/contacts", headers=await auth("gerant"), json={"full_name": "Marie Gagnon"} | contact)
        assert r.status_code == 201, r.text
        d = await client.post("/api/deals", headers=await auth("gerant"), json={
            "contact_id": r.json()["id"], "title": "20 paires pour Marie", "amount": "2000.00"})
        return d.json()["id"]
    return _add


async def test_unsigned_old_or_forged_request_refused(client):
    assert (await client.post(URL, json={"kind": "deals"})).status_code == 401
    assert (await ask(client, {"kind": "deals"}, secret="autre")).status_code == 401
    assert (await ask(client, {"kind": "deals"}, age=600)).status_code == 401
    assert (await ask(client, {"kind": "users"})).status_code == 422


@pytest.mark.parametrize("name,value", [("datavision_secret", None), ("customer_key_secret", None), ("demo_mode", True)])
async def test_closed_when_not_configured_or_demo(client, monkeypatch, name, value):
    monkeypatch.setattr(settings, name, value)
    assert (await ask(client, {"kind": "deals"})).status_code == 503


async def test_nothing_personal_leaves(client, add):
    await add(email="Marie@TEST.ca", phone="204 555 0100", province="MB")
    await add(phone="204 555 0199")  # sans e-mail : la fiche ne sort pas, mais la vente en cours compte
    customers, deals = await ask(client, {"kind": "customers"}), await ask(client, {"kind": "deals"})
    for text in (customers.text.lower(), deals.text.lower()):
        assert not any(word in text for word in ("marie", "gagnon", "@", "555", "paires"))
    assert len(customers.json()["items"]) == 1
    # Même calcul que dans StockMaster : c'est ce qui permet de relier les deux
    expected = hmac.new(KEY.encode(), b"marie@test.ca", hashlib.sha256).hexdigest()
    assert customers.json()["items"][0]["customer_key"] == expected
    assert [d["customer_key"] for d in deals.json()["items"]] == [expected, None]


@pytest.mark.parametrize("reason,code", [("Délai trop long", "delay"), ("Price too high", "price"), ("Marie a changé d'avis", "other")])
async def test_lost_reason_becomes_a_category(client, auth, add, reason, code):
    deal = await add(email="a@test.ca")
    await client.post(f"/api/deals/{deal}/move", headers=await auth("gerant"), json={"stage": "lost", "lost_reason": reason})
    item = (await ask(client, {"kind": "deals"})).json()["items"][0]
    assert item["stage"] == "lost" and item["closed_at"] and item["lost_reason"] == code


async def test_pages(client, add, monkeypatch):
    monkeypatch.setattr("app.services.datavision_export.PAGE", 1)
    await add(email="a@test.ca")
    await add(phone="204 555 0199")
    one = (await ask(client, {"kind": "deals"})).json()
    two = (await ask(client, {"kind": "deals", "cursor": one["next_cursor"]})).json()
    assert one["items"][0]["source_id"] != two["items"][0]["source_id"]
