from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime

_FIRST, _LAST = datetime(1970, 1, 1, tzinfo=UTC), datetime(2200, 1, 1, tzinfo=UTC)


def _possible(value: datetime) -> datetime:
    if not _FIRST <= value < _LAST:
        raise ValueError("must be between the years 1970 and 2200")
    return value


# A time that a computer sends. Its clock can be wrong by years, which the server corrects. Outside
# these limits the correction itself would leave the range of dates.
ComputerTime = Annotated[AwareDatetime, AfterValidator(_possible)]
