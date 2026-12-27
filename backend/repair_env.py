"""
Répare la connexion de ClientFlow à PostgreSQL : python repair_env.py
Reprend la connexion locale de StockMaster (qui fonctionne déjà), vérifie la base « clientflow »,
la crée si elle manque, puis met à jour le fichier .env. Aucun mot de passe n'est affiché.
"""
import asyncio
import os
import secrets
from pathlib import Path

import asyncpg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parent
ENV = BACKEND / ".env"
STOCKMASTER_ENV = BACKEND.parent.parent / "stockmaster" / "backend" / ".env"
DB = "clientflow"


async def connect(url, database):
    return await asyncpg.connect(
        host=url.host, port=url.port or 5432, user=url.username, password=url.password,
        database=database, ssl=False, timeout=15,
    )


async def main():
    if os.environ.get("DATABASE_URL"):
        raise SystemExit("ARRÊT : ce terminal contient une variable DATABASE_URL, qui passe avant le fichier .env.\n"
                         "Ferme ce terminal, ouvres-en un nouveau, puis relance.")
    if not STOCKMASTER_ENV.exists():
        raise SystemExit(f"ARRÊT : fichier introuvable : {STOCKMASTER_ENV}")
    raw = dotenv_values(STOCKMASTER_ENV).get("DATABASE_URL")
    if not raw:
        raise SystemExit("ARRÊT : pas de DATABASE_URL dans le .env de StockMaster.")
    url = make_url(raw.strip())
    if url.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("ARRÊT : le .env de StockMaster pointe vers une base en ligne. Je ne touche à rien.")
    if url.host == "localhost":
        url = url.set(host="127.0.0.1")

    old = dotenv_values(ENV) if ENV.exists() else {}
    if old.get("DATABASE_URL"):
        mine = make_url(old["DATABASE_URL"])
        print("Mot de passe  :", "identique à StockMaster" if mine.password == url.password else "DIFFÉRENT de StockMaster")
        print("Port          :", "identique" if (mine.port or 5432) == (url.port or 5432) else f"DIFFÉRENT ({mine.port} / {url.port})")

    try:
        conn = await connect(url, url.database)
    except Exception as err:
        raise SystemExit(f"ARRÊT : même la connexion de StockMaster échoue : {type(err).__name__} : {err}\n"
                         "PostgreSQL est peut-être arrêté. Envoie-moi ce message.")
    print("PostgreSQL    : connexion OK")
    try:
        if await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", DB):
            print("Base          : clientflow existe")
        else:
            similar = await conn.fetch("SELECT datname FROM pg_database WHERE lower(trim(datname)) LIKE 'client%'")
            if similar:
                print("Bases proches :", ", ".join(repr(r["datname"]) for r in similar))
            await conn.execute(f'CREATE DATABASE "{DB}"')
            print("Base          : clientflow n'existait pas, je l'ai créée")
    finally:
        await conn.close()

    await (await connect(url, DB)).close()
    final = url.set(drivername="postgresql+asyncpg", database=DB, query={"ssl": "disable"})
    values = {"BUSINESS_TIMEZONE": "America/Winnipeg"} | {k: v for k, v in old.items() if v}
    values["DATABASE_URL"] = final.render_as_string(hide_password=False)
    values.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
    ENV.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")  # garde les autres réglages
    print("Fichier .env  : corrigé")
    print("TOUT EST BON : lance maintenant  alembic upgrade head")


if __name__ == "__main__":
    # Boucle « Selector » : sous Windows, elle laisse voir la vraie erreur de PostgreSQL
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
