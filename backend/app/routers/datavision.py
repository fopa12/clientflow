from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.services.datavision_export import configured, export_page, verify

router = APIRouter(prefix="/integrations/datavision", tags=["Lien DataVision"])


class ExportIn(BaseModel):
    kind: Literal["customers", "deals"]
    cursor: int = Field(0, ge=0)  # reprendre après ce numéro (pages de 500)


@router.post("/export")
async def export(
    request: Request,
    x_datavision_timestamp: str | None = Header(None),
    x_datavision_signature: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
):
    """Lecture seule, demande signée par DataVision (HMAC-SHA256, valable 5 minutes). Ni nom, ni e-mail."""
    if not configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Lien DataVision non configuré")
    body = await request.body()
    verify(body, x_datavision_timestamp, x_datavision_signature)
    try:
        wanted = ExportIn.model_validate_json(body)
    except ValidationError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Demande invalide")
    return await export_page(session, wanted.kind, wanted.cursor)
