"""
Ajoute 4 modèles d'e-mails (français et anglais) et 4 règles de relance, toutes ÉTEINTES.
Lancer depuis le dossier backend :  python -m app.seed_emails
Peut être relancé : ce qui existe déjà n'est pas modifié.
"""
import asyncio

from sqlalchemy import select

from app.database import SessionLocal, engine
from app.models import AutomationRule, EmailTemplate, Trigger

ITEMS = [
    ("Bienvenue", Trigger.CONTACT_CREATED, 1,
     "Bienvenue chez {{company}}, {{first_name}}",
     "Bonjour {{first_name}},\n\nMerci de votre intérêt pour {{company}}. Nos chaussures, babouches et sacs en cuir sont faits "
     "à la main à Douala, puis expédiés depuis Winnipeg.\n\nUne question sur un modèle ou une pointure ? Répondez simplement à ce "
     "message.\n\nL'équipe {{company}}",
     "Welcome to {{company}}, {{first_name}}",
     "Hello {{first_name}},\n\nThank you for your interest in {{company}}. Our leather shoes, babouches and bags are handmade in "
     "Douala, then shipped from Winnipeg.\n\nAny question about a style or a size? Just reply to this message.\n\nThe {{company}} team"),
    ("Demande d'avis", Trigger.PURCHASE, 14,
     "{{first_name}}, votre achat vous plaît-il ?",
     "Bonjour {{first_name}},\n\nVous avez récemment choisi {{company}}, merci ! La pointure est-elle bonne ? Le cuir vous "
     "plaît-il ?\n\nRépondez à ce message en deux lignes : votre avis aide directement nos artisans.\n\nL'équipe {{company}}",
     "{{first_name}}, how do you like your purchase?",
     "Hello {{first_name}},\n\nYou recently chose {{company}}, thank you! Is the size right? Do you like the leather?\n\nReply with "
     "a line or two: your feedback goes straight to our artisans.\n\nThe {{company}} team"),
    ("Suivi de proposition", Trigger.DEAL_STALE, 5,
     "Avez-vous des questions, {{first_name}} ?",
     "Bonjour {{first_name}},\n\nNous avons échangé il y a quelques jours. Avez-vous eu le temps d'y réfléchir ?\n\nSi un point "
     "reste à préciser (quantités, pointures, délais), répondez à ce message.\n\nL'équipe {{company}}",
     "Any questions, {{first_name}}?",
     "Hello {{first_name}},\n\nWe spoke a few days ago. Have you had time to think it over?\n\nIf anything needs clarifying "
     "(quantities, sizes, delivery times), just reply to this message.\n\nThe {{company}} team"),
    ("Sans achat depuis 90 jours", Trigger.NO_PURCHASE, 90,
     "Des nouvelles de l'atelier, {{first_name}}",
     "Bonjour {{first_name}},\n\nVotre dernier achat chez {{company}} remonte à quelques mois. Si vous cherchez une nouvelle paire "
     "ou un cadeau, nous serons heureux de vous conseiller.\n\nRépondez à ce message avec le modèle ou la pointure souhaités.\n\n"
     "L'équipe {{company}}",
     "News from the workshop, {{first_name}}",
     "Hello {{first_name}},\n\nIt has been a few months since your last purchase from {{company}}. If you are looking for a new "
     "pair or a gift, we would be happy to help.\n\nReply with the style or size you have in mind.\n\nThe {{company}} team"),
]


async def main():
    added = 0
    async with SessionLocal() as session:
        for name, trigger, delay, subject_fr, body_fr, subject_en, body_en in ITEMS:
            template = await session.scalar(select(EmailTemplate).where(EmailTemplate.name == name))
            if not template:
                template = EmailTemplate(name=name, subject_fr=subject_fr, body_fr=body_fr,
                                         subject_en=subject_en, body_en=body_en, is_marketing=True)
                session.add(template)
                await session.flush()
                added += 1
            if not await session.scalar(select(AutomationRule.id).where(AutomationRule.name == name)):
                session.add(AutomationRule(name=name, trigger=trigger, delay_days=delay, template_id=template.id, is_active=False))
        await session.commit()
    await engine.dispose()
    print(f"{added} modèle(s) ajouté(s). Les règles sont éteintes : aucun e-mail ne partira tout seul.")


if __name__ == "__main__":
    asyncio.run(main())
