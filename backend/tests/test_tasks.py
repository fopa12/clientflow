"""Tâches : droits, retards et journée de l'entreprise."""
from datetime import datetime, timedelta, timezone

import pytest

from app.routers.tasks import day_end


def at(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


@pytest.fixture
def task(client, auth):
    async def create(who="vendeur", code=201, **data):
        r = await client.post("/api/tasks", headers=await auth(who),
                              json={"title": "Rappeler Mme Tremblay", "due_at": at(days=3)} | data)
        assert r.status_code == code, r.text
        return r.json()
    return create


async def test_views_and_summary(client, auth, task):
    late = await task(due_at=at(hours=-2))
    later = await task()
    done = await task(due_at=at(days=-5))
    h = await auth("vendeur")
    assert (await client.post(f"/api/tasks/{done['id']}/done", headers=h)).json()["is_late"] is False
    async def ids(view):
        return [t["id"] for t in (await client.get("/api/tasks", headers=h, params={"view": view})).json()["items"]]
    assert await ids("late") == [late["id"]] and late["is_late"] is True
    assert await ids("upcoming") == [later["id"]]
    assert await ids("open") == [late["id"], later["id"]]
    assert await ids("done") == [done["id"]]
    assert (await client.get("/api/tasks/summary", headers=h)).json() == {"late": 1, "today": 0}
    assert (await client.post(f"/api/tasks/{done['id']}/reopen", headers=h)).json()["is_late"] is True


@pytest.mark.parametrize("now,midnight", [
    ((2025, 12, 27, 3), (2025, 12, 27, 6)),   # 3 h UTC = encore le 26 au soir à Winnipeg (UTC-6)
    ((2026, 3, 8, 7), (2026, 3, 9, 5)),       # dernier passage à l'heure d'été : une journée de 23 heures
    ((2026, 12, 27, 3), (2026, 12, 27, 5)),   # depuis novembre 2026, le Manitoba reste à UTC-5 toute l'année
])
def test_day_ends_at_midnight_in_winnipeg(now, midnight):
    end = day_end(datetime(*now, tzinfo=timezone.utc))
    assert end.astimezone(timezone.utc) == datetime(*midnight, tzinfo=timezone.utc)


async def test_seller_only_handles_his_tasks(client, auth, task):
    other = await task("gerant")
    h = await auth("vendeur")
    assert (await client.get("/api/tasks", headers=h)).json()["total"] == 0
    assert (await client.patch(f"/api/tasks/{other['id']}", headers=h, json={"title": "piraté"})).status_code == 404
    assert (await client.post(f"/api/tasks/{other['id']}/done", headers=h)).status_code == 404
    assert (await client.delete(f"/api/tasks/{other['id']}", headers=h)).status_code == 404
    await task("vendeur", code=403, assigned_to=2)


async def test_manager_assigns_and_follows(client, auth, task):
    t = await task("gerant", assigned_to=3)
    assert t["assignee_name"] == "Vendeur"
    assert (await client.get("/api/tasks", headers=await auth("vendeur"))).json()["total"] == 1
    r = await client.patch(f"/api/tasks/{t['id']}", headers=await auth("vendeur"), json={"assigned_to": 1})
    assert r.status_code == 403
    await task("gerant", code=400, assigned_to=99)
    # La pastille du gérant ne compte que ses propres tâches
    assert (await client.get("/api/tasks/summary", headers=await auth("gerant"))).json() == {"late": 0, "today": 0}


async def test_task_linked_to_deal_and_contact(client, auth, task):
    h = await auth("vendeur")
    async def contact(who, name):
        return (await client.post("/api/contacts", headers=await auth(who), json={"full_name": name, "phone": "514 555 0100"})).json()["id"]
    mine, other, hidden = await contact("vendeur", "Marc"), await contact("vendeur", "Awa"), await contact("admin", "Paul")
    deal = (await client.post("/api/deals", headers=h, json={"contact_id": mine, "title": "20 paires"})).json()
    t = await task(deal_id=deal["id"])
    assert (t["contact_name"], t["deal_title"]) == ("Marc", "20 paires")
    await task(code=400, deal_id=deal["id"], contact_id=other)
    await task(code=404, contact_id=hidden)
    assert (await client.get("/api/tasks", headers=h, params={"contact_id": mine})).json()["total"] == 1


@pytest.mark.parametrize("change", [{"title": ""}, {"due_at": None}, {"due_at": "2027-01-01T10:00:00"}, {"due_at": "mardi"}])
async def test_invalid_task_refused(task, change):
    await task(code=422, **change)
