"""
Opportunités : les ventes en cours, de « nouveau » à « gagné » ou « perdu ».
Droits : une opportunité suit la fiche de son contact. Qui voit le contact voit ses opportunités.
Chaque changement d'étape est inscrit dans deal_stage_changes : c'est de là que viennent les statistiques.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_session
from app.deps import get_current_user, require_roles
from app.models import Contact, Deal, DealStage, DealStageChange, Role, User
from app.routers.contacts import _visible, get_visible_contact
from app.schemas import BlankToNone, Limit, Offset, text
from app.services.search import matches

router = APIRouter(prefix="/deals", tags=["Ventes en cours"])

CLOSED = (DealStage.WON, DealStage.LOST)
FUNNEL = [DealStage.NEW, DealStage.CONTACTED, DealStage.PROPOSAL, DealStage.NEGOTIATION, DealStage.WON]
BOARD_CLOSED_DAYS = 30  # le tableau ne garde que les ventes fermées récemment
BOARD_LIMIT = 50        # cartes affichées par colonne

Amount = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


# ---------- Schémas ----------

class DealCreate(BaseModel):
    contact_id: int
    title: text(200, 2)
    amount: Amount = Decimal("0")
    expected_close: AwareDatetime | None = None


class DealUpdate(BaseModel):
    title: text(200, 2) | None = None
    amount: Amount | None = None
    expected_close: AwareDatetime | None = None

    @model_validator(mode="after")
    def required_fields_stay_filled(self):
        for field in ("title", "amount"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} ne peut pas être vide")
        return self


class MoveIn(BaseModel):
    stage: DealStage
    lost_reason: Annotated[text(200, 2) | None, BlankToNone] = None  # obligatoire si « lost »


class DealOut(BaseModel):
    id: int
    title: str
    contact_id: int
    contact_name: str
    owner_name: str | None
    stage: DealStage
    amount: Decimal
    expected_close: datetime | None
    lost_reason: str | None
    created_at: datetime
    closed_at: datetime | None
    days_in_stage: int


class DealPage(BaseModel):
    total: int
    items: list[DealOut]


class BoardColumn(BaseModel):
    stage: DealStage
    count: int
    amount: Decimal
    items: list[DealOut]


class FunnelStep(BaseModel):
    stage: DealStage
    reached: int      # combien d'opportunités ont atteint cette étape
    percent: float    # par rapport au total


class DealStats(BaseModel):
    created: int
    open: int
    won: int
    lost: int
    won_amount: Decimal
    open_amount: Decimal
    win_rate: float | None         # gagnées / (gagnées + perdues) ; None si rien n'est encore fermé
    average_days_to_win: float | None
    funnel: list[FunnelStep]
    lost_reasons: dict[str, int]


# ---------- Outils ----------

def _query(user: User):
    return select(Deal).join(Contact, Contact.id == Deal.contact_id).where(_visible(user))


async def get_visible_deal(deal_id: int, user: User, session: AsyncSession, lock: bool = False) -> Deal:
    query = _query(user).where(Deal.id == deal_id)
    if lock:
        query = query.with_for_update(of=Deal).execution_options(populate_existing=True)
    deal = await session.scalar(query)
    if not deal:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vente en cours introuvable")
    return deal


async def _load_out(session: AsyncSession, query) -> list[DealOut]:
    since = (select(func.max(DealStageChange.changed_at)).where(DealStageChange.deal_id == Deal.id).scalar_subquery())
    query = (query.add_columns(since).options(selectinload(Deal.contact), selectinload(Deal.owner))
             .execution_options(populate_existing=True))
    now = datetime.now(timezone.utc)
    return [DealOut(
        id=d.id, title=d.title, contact_id=d.contact_id, contact_name=d.contact.full_name,
        owner_name=d.owner.full_name if d.owner else None, stage=d.stage, amount=d.amount,
        expected_close=d.expected_close, lost_reason=d.lost_reason, created_at=d.created_at, closed_at=d.closed_at,
        days_in_stage=max((now - (moved or d.created_at)).days, 0),
    ) for d, moved in await session.execute(query)]


async def _one_out(session: AsyncSession, deal_id: int) -> DealOut:
    return (await _load_out(session, select(Deal).where(Deal.id == deal_id)))[0]


# ---------- Liste, tableau et statistiques ----------

@router.get("", response_model=DealPage)
async def list_deals(
    q: str | None = Query(None, max_length=100, description="Titre ou nom du contact"),
    stage: DealStage | None = None,
    contact_id: int | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    query = _query(user)
    if q and q.strip():
        query = query.where(matches(Deal.title, q.strip()) | matches(Contact.full_name, q.strip()))
    if stage:
        query = query.where(Deal.stage == stage)
    if contact_id is not None:
        query = query.where(Deal.contact_id == contact_id)
    total = await session.scalar(select(func.count()).select_from(query.with_only_columns(Deal.id).subquery()))
    return DealPage(total=total, items=await _load_out(
        session, query.order_by(Deal.created_at.desc(), Deal.id.desc()).limit(limit).offset(offset)))


@router.get("/board", response_model=list[BoardColumn])
async def board(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Une colonne par étape. Les totaux comptent toutes les ventes de la colonne, même celles non affichées."""
    recent = datetime.now(timezone.utc) - timedelta(days=BOARD_CLOSED_DAYS)
    columns = []
    for stage in DealStage:
        query = _query(user).where(Deal.stage == stage)
        if stage in CLOSED:
            query = query.where(Deal.closed_at >= recent)
        count, amount = (await session.execute(
            query.with_only_columns(func.count(Deal.id), func.coalesce(func.sum(Deal.amount), 0)))).one()
        items = await _load_out(session, query.order_by(Deal.updated_at.desc(), Deal.id.desc()).limit(BOARD_LIMIT)) if count else []
        columns.append(BoardColumn(stage=stage, count=count, amount=amount, items=items))
    return columns


@router.get("/stats", response_model=DealStats)
async def stats(
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Conversion des opportunités créées pendant la période. Un vendeur voit ses propres chiffres."""
    base = _query(user)
    if date_from:
        base = base.where(Deal.created_at >= date_from)
    if date_to:
        base = base.where(Deal.created_at < date_to)

    by_stage = {stage: (count, amount) for stage, count, amount in await session.execute(
        base.with_only_columns(Deal.stage, func.count(Deal.id), func.sum(Deal.amount)).group_by(Deal.stage))}
    zero = (0, Decimal("0"))
    created = sum(count for count, _ in by_stage.values())
    won, won_amount = by_stage.get(DealStage.WON, zero)
    lost, _ = by_stage.get(DealStage.LOST, zero)

    # Étape la plus avancée de chaque opportunité, d'après son historique (« perdu » n'est pas un progrès)
    rank = case({stage.value: i for i, stage in enumerate(FUNNEL)}, value=DealStageChange.to_stage, else_=0)
    best = (base.with_only_columns(Deal.id, func.max(rank).label("best"))
            .join(DealStageChange, DealStageChange.deal_id == Deal.id).group_by(Deal.id).subquery())
    counts = dict((await session.execute(select(best.c.best, func.count()).group_by(best.c.best))).all())
    funnel = []
    for i, stage in enumerate(FUNNEL):
        reached = sum(n for level, n in counts.items() if level >= i)
        funnel.append(FunnelStep(stage=stage, reached=reached, percent=round(reached / created * 100, 1) if created else 0.0))

    seconds = await session.scalar(base.with_only_columns(
        func.avg(func.extract("epoch", Deal.closed_at - Deal.created_at))).where(Deal.stage == DealStage.WON))
    reasons = await session.execute(
        base.with_only_columns(Deal.lost_reason, func.count(Deal.id)).where(Deal.stage == DealStage.LOST)
        .group_by(Deal.lost_reason).order_by(func.count(Deal.id).desc(), Deal.lost_reason).limit(10))
    return DealStats(
        created=created, won=won, lost=lost, open=created - won - lost, won_amount=won_amount,
        open_amount=sum((a for s, (_, a) in by_stage.items() if s not in CLOSED), Decimal("0")),
        win_rate=round(won / (won + lost) * 100, 1) if won + lost else None,
        average_days_to_win=round(float(seconds) / 86400, 1) if seconds is not None else None,
        funnel=funnel, lost_reasons={reason: count for reason, count in reasons},
    )


# ---------- Création et suivi ----------

@router.post("", response_model=DealOut, status_code=status.HTTP_201_CREATED)
async def create_deal(data: DealCreate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    contact = await get_visible_contact(data.contact_id, user, session)
    deal = Deal(**data.model_dump(), owner_id=contact.owner_id or user.id, stage=DealStage.NEW)
    deal.history.append(DealStageChange(from_stage=None, to_stage=DealStage.NEW, changed_by=user.id))
    session.add(deal)
    await session.commit()
    return await _one_out(session, deal.id)


@router.get("/{deal_id}", response_model=DealOut)
async def get_deal(deal_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await get_visible_deal(deal_id, user, session)
    return await _one_out(session, deal_id)


@router.patch("/{deal_id}", response_model=DealOut)
async def update_deal(deal_id: int, data: DealUpdate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    deal = await get_visible_deal(deal_id, user, session, lock=True)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(deal, field, value)
    await session.commit()
    return await _one_out(session, deal_id)


@router.post("/{deal_id}/move", response_model=DealOut)
async def move_deal(deal_id: int, data: MoveIn, user: User = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    """Change d'étape. Une vente fermée peut être rouverte : l'historique garde tout."""
    deal = await get_visible_deal(deal_id, user, session, lock=True)
    if data.stage == DealStage.LOST and not data.lost_reason:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indique pourquoi la vente est perdue : c'est utile pour progresser")
    if data.stage != deal.stage:
        session.add(DealStageChange(deal_id=deal.id, from_stage=deal.stage, to_stage=data.stage, changed_by=user.id))
        deal.stage = data.stage
        deal.closed_at = datetime.now(timezone.utc) if data.stage in CLOSED else None
    deal.lost_reason = data.lost_reason if data.stage == DealStage.LOST else None
    await session.commit()
    return await _one_out(session, deal_id)


@router.delete("/{deal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_deal(deal_id: int, user: User = Depends(require_roles(Role.MANAGER)),
                      session: AsyncSession = Depends(get_session)):
    """Pour une erreur de saisie. Une vente qui n'aboutit pas se marque « perdue »."""
    deal = await session.scalar(select(Deal).where(Deal.id == deal_id).options(selectinload(Deal.history)))
    if not deal:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vente en cours introuvable")
    await session.delete(deal)
    await session.commit()
