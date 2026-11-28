"""A teacher can edit a day's combined text while its source rows keep their observation metadata.

The 관찰일지 is weekly: every confirmed day is a candidate, and one or two days a week are its records. The server
picks them (the richest observation first, a second only when it adds another of the five areas) until the teacher
picks for that week.
"""
import hashlib
import json
from datetime import date, timedelta

from app.rules.loader import AREAS

READY_STATUSES = ("ready", "edited")
WEEKLY_LIMIT = 2


def week_start(observed_date: str) -> str:
    day = date.fromisoformat(observed_date)
    return (day - timedelta(days=day.weekday())).isoformat()


def week_range(first: str, last: str) -> tuple[str, str]:
    return week_start(first), (date.fromisoformat(week_start(last)) + timedelta(days=6)).isoformat()


def _own(entries: list[dict]) -> list[dict]:
    return [entry for entry in entries if entry["block_kind"] == "individual"] or entries


def _day_areas(entries: list[dict]) -> set[str]:
    return {area for entry in _own(entries) for area in entry["areas"]}


def auto_pick(days: dict[str, list[dict]]) -> list[str]:
    """One child's candidate days of one week -> the dates the journal keeps, in date order."""
    def rank(observed_date: str) -> tuple:
        entries = days[observed_date]
        own = [entry for entry in entries if entry["block_kind"] == "individual"]
        length = sum(len(entry["content"]) for entry in _own(entries) if entry["status"] in READY_STATUSES)
        return (-int(bool(own)), -len(_day_areas(entries)), -length, observed_date)

    ordered = sorted(days, key=rank)
    if not ordered:
        return []
    chosen = [ordered[0]]
    covered = _day_areas(days[ordered[0]])
    for candidate in ordered[1:]:
        if len(chosen) == WEEKLY_LIMIT:
            break
        if _day_areas(days[candidate]) - covered:
            chosen.append(candidate)
    return sorted(chosen)


def select_weeks(groups: dict[tuple[str, str], list[dict]], picks: dict[tuple[str, str], list[str]]) -> set[tuple[str, str]]:
    """(child_id, date) keys the journal keeps. `groups` must hold whole weeks; picks are the teacher's per week."""
    weeks: dict[tuple[str, str], dict[str, list[dict]]] = {}
    for (child_id, observed_date), entries in groups.items():
        weeks.setdefault((child_id, week_start(observed_date)), {})[observed_date] = entries
    selected = set()
    for (child_id, start), days in weeks.items():
        chosen = [day for day in picks.get((child_id, start), []) if day in days] or auto_pick(days)
        selected.update((child_id, day) for day in chosen)
    return selected


def group_days(entries: list[dict]) -> dict[tuple[str, str], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for entry in entries:
        if entry["included"] and entry["notice_status"] == "완료":
            groups.setdefault((entry["child_id"], entry["observed_date"]), []).append(entry)
    return groups


def day_text(entries: list[dict]) -> dict:
    first = entries[0]
    ready = [entry for entry in entries if entry["status"] in READY_STATUSES]
    edited = first["day_content"]
    sources = entries if edited is not None else ready
    areas = {area for entry in sources for area in entry["areas"]}
    return {
        "child_id": first["child_id"],
        "child_name": first["child_name"],
        "observed_date": first["observed_date"],
        "content": edited if edited is not None else "\n\n".join(entry["content"] for entry in ready if entry["content"]),
        "areas": [area for area in AREAS if area in areas],
        "places": list(dict.fromkeys(entry["place"] for entry in sources if entry["place"])),
        "times": list(dict.fromkeys(entry["time_text"] for entry in sources if entry["time_text"])),
    }


def editable_day(entries: list[dict]) -> dict:
    edit_version = entries[0]["day_version"] or 0
    source_versions = sorted((entry["entry_id"], entry["version"], entry["notice_version"]) for entry in entries)
    revision = hashlib.sha256(json.dumps([edit_version, source_versions]).encode()).hexdigest()
    return {
        **day_text(entries),
        "edit_version": edit_version,
        "revision": revision,
        "editable": all(entry["status"] != "pending" for entry in entries),
    }
