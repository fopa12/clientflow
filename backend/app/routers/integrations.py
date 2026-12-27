"""Liens avec Kamershoes et StockMaster : réception des achats, et écran de suivi pour le gérant."""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.deps import require_roles
from app.models import Contact, IntegrationEvent, Role, Source, User
from app.schemas import Limit, Offset
from app.services.integration import apply_event, link_event, receive_order, secret_for, verify_signature

router = APIRouter(prefix="/integrations", tags=["Liens Kamershoes et StockMaster"])
can_manage = require_roles(Role.MANAGER)
MAX_BODY = 100_000  # octets


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source: Source
    external_ref: str
    status: str
    message: str | None
    payload: dict
    attempts: int
    created_at: datetime


class EventPage(BaseModel):
    total: int
    items: list[EventOut]


class LinkIn(BaseModel):
    contact_id: int


# ---------- Réception (appelée par les deux autres applications) ----------

@router.post("/{source}/orders")
async def receive(
    source: Literal["kamershoes", "stockmaster"],
    request: Request,
    x_clientflow_timestamp: str | None = Header(None),
    x_clientflow_signature: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
):
    """
    En-têtes : X-ClientFlow-Timestamp (secondes Unix) et
    X-ClientFlow-Signature = « sha256= » + HMAC-SHA256(secret, timestamp + "." + corps).
    """
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Message trop volumineux")
    verify_signature(Source(source), body, x_clientflow_timestamp, x_clientflow_signature)
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "JSON invalide")
    event = await receive_order(session, Source(source), payload)
    return {"status": event.status, "message": event.message}


# ---------- Écran de suivi ----------

@router.get("/status")
async def links_status(_: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(IntegrationEvent.source, IntegrationEvent.status, func.count(), func.max(IntegrationEvent.created_at))
        .group_by(IntegrationEvent.source, IntegrationEvent.status))).all()
    out = {}
    for source in (Source.KAMERSHOES, Source.STOCKMASTER):
        mine = [r for r in rows if r[0] == source]
        out[source.value] = {
            "configured": settings.demo_mode or bool(secret_for(source)),
            "counts": {state: count for _, state, count, _ in mine},
            "last_event_at": max((last for *_, last in mine), default=None),
        }
    return out


@router.get("/events", response_model=EventPage)
async def list_events(source: Source | None = None, event_status: str | None = None,
                      limit: Limit = 50, offset: Offset = 0,
                      _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    filters = []
    if source:
        filters.append(IntegrationEvent.source == source)
    if event_status:
        filters.append(IntegrationEvent.status == event_status)
    total = await session.scalar(select(func.count(IntegrationEvent.id)).where(*filters))
    items = await session.scalars(select(IntegrationEvent).where(*filters)
                                  .order_by(IntegrationEvent.id.desc()).limit(limit).offset(offset))
    return EventPage(total=total, items=[EventOut.model_validate(e) for e in items])


async def _locked_event(session: AsyncSession, event_id: int) -> IntegrationEvent:
    event = await session.get(IntegrationEvent, event_id, with_for_update=True)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message introuvable")
    return event


@router.post("/events/{event_id}/retry", response_model=EventOut)
async def retry_event(event_id: int, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    event = await _locked_event(session, event_id)
    await apply_event(session, event)
    await session.commit()
    await session.refresh(event)
    return event


@router.post("/events/{event_id}/link", response_model=EventOut)
async def link(event_id: int, data: LinkIn, _: User = Depends(can_manage), session: AsyncSession = Depends(get_session)):
    """Relie à une fiche un achat reçu sans e-mail."""
    event = await _locked_event(session, event_id)
    contact = await session.get(Contact, data.contact_id, with_for_update=True)
    if not contact:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact introuvable")
    await link_event(session, event, contact)
    await session.commit()
    await session.refresh(event)
    return event
