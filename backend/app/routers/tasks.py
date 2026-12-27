"""
Tâches : ce qui reste à faire, ex. « Rappeler Mme Tremblay mardi ».
Droits : un vendeur voit et modifie ses tâches ; le gérant voit celles de toute l'équipe.
« Aujourd'hui » se calcule dans le fuseau de l'entreprise (BUSINESS_TIMEZONE), pas dans celui du serveur.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import AwareDatetime, BaseModel, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.deps import get_current_user
from app.models import Contact, Deal, Role, Task, User
from app.routers.contacts import get_visible_contact
from app.routers.deals import get_visible_deal
from app.schemas import Limit, Offset, text

router = APIRouter(prefix="/tasks", tags=["Tâches"])


# ---------- Schémas ----------

class TaskCreate(BaseModel):
    title: text(200, 2)
    due_at: AwareDatetime
    contact_id: int | None = None
    deal_id: int | None = None
    assigned_to: int | None = None  # vide = moi


class TaskUpdate(BaseModel):
    title: text(200, 2) | None = None
    due_at: AwareDatetime | None = None
    assigned_to: int | None = None

    @model_validator(mode="after")
    def no_empty_field(self):
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} ne peut pas être vide")
        return self


class TaskOut(BaseModel):
    id: int
    title: str
    due_at: datetime
    done_at: datetime | None
    is_late: bool
    contact_id: int | None
    contact_name: str | None
    deal_id: int | None
    deal_title: str | None
    assigned_to: int | None
    assignee_name: str | None


class TaskPage(BaseModel):
    total: int
    items: list[TaskOut]


class TaskSummary(BaseModel):
    late: int
    today: int  # encore à faire aujourd'hui, sans compter les retards


# ---------- Outils ----------

def day_end(now: datetime) -> datetime:
    """Minuit ce soir, à l'heure de l'entreprise (juste même les jours de changement d'heure)."""
    tz = ZoneInfo(settings.business_timezone)
    tomorrow = now.astimezone(tz).date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=tz)


def _mine(user: User):
    return Task.assigned_to == user.id if user.role == Role.SALES else True


async def _get_task(task_id: int, user: User, session: AsyncSession) -> Task:
    task = await session.scalar(select(Task).where(Task.id == task_id, _mine(user)))
    if not task:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tâche introuvable")
    return task


async def _check_assignee(session: AsyncSession, user: User, assigned_to: int) -> None:
    if assigned_to == user.id:
        return
    if user.role == Role.SALES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul un gérant peut confier une tâche à quelqu'un d'autre")
    assignee = await session.get(User, assigned_to)
    if not assignee or not assignee.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Utilisateur introuvable ou désactivé")


async def _load_out(session: AsyncSession, *where, order=(Task.due_at, Task.id), limit=None, offset=None) -> list[TaskOut]:
    query = (select(Task, Contact.full_name, Deal.title, User.full_name)
             .outerjoin(Contact, Contact.id == Task.contact_id).outerjoin(Deal, Deal.id == Task.deal_id)
             .outerjoin(User, User.id == Task.assigned_to).where(*where).order_by(*order).limit(limit).offset(offset)
             .execution_options(populate_existing=True))
    now = datetime.now(timezone.utc)
    return [TaskOut(
        id=t.id, title=t.title, due_at=t.due_at, done_at=t.done_at, is_late=t.done_at is None and t.due_at < now,
        contact_id=t.contact_id, contact_name=contact, deal_id=t.deal_id, deal_title=deal,
        assigned_to=t.assigned_to, assignee_name=assignee,
    ) for t, contact, deal, assignee in await session.execute(query)]


# ---------- Routes ----------

@router.get("", response_model=TaskPage)
async def list_tasks(
    view: Literal["open", "late", "today", "upcoming", "done"] = "open",
    contact_id: int | None = None,
    assigned_to: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    now = datetime.now(timezone.utc)
    where = [_mine(user), Task.done_at.is_not(None) if view == "done" else Task.done_at.is_(None)]
    where += {"late": [Task.due_at < now], "today": [Task.due_at >= now, Task.due_at < day_end(now)],
              "upcoming": [Task.due_at >= day_end(now)]}.get(view, [])
    if contact_id is not None:
        where.append(Task.contact_id == contact_id)
    if assigned_to is not None:
        where.append(Task.assigned_to == assigned_to)
    order = (Task.done_at.desc(), Task.id.desc()) if view == "done" else (Task.due_at, Task.id)
    total = await session.scalar(select(func.count(Task.id)).where(*where))
    return TaskPage(total=total, items=await _load_out(session, *where, order=order, limit=limit, offset=offset))


@router.get("/summary", response_model=TaskSummary)
async def summary(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Mes tâches du jour, pour la pastille du menu."""
    now = datetime.now(timezone.utc)
    late, today = (await session.execute(
        select(func.count().filter(Task.due_at < now), func.count().filter(Task.due_at >= now, Task.due_at < day_end(now)))
        .where(Task.assigned_to == user.id, Task.done_at.is_(None)))).one()
    return TaskSummary(late=late, today=today)


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(data: TaskCreate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    values = data.model_dump()
    values["assigned_to"] = data.assigned_to if data.assigned_to is not None else user.id
    await _check_assignee(session, user, values["assigned_to"])
    if data.deal_id is not None:
        deal = await get_visible_deal(data.deal_id, user, session)
        if data.contact_id not in (None, deal.contact_id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cette vente en cours concerne un autre contact")
        values["contact_id"] = deal.contact_id
    elif data.contact_id is not None:
        await get_visible_contact(data.contact_id, user, session)
    task = Task(**values)
    session.add(task)
    await session.commit()
    return (await _load_out(session, Task.id == task.id))[0]


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(task_id: int, data: TaskUpdate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    task = await _get_task(task_id, user, session)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("assigned_to", task.assigned_to) != task.assigned_to:
        await _check_assignee(session, user, changes["assigned_to"])
    for field, value in changes.items():
        setattr(task, field, value)
    await session.commit()
    return (await _load_out(session, Task.id == task_id))[0]


@router.post("/{task_id}/done", response_model=TaskOut)
async def mark_done(task_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    task = await _get_task(task_id, user, session)
    task.done_at = task.done_at or datetime.now(timezone.utc)
    await session.commit()
    return (await _load_out(session, Task.id == task_id))[0]


@router.post("/{task_id}/reopen", response_model=TaskOut)
async def reopen(task_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    task = await _get_task(task_id, user, session)
    task.done_at = None
    await session.commit()
    return (await _load_out(session, Task.id == task_id))[0]


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await session.delete(await _get_task(task_id, user, session))
    await session.commit()
