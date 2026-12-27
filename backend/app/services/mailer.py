"""Fabrication et envoi des e-mails : texte + HTML, pied de page légal et lien de désabonnement."""
import html
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from app.config import BACKEND_DIR, settings
from app.models import Contact, EmailTemplate

OUTBOX = BACKEND_DIR / "outbox"
VARIABLE = re.compile(r"\{\{\s*(\w+)\s*\}\}")
VARIABLES = ("first_name", "full_name", "company")  # seules variables permises dans un modèle

FOOTER = {
    "fr": ("Vous recevez ce message parce que vous êtes en contact avec {company}.", "Se désabonner"),
    "en": ("You are receiving this message because you are in contact with {company}.", "Unsubscribe"),
}


def unknown_variables(*texts: str) -> list[str]:
    return sorted({name for text in texts for name in VARIABLE.findall(text) if name not in VARIABLES})


def mail_problem() -> str | None:
    """Ce qui manque pour envoyer, ou None si tout est prêt."""
    if settings.demo_mode:
        return None  # la démo simule l'envoi
    if settings.email_mode == "off":
        return "L'envoi d'e-mails est désactivé (EMAIL_MODE=off)"
    if settings.email_mode == "smtp":
        missing = [name for name in ("smtp_user", "smtp_password", "mailing_address") if not getattr(settings, name).strip()]
        if not settings.public_url.startswith("https://"):
            missing.append("public_url en https")
        if missing:
            return "Réglages d'e-mail incomplets : " + ", ".join(m.upper() if " " not in m else m for m in missing)
    return None


def unsubscribe_url(contact: Contact) -> str:
    return f"{settings.public_url.rstrip('/')}/api/unsubscribe/{contact.unsubscribe_token}"


def _fill(text: str, contact: Contact) -> str:
    values = {"full_name": contact.full_name, "first_name": contact.full_name.split()[0], "company": settings.company_name}
    return VARIABLE.sub(lambda m: values.get(m.group(1), ""), text)


def render(template: EmailTemplate, contact: Contact, language: str | None = None) -> dict:
    """Renvoie subject, text et html, dans la langue du contact."""
    lang = language or contact.language
    subject = " ".join(_fill(template.subject_en if lang == "en" else template.subject_fr, contact).split())
    body = _fill(template.body_en if lang == "en" else template.body_fr, contact).strip()
    reason, unsubscribe = FOOTER["en" if lang == "en" else "fr"]
    reason, url = reason.format(company=settings.company_name), unsubscribe_url(contact)
    sender = " · ".join(x for x in (settings.company_name, settings.mailing_address) if x)

    text = f"{body}\n\n--\n{sender}\n{reason}\n{unsubscribe} : {url}\n"
    # Tout est échappé : un nom de client ne peut pas injecter de HTML dans le message
    paragraphs = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in re.split(r"\n\s*\n", body))
    page = (
        f'<!DOCTYPE html><html lang="{"en" if lang == "en" else "fr"}"><head><meta charset="utf-8">'
        f"<title>{html.escape(subject)}</title></head>"
        '<body style="margin:0;background:#f6f3ee;padding:24px 12px;font-family:Arial,sans-serif">'
        '<div style="max-width:560px;margin:auto;background:#ffffff;padding:28px;color:#222222;font-size:16px;line-height:1.5">'
        f'<p style="font-size:18px;font-weight:bold;margin-top:0">{html.escape(settings.company_name)}</p>{paragraphs}'
        '<hr style="border:0;border-top:1px solid #dddddd;margin:24px 0">'
        f'<p style="font-size:13px;color:#555555">{html.escape(sender)}<br>{html.escape(reason)}<br>'
        f'<a href="{html.escape(url)}" style="color:#555555">{unsubscribe}</a></p></div></body></html>'
    )
    return {"subject": subject, "text": text, "html": page}


def build_message(template: EmailTemplate, contact: Contact) -> EmailMessage:
    content = render(template, contact)
    message = EmailMessage()
    message["Subject"] = content["subject"]
    message["From"] = formataddr((settings.company_name, settings.smtp_user or "essai@localhost"))
    message["To"] = contact.email
    message["Message-ID"] = make_msgid(domain="clientflow.local")
    # Bouton « Se désabonner » affiché par Gmail et Outlook, en un clic
    message["List-Unsubscribe"] = f"<{unsubscribe_url(contact)}>"
    message["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    message.set_content(content["text"])
    message.add_alternative(content["html"], subtype="html")
    return message


class Mailer:
    """Garde une seule connexion SMTP pour toute une série d'envois. Appels bloquants : à lancer dans un thread."""

    def __init__(self):
        self._smtp: smtplib.SMTP | None = None

    def send(self, message: EmailMessage) -> None:
        if settings.demo_mode:
            return  # jamais de vrai envoi depuis la démo, quels que soient les autres réglages
        if settings.email_mode == "folder":
            self._write(message)
            return
        try:
            if self._smtp is None:
                self._smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
                self._smtp.starttls()
                self._smtp.login(settings.smtp_user, settings.smtp_password)
            self._smtp.send_message(message)
        except Exception:
            self.close()  # connexion peut-être abîmée : la prochaine tentative en ouvre une neuve
            raise

    def _write(self, message: EmailMessage) -> None:
        OUTBOX.mkdir(exist_ok=True)
        who = re.sub(r"[^A-Za-z0-9]+", "-", message["To"]).strip("-")
        name = f"{datetime.now():%Y%m%d-%H%M%S-%f}-{who}.html"
        part = message.get_body(preferencelist=("html",))
        header = f"<!-- À : {html.escape(message['To'])} | Objet : {html.escape(message['Subject'])} -->\n"
        Path(OUTBOX / name).write_text(header + part.get_content(), encoding="utf-8")

    def close(self) -> None:
        if self._smtp is not None:
            try:
                self._smtp.quit()
            except Exception:
                pass
            self._smtp = None
