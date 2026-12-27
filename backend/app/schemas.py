"""Types communs aux différents écrans."""
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints


def _blank_to_none(value):
    """Un champ laissé vide dans un formulaire = pas de valeur."""
    return None if isinstance(value, str) and not value.strip() else value


BlankToNone = BeforeValidator(_blank_to_none)
Province = Literal["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"]
Language = Literal["fr", "en"]


def text(max_length: int, min_length: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)]


Name = text(150, 2)
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=r"^\+?[0-9 ().\-]{6,40}$")]
Limit = Annotated[int, Field(ge=1, le=100)]
Offset = Annotated[int, Field(ge=0)]
