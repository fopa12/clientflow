"""
Prépare la démo publique : python setup_demo.py
Crée production.demo.env, à coller dans Vercel. Ce fichier ne va jamais sur GitHub.
"""
import secrets
from pathlib import Path

ENV = Path(__file__).resolve().parent / "production.demo.env"
if ENV.exists():
    raise SystemExit("production.demo.env existe déjà : je garde ses secrets.")
ENV.write_text(
    "DATABASE_URL=COLLE-ICI-L-ADRESSE-DE-LA-BASE-DEMO\n"
    "DEMO_MODE=true\n"
    f"SECRET_KEY={secrets.token_urlsafe(48)}\n"
    f"CRON_SECRET={secrets.token_urlsafe(48)}\n"
    "PUBLIC_URL=https://kamershoes-clientflow-demo-api.vercel.app\n"
    "ALLOWED_ORIGINS=https://kamershoes-clientflow-demo.vercel.app\n", encoding="utf-8")
print("production.demo.env : créé. Ne le montre jamais, même en capture d'écran.")
