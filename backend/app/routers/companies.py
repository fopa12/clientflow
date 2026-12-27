from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.deps import get_current_user, require_roles
from app.models import Company, Contact, Role, User
from app.schemas import BlankToNone, Phone, Province, text
from app.services.search import matches

router = APIRouter(prefix="/companies", tags=["Entreprises"])


class CompanyIn(BaseModel):
    name: text(200, 2)
    website: Annotated[text(255) | None, BlankToNone] = None
    phone: Annotated[Phone | None, BlankToNone] = None
    city: Annotated[text(100) | None, BlankToNone] = None
    province: Annotated[Province | None, BlankToNone] = None


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    website: str | None
    phone: str | None
    city: str | None
    province: str | None
    contact_count: int = 0


@router.get("", response_model=list[CompanyOut])
async def list_companies(q: str | None = None, _: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    count = select(func.count(Contact.id)).where(Contact.company_id == Company.id).scalar_subquery()
    query = select(Company, count).order_by(func.lower(Company.name)).limit(200)
    if q and q.strip():
        query = query.where(matches(Company.name, q.strip()))
    out = []
    for company, contact_count in await session.execute(query):
        item = CompanyOut.model_validate(company)
        item.contact_count = contact_count
        out.append(item)
    return out


async def _refuse_duplicate(session: AsyncSession, name: str, except_id: int | None = None):
    query = select(Company.id).where(func.lower(Company.name) == name.lower())
    if except_id:
        query = query.where(Company.id != except_id)
    if await session.scalar(query.limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Une entreprise porte déjà ce nom")


@router.post("", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
async def create_company(data: CompanyIn, _: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    await _refuse_duplicate(session, data.name)
    company = Company(**data.model_dump())
    session.add(company)
    await session.commit()
    return company


@router.put("/{company_id}", response_model=CompanyOut)
async def update_company(company_id: int, data: CompanyIn, _: User = Depends(require_roles(Role.MANAGER)),
                         session: AsyncSession = Depends(get_session)):
    company = await session.get(Company, company_id)
    if not company:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise introuvable")
    await _refuse_duplicate(session, data.name, company_id)
    for field, value in data.model_dump().items():
        setattr(company, field, value)
    await session.commit()
    item = CompanyOut.model_validate(company)
    item.contact_count = await session.scalar(select(func.count(Contact.id)).where(Contact.company_id == company_id))
    return item
