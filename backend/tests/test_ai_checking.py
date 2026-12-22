import uuid
from decimal import Decimal

import pytest

from app.ai.checking import Fact, is_supported, numbers
from app.ai.facts import change, shown
from app.ai.names import Names
from app.core.errors import ApiError

FACTS = {
    "F1": Fact(
        "F1", "Team Tier 1, attendance rate", "92.3% (before: 88%, 4.3 percentage points more)"
    ),
    "F2": Fact("F2", "Person_2, late arrivals", "3 days"),
    "F3": Fact("F3", "Program Third Floor, time in front", "1204.5 h"),
}
DAYS = "Monday 14 December 2026 to Sunday 20 December 2026 (7 days)"


@pytest.mark.parametrize(
    ("text", "cited", "expected"),
    [
        ("Tier 1 reached 92.3%, which is 4.3 percentage points more.", ["F1"], True),
        ("Between 14 and 20 December, attendance in Tier 1 was 92.3%.", ["F1"], True),
        ("Person_2 arrived late on three days.", ["F2"], True),
        ("Third Floor was in front for 1,204.5 hours.", ["F3"], True),
        ("Attendance rose.", ["F1"], True),
        # A rounded, calculated or invented number, or one from a fact that is not named.
        ("Tier 1 reached 92%.", ["F1"], False),
        ("Attendance missed by 7.7% in Tier 1.", ["F1"], False),
        ("Person_2 was late on 4 days.", ["F2"], False),
        ("Person_2 was late on four days.", ["F2"], False),
        ("Person_2 was late on 3 days.", ["F1"], False),
        ("Person_2 was late twice.", ["F2"], False),
        # Another person, an unknown fact, and no fact at all.
        ("Person_3 arrived late on 3 days.", ["F2"], False),
        ("Attendance rose.", ["F9"], False),
        ("Attendance rose.", [], False),
    ],
)
def test_a_statement_needs_its_numbers_in_its_facts(
    text: str, cited: list[str], expected: bool
) -> None:
    assert is_supported(text, cited, FACTS, DAYS) is expected


def test_numbers_are_compared_by_value() -> None:
    assert numbers("1,250 h and 7.50 on 14.12.2026 for Person_9") == {
        Decimal(n) for n in ("1250", "7.5", "14", "12", "2026")
    }


def test_values_and_changes_agree() -> None:
    assert (shown(1, "days"), shown(7.04, "h"), shown(92.34, "%")) == ("1 day", "7 h", "92.3%")
    assert change(92.34, 88.0, "%") == "4.3 percentage points more"
    assert change(2, 3, "days") == "1 day less"
    assert change(7.01, 7.02, "h") == "no change"


def test_names_become_codes_and_come_back() -> None:
    ids = [uuid.uuid4() for _ in range(4)]
    names = Names(
        zip(ids, ["Asha Rao", "Ravi Kumar", "Ravi Shah", "May Thomas"], strict=True),
        ["Leela Nair"],
    )
    assert names.conceal("Was asha  rao late in May?") == "Was Person_1 late in May?"
    assert names.conceal("Compare Kumar's hours with May Thomas") == (
        "Compare Person_2's hours with Person_4"
    )
    # Someone whom the reader cannot see, an address, and a code that was typed by hand.
    assert names.conceal("Is Leela at leela@example.com Person_1?") == (
        "Is [another person] at [email] [code]?"
    )
    with pytest.raises(ApiError, match="More than one"):
        names.conceal("Was Ravi late?")
    assert names.reveal("Person_1 and Person_9") == "Asha Rao and Person_9"
    assert names.person("Person_2") == ids[1]
    assert names.person("Person_7") is None
