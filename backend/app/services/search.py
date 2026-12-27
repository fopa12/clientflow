"""Recherche sans tenir compte des majuscules ni des accents : « helene » trouve « Hélène »."""
from sqlalchemy import func

ACCENTS = "àáâãäåçèéêëìíîïñòóôõöùúûüýÿ"
PLAIN = "aaaaaaceeeeiiiinooooouuuuyy"
# Majuscules accentuées aussi : selon la langue de la base, lower() de PostgreSQL ne les convertit pas toutes
ACCENTS, PLAIN = ACCENTS + ACCENTS.upper(), PLAIN * 2


def plain(text: str) -> str:
    return text.lower().translate(str.maketrans(ACCENTS, PLAIN))


def matches(column, text: str):
    """autoescape : un « % » ou un « _ » tapé par l'utilisateur est cherché tel quel."""
    return func.translate(func.lower(column), ACCENTS, PLAIN).contains(plain(text), autoescape=True)


def phone_matches(column, text: str):
    """« 204 555 0100 » trouve « (204) 555-0100 ». None si le texte ne ressemble pas à un numéro."""
    digits = "".join(c for c in text if c.isdigit())
    if len(digits) < 3 or any(c.isalpha() for c in text):
        return None
    return func.regexp_replace(column, r"\D", "", "g").contains(digits)
