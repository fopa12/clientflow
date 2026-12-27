"""
Prépare la mise en ligne : python setup_production.py
Crée deux fichiers, qui ne vont jamais sur GitHub :
- production.sql : les tables, les modèles d'e-mails et ton compte administrateur, à coller dans l'éditeur SQL de Neon ;
- production.env : les réglages secrets, à coller dans Vercel.
Rien n'est envoyé sur Internet par ce script, et ton mot de passe n'y est écrit que haché (bcrypt).
"""
import getpass
import io
import secrets
from contextlib import redirect_stdout
from pathlib import Path

from alembic import command
from alembic.config import Config
from email_validator import EmailNotValidError, validate_email

from app.security import hash_password, password_problem
from app.seed_emails import ITEMS

BACKEND = Path(__file__).resolve().parent
SQL, ENV = BACKEND / "production.sql", BACKEND / "production.env"
API_URL = "https://kamershoes-clientflow-api.vercel.app"


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def tables() -> str:
    """Le SQL exact de la migration Alembic, sans se connecter à une base."""
    out = io.StringIO()
    config = Config(str(BACKEND / "alembic.ini"), output_buffer=out)
    with redirect_stdout(io.StringIO()):
        command.upgrade(config, "head", sql=True)
    sql = out.getvalue().strip()
    assert sql.startswith("BEGIN;") and sql.endswith("COMMIT;"), "SQL inattendu"
    return sql.removesuffix("COMMIT;")


def emails() -> str:
    lines = []
    for name, trigger, delay, subject_fr, body_fr, subject_en, body_en in ITEMS:
        texts = ", ".join(quote(x) for x in (name, subject_fr, body_fr, subject_en, body_en))
        lines.append("INSERT INTO email_templates (name, subject_fr, body_fr, subject_en, body_en, is_marketing) "
                     f"VALUES ({texts}, true);")
        lines.append("INSERT INTO automation_rules (name, trigger, delay_days, template_id, is_active) "
                     f"SELECT {quote(name)}, {quote(trigger.value)}, {delay}, id, false FROM email_templates WHERE name = {quote(name)};")
    return "\n".join(lines)


def main():
    print("=== Ton compte administrateur pour la version en ligne ===")
    try:
        email = validate_email(input("E-mail : ").strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise SystemExit("Adresse e-mail invalide. Relance la commande.")
    name = input("Nom complet : ").strip()
    if not 2 <= len(name) <= 150:
        raise SystemExit("Nom trop court ou trop long. Relance la commande.")
    password = getpass.getpass("Nouveau mot de passe, différent de celui de ton PC (il ne s'affiche pas) : ")
    if problem := password_problem(password):
        raise SystemExit(f"{problem}. Relance la commande.")
    if getpass.getpass("Retape le mot de passe : ") != password:
        raise SystemExit("Les deux mots de passe ne correspondent pas. Relance la commande.")

    admin = ("INSERT INTO users (email, hashed_password, full_name, role, language, is_active) "
             f"VALUES ({quote(email)}, {quote(hash_password(password))}, {quote(name)}, 'admin', 'fr', true);")
    SQL.write_text(f"{tables()}\n{emails()}\n\n{admin}\n\nCOMMIT;\n", encoding="utf-8")
    print("production.sql : créé")

    if ENV.exists():
        print("production.env : existe déjà, je garde ses secrets")
    else:
        ENV.write_text(
            "DATABASE_URL=COLLE-ICI-L-ADRESSE-DE-NEON\n"
            f"SECRET_KEY={secrets.token_urlsafe(48)}\n"
            f"CRON_SECRET={secrets.token_urlsafe(48)}\n"
            f"KAMERSHOES_WEBHOOK_SECRET={secrets.token_urlsafe(48)}\n"
            f"STOCKMASTER_WEBHOOK_SECRET={secrets.token_urlsafe(48)}\n"
            f"PUBLIC_URL={API_URL}\n"
            "EMAIL_MODE=off\n", encoding="utf-8")
        print("production.env : créé")
    print("Ne montre jamais ces deux fichiers, même en capture d'écran.")


if __name__ == "__main__":
    main()
