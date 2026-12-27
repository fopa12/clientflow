"""
Compare les dernières ventes de StockMaster avec ce que ClientFlow a reçu : python check_link.py
Lecture seule : rien n'est modifié, aucun secret n'est affiché.
"""
import asyncio
import urllib.error
import urllib.request
from pathlib import Path

import asyncpg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parent
MINE = dotenv_values(BACKEND / ".env")
THEIRS = dotenv_values(BACKEND.parent.parent / "stockmaster" / "backend" / ".env")


def running(name: str, url: str) -> None:
    try:
        urllib.request.urlopen(url, timeout=10)
        print(f"{name:<12}: démarré")
    except urllib.error.HTTPError as err:
        print(f"{name:<12}: démarré, mais répond une erreur {err.code}")
    except Exception:
        print(f"{name:<12}: ARRÊTÉ (rien ne répond à {url})")


async def rows(values: dict, query: str):
    url = make_url(values["DATABASE_URL"])
    if url.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("ARRÊT : un fichier .env pointe vers une base en ligne. Envoie-moi ce message.")
    conn = await asyncpg.connect(host="127.0.0.1", port=url.port or 5432, user=url.username, password=url.password,
                                 database=url.database, ssl=False, timeout=15)
    try:
        return await conn.fetch(query)
    finally:
        await conn.close()


async def main():
    running("ClientFlow", "http://127.0.0.1:8001/api/health")
    running("StockMaster", "http://127.0.0.1:8000/api/health")
    ok = bool(THEIRS.get("CLIENTFLOW_URL")) and THEIRS.get("CLIENTFLOW_WEBHOOK_SECRET") == MINE.get("STOCKMASTER_WEBHOOK_SECRET")
    print(f"{'Secret':<12}: {'identique des deux côtés' if ok else 'DIFFÉRENT ou absent'}\n")

    sales = await rows(THEIRS, "SELECT number, lower(channel::text) AS channel, lower(status::text) AS status, "
                               "customer_name, created_at FROM sales ORDER BY id DESC LIMIT 5")
    events = {e["external_ref"]: e for e in await rows(
        MINE, "SELECT external_ref, status, message FROM integration_events WHERE source = 'stockmaster'")}
    print("Dernières ventes de StockMaster sur ce PC :")
    if not sales:
        print("  aucune vente")
    for s in sales:
        event = events.get(s["number"])
        if event:
            result = f"REÇUE par ClientFlow : {event['status']} ({event['message']})"
        elif s["channel"] != "store":
            result = "commande du site : pas envoyée par StockMaster, c'est normal"
        else:
            result = "PAS REÇUE par ClientFlow"
        when = s["created_at"].astimezone().strftime("%d/%m %H:%M")
        print(f"  {s['number']} | {when} | {s['customer_name'] or 'sans nom'} | {s['status']}\n      -> {result}")


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
