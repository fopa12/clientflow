"""
Essai des e-mails sans rien envoyer : python try_emails.py
Écrit chaque modèle, en français et en anglais, dans le dossier « outbox », puis ouvre ce dossier.
"""
import asyncio
import os

os.environ["EMAIL_MODE"] = "folder"  # avant d'importer l'application : aucun vrai envoi possible

from sqlalchemy import select  # noqa: E402

from app.database import SessionLocal, engine  # noqa: E402
from app.models import Contact, EmailTemplate  # noqa: E402
from app.services.mailer import OUTBOX, Mailer, build_message  # noqa: E402

PEOPLE = [("Hélène Tremblay", "fr"), ("Marc Dubois", "en")]


async def main():
    async with SessionLocal() as session:
        templates = (await session.scalars(select(EmailTemplate).order_by(EmailTemplate.id))).all()
    await engine.dispose()
    if not templates:
        raise SystemExit("Aucun modèle : lance d'abord  python -m app.seed_emails")
    mailer = Mailer()
    for template in templates:
        for name, language in PEOPLE:
            contact = Contact(full_name=name, email=f"essai-{template.id}-{language}@example.com",
                              language=language, unsubscribe_token="exemple")
            mailer.send(build_message(template, contact))
    print(f"{len(templates) * len(PEOPLE)} e-mails écrits dans : {OUTBOX}\nAucun n'a été envoyé.")
    if hasattr(os, "startfile"):
        os.startfile(OUTBOX)


asyncio.run(main())
