from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

KST = timezone(timedelta(hours=9))


def now_iso() -> str:
    """UTC timestamp with an explicit offset, e.g. 2026-11-06T05:00:00+00:00."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid4())


def today_kst() -> date:
    """Today's date in Korea, where every classroom is."""
    return datetime.now(KST).date()


def months_between(start: date, end: date) -> int:
    """Whole months from start to end (negative when end is earlier)."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > 0 and end.day < start.day:
        months -= 1
    elif months < 0 and end.day > start.day:
        months += 1
    return months


def age_months_on(age_months: int | None, as_of: str | None, on: str | date | None = None) -> int | None:
    """A child's age in months on a given day, from the months the teacher entered on `as_of`."""
    if age_months is None:
        return None
    try:
        entered = date.fromisoformat(as_of) if as_of else None
        target = on if isinstance(on, date) else (date.fromisoformat(on) if on else today_kst())
    except ValueError:
        return age_months
    if entered is None:
        return age_months
    return max(0, age_months + months_between(entered, target))
