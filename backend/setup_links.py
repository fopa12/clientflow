"""
Prépare les liens avec Kamershoes et StockMaster (à lancer une seule fois) : python setup_links.py
Génère un secret par lien et l'ajoute au fichier .env. Les secrets ne sont pas affichés.
"""
import secrets
from pathlib import Path

from dotenv import dotenv_values

ENV = Path(__file__).resolve().parent / ".env"
if not ENV.exists():
    raise SystemExit("ARRÊT : fichier .env absent. Lance d'abord repair_env.py.")

values = dotenv_values(ENV)
text = ENV.read_text(encoding="utf-8").rstrip("\n") + "\n"
for name in ("KAMERSHOES_WEBHOOK_SECRET", "STOCKMASTER_WEBHOOK_SECRET"):
    if values.get(name):
        print(f"{name} : existe déjà")
    else:
        text += f"{name}={secrets.token_urlsafe(48)}\n"
        print(f"{name} : créé")
ENV.write_text(text, encoding="utf-8")
print("Liens prêts : redémarre ClientFlow.")
