"""Fiches clients : droits, recherche, doublons, historique et consentement."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import Consent, Contact, Purchase, Source
from app.services.consent import PURCHASE_MONTHS, add_months, can_receive_marketing, grant_implied

HELENE = {"full_name": "Hélène Tremblay", "email": "helene@exemple.ca", "phone": "(204) 555-0100",
          "city": "Winnipeg", "province": "MB"}


@pytest.fixture
def new(client, auth):
    """await new("vendeur", email="...") -> fiche créée par ce compte."""
    async def create(who="admin", **changes):
        r = await client.post("/api/contacts", headers=await auth(who), json=HELENE | changes)
        assert r.status_code == 201, r.text
        return r.json()
    return create


async def add_purchase(contact_id, ref="ATK-0042", subtotal="129.99", when=None):
    async with SessionLocal() as s:
        s.add(Purchase(contact_id=contact_id, source=Source.KAMERSHOES, external_ref=ref, subtotal=Decimal(subtotal),
                       lines=[{"label": "Bonanjo · 42", "quantity": 1}], purchased_at=when or datetime.now(timezone.utc)))
        await s.commit()


# ---------- Création et droits ----------

async def test_create_contact(new):
    c = await new(email="Helene@Exemple.CA")
    assert c["email"] == "helene@exemple.ca"
    assert (c["status"], c["source"], c["consent"]) == ("prospect", "manual", "none")
    assert c["can_receive_marketing"] is False


async def test_seller_owns_what_he_creates(new):
    c = await new("vendeur", owner_id=1)  # il essaie de l'attribuer à l'admin
    assert c["owner_name"] == "Vendeur"


async def test_seller_only_sees_his_contacts(client, auth, new):
    hidden = await new("admin")
    mine = await new("vendeur", email="autre@exemple.ca")
    h = await auth("vendeur")
    page = (await client.get("/api/contacts", headers=h)).json()
    assert [c["id"] for c in page["items"]] == [mine["id"]] and page["total"] == 1
    url = f"/api/contacts/{hidden['id']}"
    assert (await client.get(url, headers=h)).status_code == 404
    assert (await client.get(url + "/timeline", headers=h)).status_code == 404
    assert (await client.patch(url, headers=h, json={"city": "Laval"})).status_code == 404
    assert (await client.post(url + "/activities", headers=h, json={"type": "note", "content": "x"})).status_code == 404
    assert (await client.post(url + "/consent", headers=h, json={"kind": "express", "reason": "oui"})).status_code == 404


async def test_manager_assigns_contact(client, auth, new):
    c = await new("gerant")
    r = await client.patch(f"/api/contacts/{c['id']}", headers=await auth("gerant"), json={"owner_id": 3})
    assert r.json()["owner_name"] == "Vendeur"
    seller = await auth("vendeur")
    assert (await client.get(f"/api/contacts/{c['id']}", headers=seller)).status_code == 200
    assert (await client.patch(f"/api/contacts/{c['id']}", headers=seller, json={"owner_id": 1})).status_code == 403
    assert (await client.delete(f"/api/contacts/{c['id']}", headers=seller)).status_code == 403


async def test_team_list_for_managers(client, auth):
    r = await client.get("/api/team", headers=await auth("gerant"))
    assert [set(m) for m in r.json()] == [{"id", "full_name"}] * 3
    assert (await client.get("/api/team", headers=await auth("vendeur"))).status_code == 403


async def test_duplicate_email_refused_ignoring_case(client, auth, new):
    await new()
    other = await new(email=None)
    h = await auth("admin")
    assert (await client.post("/api/contacts", headers=h, json=HELENE | {"email": "HELENE@exemple.ca"})).status_code == 409
    assert (await client.patch(f"/api/contacts/{other['id']}", headers=h, json={"email": HELENE["email"]})).status_code == 409


@pytest.mark.parametrize("change,code", [
    ({"email": "", "phone": " "}, 400), ({"email": "faux"}, 422), ({"phone": "appelle-moi"}, 422), ({"province": "XX"}, 422),
    ({"full_name": " "}, 422), ({"company_id": 99}, 400), ({"owner_id": 99}, 400),
])
async def test_invalid_contact_refused(client, auth, change, code):
    r = await client.post("/api/contacts", headers=await auth("admin"), json=HELENE | change)
    assert r.status_code == code, r.text


async def test_update_only_sent_fields(client, auth, new):
    c = await new()
    h, url = await auth("admin"), f"/api/contacts/{c['id']}"
    r = await client.patch(url, headers=h, json={"city": None})
    assert r.json()["city"] is None and r.json()["phone"] == HELENE["phone"]
    assert (await client.patch(url, headers=h, json={"full_name": None})).status_code == 422
    assert (await client.patch(url, headers=h, json={"email": None, "phone": None})).status_code == 400


async def test_delete_erases_history(client, auth, new):
    c = await new()
    await add_purchase(c["id"])
    h = await auth("gerant")
    assert (await client.delete(f"/api/contacts/{c['id']}", headers=h)).status_code == 204
    assert (await client.get(f"/api/contacts/{c['id']}", headers=h)).status_code == 404


# ---------- Recherche ----------

@pytest.mark.parametrize("q,found", [
    ("helene", 1), ("HÉLÈNE", 1), ("exemple.ca", 1), ("winni", 1), ("204 555 0100", 1), ("cordonnerie", 1),
    ("%", 0), ("_", 0), ("inconnu", 0),
])
async def test_search(client, auth, new, q, found):
    h = await auth("admin")
    company = (await client.post("/api/companies", headers=h, json={"name": "Cordonnerie du Nord"})).json()
    await new(company_id=company["id"])
    r = await client.get("/api/contacts", headers=h, params={"q": q})
    assert r.json()["total"] == found


async def test_filters_sort_and_pages(client, auth, new):
    for i, province in enumerate(["QC", "MB", "QC"]):
        await new(full_name=f"Client {3 - i}", email=f"c{i}@exemple.ca", province=province)
    h = await auth("admin")
    assert (await client.get("/api/contacts", headers=h, params={"province": "QC"})).json()["total"] == 2
    page = (await client.get("/api/contacts", headers=h, params={"sort": "name", "limit": 1, "offset": 1})).json()
    assert page["total"] == 3 and [c["full_name"] for c in page["items"]] == ["Client 2"]
    assert (await client.get("/api/contacts", headers=h, params={"limit": 1000})).status_code == 422


# ---------- Achats et historique ----------

async def test_purchase_totals_and_timeline(client, auth, new):
    c = await new()
    h, url = await auth("admin"), f"/api/contacts/{c['id']}"
    await add_purchase(c["id"], "ATK-0042", "129.99", datetime.now(timezone.utc) - timedelta(days=2))
    await add_purchase(c["id"], "ATK-0043", "70.01", datetime.now(timezone.utc) - timedelta(days=1))
    await client.post(url + "/activities", headers=h, json={"type": "whatsapp", "content": "Demande une pointure 42"})
    data = (await client.get(url, headers=h)).json()
    assert (data["purchase_count"], data["total_spent"]) == (2, "200.00")
    items = (await client.get(url + "/timeline", headers=h)).json()
    assert [i["title"] for i in items] == ["whatsapp", "ATK-0043", "ATK-0042"]
    assert items[0]["author"] == "Admin" and items[2]["detail"] == "1 × Bonanjo · 42"
    assert (await client.patch(url, headers=h, json={"status": "prospect"})).status_code == 400


# ---------- Consentement (LCAP) ----------

async def test_consent_journal(client, auth, new):
    c = await new()
    h, url = await auth("admin"), f"/api/contacts/{c['id']}"
    r = await client.post(url + "/consent", headers=h, json={"kind": "inquiry", "reason": "question sur WhatsApp"})
    assert r.json()["consent"] == "implied" and r.json()["can_receive_marketing"] is True
    r = await client.post(url + "/consent", headers=h, json={"kind": "express", "reason": "case cochée au salon"})
    assert r.json()["consent"] == "express" and r.json()["consent_expires_at"] is None
    r = await client.post(url + "/consent", headers=h, json={"kind": "withdrawn", "reason": "demande par téléphone"})
    assert r.json()["can_receive_marketing"] is False
    # Après un « non », une simple question ne suffit pas à rouvrir les envois
    r = await client.post(url + "/consent", headers=h, json={"kind": "inquiry", "reason": "nouvelle question"})
    assert r.status_code == 409
    assert (await client.post(url + "/consent", headers=h, json={"kind": "express", "reason": ""})).status_code == 422
    titles = [i["title"] for i in (await client.get(url + "/timeline", headers=h)).json()]
    assert titles == ["withdrawn", "express", "implied"]


async def test_new_email_resets_consent(client, auth, new):
    c = await new()
    h, url = await auth("admin"), f"/api/contacts/{c['id']}"
    await client.post(url + "/consent", headers=h, json={"kind": "express", "reason": "oui par écrit"})
    assert (await client.patch(url, headers=h, json={"email": "HELENE@exemple.ca"})).json()["consent"] == "express"
    assert (await client.patch(url, headers=h, json={"email": "nouvelle@exemple.ca"})).json()["consent"] == "none"


async def test_implied_consent_expires_and_only_extends():
    now = datetime.now(timezone.utc)
    async with SessionLocal() as s:
        c = Contact(full_name="Paul", email="paul@exemple.ca", consent=Consent.NONE)
        s.add(c)
        await s.flush()
        assert not grant_implied(s, c, "vieil achat", now - timedelta(days=800), PURCHASE_MONTHS)
        assert grant_implied(s, c, "achat", now, PURCHASE_MONTHS)
        assert not grant_implied(s, c, "question", now, 6)  # plus court : ne raccourcit pas
        assert can_receive_marketing(c, now + timedelta(days=700))
        assert not can_receive_marketing(c, now + timedelta(days=740))


def test_add_months_end_of_month():
    assert add_months(datetime(2026, 8, 31), 6) == datetime(2027, 2, 28)
    assert add_months(datetime(2026, 12, 15), 24) == datetime(2028, 12, 15)


# ---------- Entreprises ----------

async def test_companies(client, auth, new):
    h = await auth("vendeur")
    r = await client.post("/api/companies", headers=h, json={"name": "Boutique Érable", "province": "QC"})
    assert r.status_code == 201
    company_id = r.json()["id"]
    await new("vendeur", company_id=company_id)
    assert (await client.post("/api/companies", headers=h, json={"name": "boutique érable"})).status_code == 409
    found = (await client.get("/api/companies", headers=h, params={"q": "erable"})).json()
    assert [(c["name"], c["contact_count"]) for c in found] == [("Boutique Érable", 1)]
    change = {"name": "Boutique Érable", "city": "Laval"}
    assert (await client.put(f"/api/companies/{company_id}", headers=h, json=change)).status_code == 403
    r = await client.put(f"/api/companies/{company_id}", headers=await auth("gerant"), json=change)
    assert r.json()["city"] == "Laval" and r.json()["contact_count"] == 1
