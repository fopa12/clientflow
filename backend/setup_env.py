"""
Crée le fichier .env de ClientFlow (à lancer une seule fois) : python setup_env.py
Le mot de passe PostgreSQL n'est pas affiché, et la clé secrète est générée toute seule.
"""
import getpass
import secrets
from pathlib import Path
from urllib.parse import quote

ENV = Path(__file__).resolve().parent / ".env"

if ENV.exists():
    raise SystemExit("Le fichier .env existe déjà : je n'y touche pas.")

password = getpass.getpass("Mot de passe PostgreSQL (rien ne s'affiche, c'est normal) : ")
if not password:
    raise SystemExit("Mot de passe vide : relance la commande.")

ENV.write_text(
    "DATABASE_URL=postgresql+asyncpg://postgres:"
    f"{quote(password, safe='')}@127.0.0.1:5432/clientflow?ssl=disable\n"
    f"SECRET_KEY={secrets.token_urlsafe(48)}\n"
    "BUSINESS_TIMEZONE=America/Winnipeg\n",
    encoding="utf-8",
)
print("Fichier .env créé.")
