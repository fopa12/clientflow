import os
import zoneinfo
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Fuseaux horaires : toujours ceux du paquet « tzdata » (requirements.txt), jamais ceux de l'hébergeur,
# qui peuvent ignorer que le Manitoba ne change plus d'heure depuis novembre 2026.
zoneinfo.reset_tzpath(to=[])

BACKEND_DIR = Path(__file__).resolve().parent.parent  # dossier backend, où qu'on lance l'application


class Settings(BaseSettings):
    """Lit les réglages dans le fichier .env en local, ou dans les variables d'environnement de Vercel."""
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    secret_key: str = "change-moi"
    access_token_expire_minutes: int = 60

    # Limite des tentatives de connexion
    login_max_failures: int = 5        # par e-mail
    login_max_failures_ip: int = 20    # par adresse IP (plusieurs e-mails essayés)
    login_window_minutes: int = 15

    # Liens avec les autres applications : un secret différent par lien. Vide = lien désactivé.
    kamershoes_webhook_secret: str | None = None   # Kamershoes -> ClientFlow
    stockmaster_webhook_secret: str | None = None  # StockMaster -> ClientFlow

    # DataVision (analyse) : export en lecture seule, sans nom ni e-mail (vide = fermé).
    datavision_secret: str | None = None      # IDENTIQUE à CLIENTFLOW_SECRET côté DataVision
    customer_key_secret: str | None = None    # anonymise les clients ; IDENTIQUE dans StockMaster, jamais donné à DataVision

    # E-mails. off = rien ne part ; folder = fichiers dans le dossier outbox (essais sur ce PC) ; smtp = vrais envois
    email_mode: Literal["off", "folder", "smtp"] = "off"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""  # Gmail : un mot de passe d'application, jamais celui du compte
    company_name: str = "Kamershoes Canada"
    mailing_address: str = ""  # adresse postale, obligatoire au bas des e-mails publicitaires (LCAP)
    public_url: str = "http://localhost:8001"  # adresse de cette API, pour le lien de désabonnement
    cron_secret: str | None = None  # protège l'envoi quotidien automatique

    # Pooler de connexions (Supabase / Neon en ligne). Vide = détection automatique.
    db_pooler: bool | None = None

    # Démo publique : données fictives remises à zéro chaque nuit, aucun e-mail, aucun achat réel
    demo_mode: bool = False

    allowed_origins: str = ""  # adresses d'interfaces autorisées en plus (séparées par des virgules)
    business_timezone: str = "America/Winnipeg"

    @field_validator("database_url")
    @classmethod
    def use_asyncpg(cls, v: str) -> str:
        """
        Accepte l'adresse telle que Supabase ou Neon la donne et l'adapte au pilote asyncpg :
        postgresql:// -> postgresql+asyncpg://, sslmode=… -> ssl=…, channel_binding retiré (non géré par asyncpg).
        """
        v = v.strip()
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                v = "postgresql+asyncpg://" + v[len(prefix):]
        if "?" in v:
            base, query = v.split("?", 1)
            params = []
            for part in query.split("&"):
                key = part.split("=", 1)[0]
                if key == "channel_binding" or not part:
                    continue
                params.append("ssl=" + part.split("=", 1)[1] if key == "sslmode" else part)
            v = base + ("?" + "&".join(params) if params else "")
        return v

    @model_validator(mode="after")
    def refuse_weak_secret_online(self):
        if os.environ.get("VERCEL") and (self.secret_key == "change-moi" or len(self.secret_key) < 32):
            raise ValueError("SECRET_KEY absente ou trop courte : ajoute-la dans les variables d'environnement Vercel")
        return self

    @property
    def use_db_pooler(self) -> bool:
        if self.db_pooler is not None:
            return self.db_pooler
        url = self.database_url
        return "pooler.supabase.com" in url or "-pooler." in url or bool(os.environ.get("VERCEL"))

    @property
    def cors_origins(self) -> list[str]:
        # 5174 : StockMaster utilise déjà 5173, les deux interfaces peuvent tourner en même temps
        local = ["http://localhost:5174", "http://127.0.0.1:5174"]
        return local + [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]


settings = Settings()
