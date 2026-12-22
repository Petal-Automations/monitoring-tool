"""Compare what the model wrote with the facts it names. Pure functions."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from app.ai.names import CODE

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_UNITS = (
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty"
)
_WORD_NUMBERS = {word: Decimal(i) for i, word in enumerate(_UNITS.split(), 2)}
# An amount in words that no fact can confirm.
_VAGUE = re.compile(
    r"\b(half|halved|twice|thrice|doubled?|tripled?|quarters?|thirds?|dozens?|hundreds?|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|thousands?)\b"
)


@dataclass(frozen=True)
class Fact:
    id: str
    label: str
    value: str

    @property
    def text(self) -> str:
        return f"{self.label}: {self.value}"


def numbers(text: str) -> set[Decimal]:
    """The numbers in a text, without the digits of codes. Commas separate thousands."""
    text = CODE.sub(" ", text)
    found = {Decimal(match.replace(",", "")) for match in _NUMBER.findall(_plain(text))}
    words = re.findall(r"[a-z]+", text.lower())
    return found | {_WORD_NUMBERS[word] for word in words if word in _WORD_NUMBERS}


def _plain(text: str) -> str:
    # Dates such as 14.12.2026 are no numbers with a comma.
    return re.sub(r"(\d+)\.(\d+)\.(\d+)", r"\1 \2 \3", text)


def is_supported(
    text: str, cited: Iterable[str], facts: Mapping[str, Fact], allowed: str = ""
) -> bool:
    """Every number and person in the text has to be in one of the facts that it names.

    ``allowed`` holds what is always known, such as the days that the summary is about.
    """
    named = [facts[i] for i in cited if i in facts]
    if not named:
        return False
    known = " ; ".join([allowed, *(fact.text for fact in named)])
    # A team can be called "Third floor".
    if any(word not in known.lower() for word in _VAGUE.findall(text.lower())):
        return False
    return numbers(text) <= numbers(known) and set(CODE.findall(text)) <= set(CODE.findall(known))
