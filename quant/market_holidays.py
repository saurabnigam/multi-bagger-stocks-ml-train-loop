"""The owner's list of market holidays: weekdays on which the exchange holds no trading session.

Only the month-end routine reads it (scripts/capture_routine.sh, docs/operations/month_end.md). On a listed day
the price task downloads nothing, and the month-end evening is the last weekday of the month that is not
listed. The list is optional and empty by default: without it every weekday counts as a session, as before.

The engine's own session calendar (quant.data.calendar) does not read this list. A cohort's date still comes
from the sessions the price store has seen.

The file is the one ``[calendar] holidays_file`` names (config/holidays.json), relative to the code checkout.
The owner maintains it by hand; nothing fetches it. Format:

    {"version": 1,
     "holidays": [{"date": "2026-11-24", "name": "Guru Nanak Jayanti"}, "2026-12-25"]}

An entry is an ISO date, or an object with ``date`` and an optional ``name``. A file that cannot be understood
is not used at all (``error`` says why), so a typing mistake can never stop a download.
"""
from __future__ import annotations

import calendar
import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_NAME_MAX = 60


@dataclass(frozen=True)
class Holidays:
    days: dict[str, str]          # ISO date -> name ("" when the file gives none), sorted by date
    path: str                     # the file looked for ("" when the config names none)
    error: str = ""               # why the file was not used; ``days`` is then empty

    def name_of(self, day: datetime.date) -> str | None:
        """The holiday's name ("" when it has none), or None when ``day`` is not listed."""
        return self.days.get(day.isoformat())

    def is_session_day(self, day: datetime.date) -> bool:
        """Monday to Friday and not listed."""
        return day.isoweekday() <= 5 and day.isoformat() not in self.days

    def month_end_session(self, day: datetime.date) -> datetime.date:
        """The last session day of ``day``'s month.

        A list that leaves the month without any session day cannot be right, so it is ignored for that month
        and the answer is the last weekday.
        """
        last = datetime.date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
        weekday = None
        for offset in range(last.day):
            candidate = last - datetime.timedelta(days=offset)
            if self.is_session_day(candidate):
                return candidate
            if weekday is None and candidate.isoweekday() <= 5:
                weekday = candidate
        return weekday if weekday is not None else last

    def skipped_at_month_end(self, day: datetime.date) -> list[datetime.date]:
        """Listed weekdays after the month-end session of ``day``'s month: the holidays that moved it."""
        end = self.month_end_session(day)
        last = datetime.date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
        out = []
        for offset in range(1, (last - end).days + 1):
            candidate = end + datetime.timedelta(days=offset)
            if candidate.isoweekday() <= 5 and candidate.isoformat() in self.days:
                out.append(candidate)
        return out


def parse(text: str) -> dict[str, str]:
    """ISO date -> name from the text of a holiday file. Raises ValueError on anything it does not understand."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"not JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("holidays"), list):
        raise ValueError('expected an object with a list named "holidays"')
    days: dict[str, str] = {}
    for n, entry in enumerate(data["holidays"], start=1):
        date, name = (entry.get("date"), entry.get("name") or "") if isinstance(entry, dict) else (entry, "")
        if not isinstance(date, str) or not isinstance(name, str):
            raise ValueError(f"entry {n}: expected a date YYYY-MM-DD, or an object with date and name, got {entry!r}")
        try:
            iso = datetime.date.fromisoformat(date).isoformat()
        except ValueError:
            iso = ""
        if iso != date:                                   # YYYY-MM-DD only: no other ISO spelling, no impossible day
            raise ValueError(f"entry {n}: {date!r} is not a date YYYY-MM-DD")
        days[iso] = " ".join(name.split())[:_NAME_MAX].strip()      # one line, short: it is printed in a status line
    return dict(sorted(days.items()))


def load(cfg: Any = None) -> Holidays:
    """The holiday list the configuration names. Never raises: no file is an empty list, a bad file an ``error``."""
    path = ""
    try:
        if cfg is None:
            from quant.config import load as load_config
            cfg = load_config()
        name = getattr(getattr(cfg, "calendar", None), "holidays_file", None)
        if not name:
            return Holidays({}, "")
        file = Path(str(name))
        if not file.is_absolute():
            file = Path(cfg._root) / file                # config/ is part of the code checkout, like the contracts
        path = str(file)
        if not file.is_file():
            return Holidays({}, path)
        return Holidays(parse(file.read_text(encoding="utf-8")), path)
    except Exception as exc:                              # unreadable config or file: report it, use no list
        return Holidays({}, path, f"{type(exc).__name__}: {exc}"[:200])
