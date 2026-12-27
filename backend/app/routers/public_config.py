"""Lu par la page de connexion, sans être connecté : est-ce la démo, et avec quels comptes ?"""
from fastapi import APIRouter

from app.config import settings
from app.demo import ACCOUNTS, DOMAIN, PASSWORD, reset

router = APIRouter(tags=["Public"])


@router.get("/config")
async def public_config():
    if not settings.demo_mode:
        return {"demo": False}
    await reset(only_if_empty=True)  # première visite : la démo se remplit toute seule
    return {"demo": True, "password": PASSWORD,
            "accounts": [{"email": login + DOMAIN, "name": name, "role": role.value} for login, name, role in ACCOUNTS]}
