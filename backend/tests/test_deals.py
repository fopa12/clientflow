"""Ventes en cours : étapes, droits, tableau et statistiques."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from app.database import SessionLocal
from app.models import Deal


@pytest.fixture
def contact(client, auth):
    async def create(who="vendeur", name="Boutique Érable"):
        r = await client.post("/api/contacts", headers=await auth(who), json={"full_name": name, "phone": "514 555 0100"})
        return r.json()["id"]
    return create


@pytest.fixture
def deal(client, auth, contact):
    async def create(who="vendeur", contact_id=None, **data):
        body = {"contact_id": contact_id or await contact(who), "title": "20 paires Bonanjo", "amount": "2000.00"} | data
        r = await client.post("/api/deals", headers=await auth(who), json=body)
        assert r.status_code == 201, r.text
        return r.json()
    return create


@pytest.fixture
def move(client, auth):
    async def _move(deal_id, stage, who="vendeur", **data):
        return await client.post(f"/api/deals/{deal_id}/move", headers=await auth(who), json={"stage": stage} | data)
    return _move


async def test_deal_life_and_timeline(client, auth, deal, move):
    d = await deal()
    assert (d["stage"], d["owner_name"], d["contact_name"]) == ("new", "Vendeur", "Boutique Érable")
    for stage in ("contacted", "proposal", "won"):
        r = await move(d["id"], stage)
        assert r.json()["stage"] == stage
    assert r.json()["closed_at"] is not None
    items = (await client.get(f"/api/contacts/{d['contact_id']}/timeline", headers=await auth("vendeur"))).json()
    assert [i["title"] for i in items] == ["won", "proposal", "contacted", "new"]


async def test_lost_needs_a_reason_and_can_be_reopened(deal, move):
    d = await deal()
    assert (await move(d["id"], "lost")).status_code == 400
    assert (await move(d["id"], "lost", lost_reason=" ")).status_code == 400
    r = await move(d["id"], "lost", lost_reason="prix trop élevé")
    assert r.json()["lost_reason"] == "prix trop élevé" and r.json()["closed_at"]
    r = await move(d["id"], "negotiation")
    assert r.json()["lost_reason"] is None and r.json()["closed_at"] is None


async def test_same_move_twice_at_once_is_recorded_once(client, auth, deal, move):
    d = await deal()
    await auth("vendeur")
    results = await asyncio.gather(*(move(d["id"], "contacted") for _ in range(4)))
    assert all(r.status_code == 200 for r in results)
    items = (await client.get(f"/api/contacts/{d['contact_id']}/timeline", headers=await auth("vendeur"))).json()
    assert [i["title"] for i in items] == ["contacted", "new"]


async def test_seller_only_reaches_his_deals(client, auth, contact, deal, move):
    hidden = await deal("admin")
    h = await auth("vendeur")
    assert (await client.get("/api/deals", headers=h)).json()["total"] == 0
    assert (await client.get(f"/api/deals/{hidden['id']}", headers=h)).status_code == 404
    assert (await client.patch(f"/api/deals/{hidden['id']}", headers=h, json={"amount": "1"})).status_code == 404
    assert (await move(hidden["id"], "won")).status_code == 404
    r = await client.post("/api/deals", headers=h, json={"contact_id": hidden["contact_id"], "title": "essai"})
    assert r.status_code == 404
    mine = await deal()
    assert (await client.delete(f"/api/deals/{mine['id']}", headers=h)).status_code == 403
    assert (await client.delete(f"/api/deals/{mine['id']}", headers=await auth("gerant"))).status_code == 204


async def test_open_deals_follow_the_contact(client, auth, contact, deal, move):
    c = await contact("gerant")
    done, current = await deal("gerant", c), await deal("gerant", c)
    await move(done["id"], "won", "gerant")
    h = await auth("gerant")
    await client.patch(f"/api/contacts/{c}", headers=h, json={"owner_id": 3})
    owners = {d["id"]: d["owner_name"] for d in (await client.get("/api/deals", headers=h)).json()["items"]}
    assert owners == {done["id"]: "Gerant", current["id"]: "Vendeur"}


@pytest.mark.parametrize("change", [{"amount": "-1"}, {"amount": "1.999"}, {"title": " "}, {"expected_close": "2027-01-01T10:00:00"}])
async def test_invalid_deal_refused(client, auth, contact, change):
    body = {"contact_id": await contact(), "title": "20 paires"} | change
    assert (await client.post("/api/deals", headers=await auth("vendeur"), json=body)).status_code == 422


async def test_update_and_search(client, auth, deal):
    d = await deal()
    h, url = await auth("vendeur"), f"/api/deals/{d['id']}"
    assert (await client.patch(url, headers=h, json={"amount": "2500.50"})).json()["amount"] == "2500.50"
    assert (await client.patch(url, headers=h, json={"title": None})).status_code == 422
    for q, total in (("bonanjo", 1), ("erable", 1), ("babouche", 0)):
        assert (await client.get("/api/deals", headers=h, params={"q": q})).json()["total"] == total


async def test_board(client, auth, contact, deal, move):
    c = await contact()
    a, b, old = await deal(contact_id=c), await deal(contact_id=c, amount="500"), await deal(contact_id=c)
    await move(b["id"], "won")
    await move(old["id"], "won")
    async with SessionLocal() as s:
        await s.execute(update(Deal).where(Deal.id == old["id"]).values(closed_at=datetime.now(timezone.utc) - timedelta(days=60)))
        await s.commit()
    columns = (await client.get("/api/deals/board", headers=await auth("vendeur"))).json()
    assert [c["stage"] for c in columns] == ["new", "contacted", "proposal", "negotiation", "won", "lost"]
    by = {c["stage"]: c for c in columns}
    assert by["new"]["amount"] == "2000.00" and [d["id"] for d in by["new"]["items"]] == [a["id"]]
    assert (by["won"]["count"], by["won"]["amount"]) == (1, "500.00")  # l'ancienne vente n'encombre plus le tableau


async def test_stats(client, auth, contact, deal, move):
    c = await contact()
    won, lost1, lost2, _ = [await deal(contact_id=c, amount="100") for _ in range(4)]
    await move(won["id"], "won")                     # passée directement à « gagné » : elle compte à chaque étape
    await move(lost1["id"], "proposal")
    await move(lost1["id"], "lost", lost_reason="prix")
    await move(lost2["id"], "lost", lost_reason="prix")
    s = (await client.get("/api/deals/stats", headers=await auth("vendeur"))).json()
    assert (s["created"], s["open"], s["won"], s["lost"]) == (4, 1, 1, 2)
    assert (s["win_rate"], s["won_amount"], s["open_amount"]) == (33.3, "100.00", "100.00")
    assert {f["stage"]: f["reached"] for f in s["funnel"]} == {"new": 4, "contacted": 2, "proposal": 2, "negotiation": 1, "won": 1}
    assert s["lost_reasons"] == {"prix": 2} and s["average_days_to_win"] == 0.0
    future = {"date_from": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    s = (await client.get("/api/deals/stats", headers=await auth("vendeur"), params=future)).json()
    assert (s["created"], s["win_rate"], s["average_days_to_win"]) == (0, None, None)
