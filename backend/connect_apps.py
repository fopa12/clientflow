"""
Relie, sur ce PC, Kamershoes et StockMaster à ClientFlow : python connect_apps.py
Ajoute l'adresse de ClientFlow et le bon secret à la fin de leurs fichiers .env.
Les réglages existants ne sont pas modifiés et les secrets ne sont pas affichés.
"""
from pathlib import Path

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parent
DOCUMENTS = BACKEND.parent.parent
URL = "http://127.0.0.1:8001"
APPS = {
    "StockMaster": (DOCUMENTS / "stockmaster" / "backend" / ".env", "STOCKMASTER_WEBHOOK_SECRET"),
    "Kamershoes": (DOCUMENTS / "projet-ecommerce" / "backend" / ".env", "KAMERSHOES_WEBHOOK_SECRET"),
}

mine = dotenv_values(BACKEND / ".env")
for app, (path, name) in APPS.items():
    if not mine.get(name):
        raise SystemExit("ARRÊT : secrets absents. Lance d'abord  python setup_links.py")
    if not path.exists():
        print(f"{app} : fichier .env introuvable, ignoré")
        continue
    theirs = dotenv_values(path)
    if theirs.get("CLIENTFLOW_WEBHOOK_SECRET") or theirs.get("CLIENTFLOW_URL"):
        same = theirs.get("CLIENTFLOW_WEBHOOK_SECRET") == mine[name] and theirs.get("CLIENTFLOW_URL") == URL
        print(f"{app} : " + ("déjà relié" if same else "déjà configuré AUTREMENT, je n'y touche pas : envoie-moi ce message"))
        continue
    content = path.read_bytes()
    end = b"\r\n" if b"\r\n" in content else b"\n"
    lines = [f"CLIENTFLOW_URL={URL}".encode(), f"CLIENTFLOW_WEBHOOK_SECRET={mine[name]}".encode()]
    if content and not content.endswith(b"\n"):
        content += end
    path.write_bytes(content + end.join(lines) + end)
    print(f"{app} : relié")
