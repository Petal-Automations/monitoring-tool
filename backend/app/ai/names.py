"""Employees have a code at the AI provider, such as Person_3. Their names never leave WorkPulse."""

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable

from app.core.errors import ApiError

CODE = re.compile(r"\bPerson_\d+\b")
HIDDEN = "[another person]"
_EMAIL = re.compile(r"\S+@\S+")
# First names that are ordinary words as well. They count as names only inside a full name.
_WORDS = frozenset(
    {
        *("will", "may", "mark", "rose", "grace", "joy", "june", "april", "august", "sunny"),
        *("art", "bill", "frank", "rich", "hope", "faith", "dawn", "summer"),
        *("the", "and", "for", "all", "team", "van", "der", "den", "del", "bin"),
    }
)


class Names:
    """Codes for the people that someone can see. Everyone else in the organization is hidden."""

    def __init__(self, visible: Iterable[tuple[uuid.UUID, str]], hidden: Iterable[str] = ()):
        self._people = {f"Person_{i}": person for i, person in enumerate(visible, 1)}
        self._codes = {person_id: code for code, (person_id, _) in self._people.items()}
        self._hidden = list(hidden)

    def code(self, person_id: uuid.UUID) -> str:
        return self._codes[person_id]

    def person(self, code: str) -> uuid.UUID | None:
        found = self._people.get(code)
        return found[0] if found else None

    def reveal(self, text: str) -> str:
        return CODE.sub(lambda m: self._people[m[0]][1] if m[0] in self._people else m[0], text)

    def conceal(self, text: str) -> str:
        """Replace full names, and then single names, with codes."""
        # Someone could type a code, which would then turn into a name in the answer.
        text = _EMAIL.sub("[email]", CODE.sub("[code]", text))
        full: dict[str, set[str]] = defaultdict(set)
        single: dict[str, set[str]] = defaultdict(set)
        known = [(code, name) for code, (_, name) in self._people.items()]
        for code, name in [*known, *((HIDDEN, name) for name in self._hidden)]:
            parts = name.lower().split()
            full[" ".join(parts)].add(code)
            for part in parts:
                if len(part) > 2 and part not in _WORDS:
                    single[part].add(code)
        for table in (full, single):
            text = self._replace(text, table)
        return text

    def _replace(self, text: str, table: dict[str, set[str]]) -> str:
        if not table:
            return text

        def code(match: re.Match[str]) -> str:
            codes = table[" ".join(match[0].lower().split())]
            seen = codes - {HIDDEN}
            if len(seen) > 1:
                raise ApiError(422, "ambiguous_name", "More than one person has this name.")
            return next(iter(seen or codes))

        # The longest first, so that "Asha Rao Patel" is not taken for "Asha Rao".
        names = sorted(table, key=len, reverse=True)
        pattern = "|".join(r"\s+".join(map(re.escape, name.split())) for name in names)
        return re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", code, text, flags=re.IGNORECASE)
