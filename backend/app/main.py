from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.routers import auth, companies, contacts, datavision, deals, emails, integrations, public_config, tasks

app = FastAPI(
    title="ClientFlow API",
    description="CRM : clients, prospects et relances — connecté à Kamershoes Canada et StockMaster",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(public_config.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(contacts.router, prefix="/api")
app.include_router(companies.router, prefix="/api")
app.include_router(deals.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(emails.router, prefix="/api")
app.include_router(emails.public, prefix="/api")
app.include_router(integrations.router, prefix="/api")
app.include_router(datavision.router, prefix="/api")


@app.get("/", include_in_schema=False)
async def root():
    return {"application": "ClientFlow API", "documentation": "/docs", "etat": "/api/health"}


@app.get("/api/health", tags=["Système"])
async def health(session: AsyncSession = Depends(get_session)):
    """Vérifie que l'API répond ET que la base de données est joignable."""
    await session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
