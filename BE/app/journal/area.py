"""분기 영역 관찰일지(2026-12-04 멘토 피드백).

어린이집은 분기(3개월)마다 아이마다 표준보육과정 5영역을 한 건씩 채운다(아이 6명이면 분기에 30건). 한 건은 관찰한 행동 → 교사의
지원 → 평가(아이 개월 수의 표준보육과정 구간) → 추후 계획이 문장마다 이어지는 한 단락이다(2026-12-05 사용자: 네 칸으로
나누지 않는다. 순서는 2026-12-08 멘토 피드백). 교사가 메모를 적으면 AI가 단락 초안을 쓰고, 교사가 고쳐 저장한다. 분기는 달력 기준(1~3월, 4~6월,
7~9월, 10~12월)이 기본이고 화면에서 기간을 바꿀 수 있다.

2026-12-07 사용자 지시: 교사가 영역·관찰일·메모를 고르지 않는다. '관찰일지 작성하기'를 누르면 AI가 확정한 알림장에서
아직 채우지 않은 영역을 채울 내용을 하나 골라 그 영역에 맞게 쓴다(영역을 고르면 그 영역으로). 메모로 쓰는 길은 수동 작성으로 남는다.
"""
from datetime import date, timedelta
import re

from app.ai import observations, prompts
from app.ai.anthropic_client import NotConfiguredAIClient
from app.ai.privacy import mask_names
from app.ai.prompts import ChildCtx, ClassCtx
from app.ai.schemas import NOTICE_INCIDENT_HEADING
from app.ai.types import AIBadOutput
from app.core.errors import ApiError
from app.core.timeutil import age_months_on, new_id, now_iso, today_kst
from app.journal import output, word
from app.notices.store import CONFIRMED
from app.rules.loader import AREAS, age_band_from_label

EDITABLE = ("area", "observed_date", "memo", "content")
# 2026-12-08 (user): the notice-based draft chooses from every confirmed notice of the quarter, not only the newest few.
# A quarter has at most 92 days, so this holds all of it; only a hand-widened period can pass it (then the newest are read).
# Each notice is cut at NOTICE_CHARS, and its shared paragraph is shortened to keep a whole quarter in one request.
NOTICE_CANDIDATES = 130
NOTICE_CHARS = 1800


def quarter_range(day: date) -> tuple[date, date]:
    """The calendar quarter that holds `day`: 1~3월, 4~6월, 7~9월, 10~12월."""
    first = (day.month - 1) // 3 * 3 + 1
    start = date(day.year, first, 1)
    following = date(day.year + 1, 1, 1) if first == 10 else date(day.year, first + 3, 1)
    return start, following - timedelta(days=1)


def resolve_range(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    """Missing ends fall back to the current calendar quarter (KST)."""
    start, end = quarter_range(today_kst())
    date_from, date_to = date_from or start, date_to or end
    if date_from > date_to:
        raise ApiError(status_code=422, code="VALIDATION_ERROR", message="기간의 시작일이 종료일보다 늦어요.")
    return date_from, date_to


def split_notice(text: str, common_paragraph: str) -> dict:
    """A notice is the day's shared paragraph, the child's own part and the 특이사항 section, a blank line between them.
    The draft must tell them apart: what the whole class did or said is background, not what this child did, and an
    incident belongs in the entry only when the incident is what was picked. `common_paragraph` is the one the notice's
    writing session stored (the teacher may have reworded it in the notice, so only its position is relied on)."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text.strip()) if block.strip()]
    special = ""
    for index, block in enumerate(blocks):
        if block.startswith(NOTICE_INCIDENT_HEADING):
            special, blocks = "\n".join(blocks[index:]), blocks[:index]
            break
    shared = ""
    stored = "".join((common_paragraph or "").split())
    if stored and blocks and (len(blocks) > 1 or "".join(blocks[0].split()) == stored):
        shared, blocks = blocks[0], blocks[1:]
    return {"common": shared, "own": "\n".join(blocks), "special": special}


def candidate_parts(parts: dict) -> dict:
    """What one candidate sends. The shared paragraph is only background when the child has a part of their own, so its
    first sentence (what the class did, where) is enough; without an own part the day's content is all in it."""
    if not parts["own"]:
        return parts
    first = re.split(r"(?<=[.!?])\s+", parts["common"], maxsplit=1)[0]
    return {**parts, "common": first}


_QUOTED = re.compile(r"""("[^"\n]*"|“[^”\n]*”|'[^'\n]*'|‘[^’\n]*’)""")
# what follows '선생님' and what follows '교사' in its place (the particle changes with the missing final consonant)
_TEACHER_PARTICLES = {"께서도": "도", "께서는": "는", "께서": "가", "께": "에게", "으로": "로", "이랑": "랑",
                      "은": "는", "을": "를", "이": "가", "과": "와"}
_TEACHER_WORD = re.compile("선생님(" + "|".join(_TEACHER_PARTICLES) + ")?")


def formal_teacher(text: str) -> str:
    """A journal says '교사'; notices say '선생님' and the model carries it over. A child's quoted words stay."""
    parts = _QUOTED.split(text)
    for index in range(0, len(parts), 2):
        parts[index] = _TEACHER_WORD.sub(lambda match: "교사" + _TEACHER_PARTICLES.get(match[1], ""), parts[index])
    return "".join(parts)


def _not_found() -> ApiError:
    return ApiError(status_code=404, code="NOT_FOUND", message="관찰일지를 찾을 수 없어요.")


def _check_content(values: dict) -> None:
    if not str(values.get("content") or "").strip():
        raise ApiError(status_code=422, code="EMPTY_TEXT", message="관찰일지 내용을 채워 주세요.")


class AreaJournalStore:
    def __init__(self, database):
        self.database = database

    def list(self, teacher_id: str, date_from: str, date_to: str, child_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM area_journals WHERE teacher_id=? AND observed_date BETWEEN ? AND ?"
        params: list = [teacher_id, date_from, date_to]
        if child_id is not None:
            sql += " AND child_id=?"
            params.append(child_id)
        with self.database.connect() as connection:
            rows = connection.execute(sql + " ORDER BY observed_date, created_at", params).fetchall()
        return [dict(row) for row in rows]

    def confirmed_notices(self, teacher_id: str, child_id: str, date_from: str, date_to: str, limit: int) -> list[dict]:
        """The child's confirmed notices of the period, newest first: what the notice-based draft chooses from."""
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT n.notice_id, n.target_date, n.edited_text, n.incident, s.common_paragraph FROM notices n "
                "JOIN writing_sessions s ON s.session_id = n.session_id WHERE n.teacher_id=? AND n.child_id=? AND n.status=? "
                "AND n.target_date BETWEEN ? AND ? AND TRIM(n.edited_text) <> '' ORDER BY n.target_date DESC, n.rowid DESC LIMIT ?",
                (teacher_id, child_id, CONFIRMED, date_from, date_to, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def notice_counts(self, teacher_id: str, date_from: str, date_to: str) -> dict[str, int]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT child_id, COUNT(*) AS total FROM notices WHERE teacher_id=? AND status=? AND target_date BETWEEN ? AND ? "
                "AND TRIM(edited_text) <> '' GROUP BY child_id",
                (teacher_id, CONFIRMED, date_from, date_to),
            ).fetchall()
        return {row["child_id"]: row["total"] for row in rows}

    def get(self, teacher_id: str, entry_id: str) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM area_journals WHERE teacher_id=? AND entry_id=?", (teacher_id, entry_id),
            ).fetchone()
        return dict(row) if row else None

    def create(self, teacher_id: str, child_id: str, values: dict, age_months: int | None) -> dict:
        entry_id, stamp = new_id(), now_iso()
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO area_journals(entry_id, teacher_id, child_id, area, observed_date, memo, content, age_months, "
                "version, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
                (entry_id, teacher_id, child_id, values["area"], values["observed_date"], values.get("memo") or "",
                 values["content"].strip(), age_months, stamp, stamp),
            )
        return self.get(teacher_id, entry_id)

    def update(self, teacher_id: str, entry_id: str, changes: dict, expected_version: int, age_months=None) -> dict:
        with self.database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT version FROM area_journals WHERE teacher_id=? AND entry_id=?", (teacher_id, entry_id),
            ).fetchone()
            if row is None:
                raise _not_found()
            if row["version"] != expected_version:
                raise ApiError(status_code=409, code="VERSION_CONFLICT", message="관찰일지가 먼저 바뀌었어요. 다시 열어 주세요.")
            fields = {key: value for key, value in changes.items() if key in EDITABLE}
            if "observed_date" in fields:
                fields["age_months"] = age_months
            assignments = "".join(f"{key}=?, " for key in fields)
            connection.execute(
                f"UPDATE area_journals SET {assignments}version=version+1, updated_at=? WHERE entry_id=?",
                (*fields.values(), now_iso(), entry_id),
            )
        return self.get(teacher_id, entry_id)

    def delete(self, teacher_id: str, entry_id: str) -> None:
        with self.database.connect() as connection:
            deleted = connection.execute(
                "DELETE FROM area_journals WHERE teacher_id=? AND entry_id=?", (teacher_id, entry_id),
            ).rowcount
        if not deleted:
            raise _not_found()


class AreaJournalService:
    def __init__(self, *, rules, store: AreaJournalStore, profile, jobs, ai):
        self.rules = rules
        self.store = store
        self.profile = profile
        self.jobs = jobs
        self.ai = ai

    # --- children ------------------------------------------------------------------------------------------------------
    def child(self, teacher_id: str, child_id: str, *, active: bool = True) -> dict:
        child = self.profile.get_child(teacher_id, child_id)
        if child is None or (active and not child["is_active"]):
            raise ApiError(status_code=404, code="NOT_FOUND", message="명단에서 아동을 찾을 수 없어요.")
        return child

    def _room(self, teacher_id: str, child_id: str) -> dict | None:
        details = self.profile.get_details(child_id)
        rooms = self.profile.list_classrooms(teacher_id)
        return next((room for room in rooms if room["classroom_id"] == details["classroom_id"]), rooms[0] if rooms else None)

    # --- drafting --------------------------------------------------------------------------------------------------------
    def draft(self, teacher_id: str, child_id: str, *, area: str, observed_date: date, memo: str,
              protect_text: bool = False) -> dict:
        child = self.child(teacher_id, child_id)
        source, has_request = observations.strip_writing_requests(memo)
        if has_request:
            raise ApiError(status_code=422, code="OBSERVATION_REVIEW_REQUIRED", message="작성 요청을 빼고 직접 관찰한 내용을 입력해 주세요.")
        if not source:
            raise ApiError(status_code=422, code="EMPTY_TEXT", message="관찰 메모를 입력해 주세요.")
        source, unresolved_side = observations.confirmed_observation(source, [], child_id)
        if unresolved_side:
            raise ApiError(status_code=422, code="OBSERVATION_REVIEW_REQUIRED", message="부상 부위를 확인한 뒤 메모를 고쳐 주세요.")
        if isinstance(self.ai.client, NotConfiguredAIClient):
            raise ApiError(status_code=503, code="AI_NOT_CONFIGURED", message="AI 연결을 확인하거나 관찰일지를 직접 작성해 주세요.")
        room = self._room(teacher_id, child_id)
        age_label = room["age_label"] if room else ""
        months = self.profile.age_months(child_id, observed_date.isoformat())
        traits, _ = self.profile.get_characteristics(child_id)
        other_names = self.profile.other_child_names(teacher_id, child_id)
        request = prompts.build_area_journal(
            self.rules, cls=ClassCtx(age_label=age_label, band=age_band_from_label(age_label)),
            child=ChildCtx(child_id=child_id, name=child["name"], characteristics=traits, age_months=months),
            area=area, observed_date=observed_date.isoformat(), memo=mask_names(source, other_names, replacement="또래"),
        )

        def write() -> dict:
            result = self.ai.call(request, teacher_id=teacher_id, protect_text=protect_text, visible_child=child_id)
            content = formal_teacher(mask_names(str(result.data.get("content") or "").strip(), other_names, replacement="또래"))
            if not content:
                raise AIBadOutput("관찰일지 초안이 비어 있어요. 다시 만들어 주세요.")
            return {"content": content, "age_months": months}

        return self.jobs.start(teacher_id, "area_journal_draft", child_id, write)

    def auto_draft(self, teacher_id: str, child_id: str, *, date_from: date, date_to: date, area: str | None,
                   exclude_notice_ids: list[str], force: bool = False, protect_text: bool = False) -> dict:
        """One click: the model picks a confirmed notice and an area still empty in the period and writes that entry.
        When nothing in the notices belongs to those areas the result is {"fits": False, "areas": [...]} and no text;
        `force` writes from the closest notice anyway."""
        child = self.child(teacher_id, child_id)
        entries = self.store.list(teacher_id, date_from.isoformat(), date_to.isoformat(), child_id)
        remaining = [name for name in AREAS if not any(entry["area"] == name for entry in entries)]
        if not remaining:
            raise ApiError(status_code=409, code="AREAS_ALL_FILLED", message="이 기간에는 5영역을 모두 채웠어요.")
        if area is not None and area not in remaining:
            raise ApiError(status_code=409, code="AREA_ALREADY_FILLED", message=f"'{area}' 영역은 이미 채웠어요.")
        notices = self.store.confirmed_notices(teacher_id, child_id, date_from.isoformat(), date_to.isoformat(), NOTICE_CANDIDATES)
        left = [notice for notice in notices if notice["notice_id"] not in set(exclude_notice_ids)]
        if not left:
            message = ("골라 쓸 다른 알림장이 더 없어요." if notices
                       else "이 기간에 확정한 알림장이 없어요. 알림장을 확정하면 거기서 골라 쓰고, 아니면 수동으로 작성할 수 있어요.")
            raise ApiError(status_code=422, code="NO_NOTICE_SOURCE", message=message)
        if isinstance(self.ai.client, NotConfiguredAIClient):
            raise ApiError(status_code=503, code="AI_NOT_CONFIGURED", message="AI 연결을 확인하거나 관찰일지를 직접 작성해 주세요.")
        room = self._room(teacher_id, child_id)
        age_label = room["age_label"] if room else ""
        months = self.profile.age_months(child_id, min(today_kst(), date_to).isoformat())
        traits, _ = self.profile.get_characteristics(child_id)
        other_names = self.profile.other_child_names(teacher_id, child_id)
        candidates = []
        for number, notice in enumerate(left, 1):
            parts = candidate_parts(split_notice(notice["edited_text"][:NOTICE_CHARS], notice["common_paragraph"]))
            candidates.append({
                "n": number, "date": notice["target_date"], "incident": bool(notice["incident"] or parts["special"]),
                **{key: mask_names(value, other_names, replacement="또래") for key, value in parts.items()},
            })
        latest = {}
        for entry in entries:  # the newest entry of each area, in the order of the five areas
            if entry["area"] not in latest or entry["observed_date"] >= latest[entry["area"]]:
                latest[entry["area"]] = entry["observed_date"]
        written = [{"area": name, "date": latest[name]} for name in AREAS if name in latest]
        allowed = [area] if area else remaining
        request = prompts.build_area_journal_auto(
            self.rules, cls=ClassCtx(age_label=age_label, band=age_band_from_label(age_label)),
            child=ChildCtx(child_id=child_id, name=child["name"], characteristics=traits, age_months=months),
            candidates=candidates, allowed=allowed, written=written, fixed_area=area, force=force,
        )

        def write() -> dict:
            result = self.ai.call(request, teacher_id=teacher_id, protect_text=protect_text, visible_child=child_id)
            data = result.data
            if not force and data.get("fits") is False:  # 2026-12-08 (user): say so instead of bending a scene to fit
                return {"fits": False, "areas": allowed}
            source = next((notice for number, notice in enumerate(left, 1) if number == data.get("source")), None)
            if source is None or data.get("area") not in allowed:
                raise AIBadOutput("관찰일지 초안을 만들지 못했어요. 다시 만들어 주세요.")
            content = formal_teacher(mask_names(str(data.get("content") or "").strip(), other_names, replacement="또래"))
            if not content:
                raise AIBadOutput("관찰일지 초안이 비어 있어요. 다시 만들어 주세요.")
            evidence = " ".join(mask_names(str(data.get("evidence") or ""), other_names, replacement="또래").split())
            return {"area": data["area"], "observed_date": source["target_date"], "memo": evidence, "content": content,
                    "age_months": self.profile.age_months(child_id, source["target_date"]), "source_notice_id": source["notice_id"]}

        return self.jobs.start(teacher_id, "area_journal_auto_draft", child_id, write)

    # --- saving ----------------------------------------------------------------------------------------------------------
    def create(self, teacher_id: str, child_id: str, values: dict) -> dict:
        self.child(teacher_id, child_id)
        _check_content(values)
        return self.store.create(teacher_id, child_id, values, self.profile.age_months(child_id, values["observed_date"]))

    def update(self, teacher_id: str, entry_id: str, changes: dict, expected_version: int) -> dict:
        current = self.store.get(teacher_id, entry_id)
        if current is None:
            raise _not_found()
        _check_content({**current, **changes})
        months = self.profile.age_months(current["child_id"], changes["observed_date"]) if "observed_date" in changes else None
        return self.store.update(teacher_id, entry_id, changes, expected_version, months)

    def delete(self, teacher_id: str, entry_id: str) -> None:
        self.store.delete(teacher_id, entry_id)

    # --- reading ---------------------------------------------------------------------------------------------------------
    def overview(self, teacher_id: str, date_from: date, date_to: date) -> dict:
        """Every child on the roster with the entries of the period and how many of the five areas they fill."""
        with self.store.database.connect() as connection:
            children = connection.execute(
                "SELECT c.child_id, c.name, p.age_months, p.age_months_as_of FROM children c "
                "LEFT JOIN child_profiles p ON p.child_id = c.child_id WHERE c.teacher_id=? AND c.is_active=1 ORDER BY c.rowid",
                (teacher_id,),
            ).fetchall()
        entries = self.store.list(teacher_id, date_from.isoformat(), date_to.isoformat())
        notice_counts = self.store.notice_counts(teacher_id, date_from.isoformat(), date_to.isoformat())
        result = []
        for row in children:
            own = [entry for entry in entries if entry["child_id"] == row["child_id"]]
            filled = [area for area in AREAS if any(entry["area"] == area for entry in own)]
            result.append({
                "child_id": row["child_id"], "name": row["name"],
                "age_months": age_months_on(row["age_months"], row["age_months_as_of"]),
                "filled_areas": filled, "entries": own, "notice_count": notice_counts.get(row["child_id"], 0),
            })
        return {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "areas": list(AREAS), "children": result}

    def _ordered(self, teacher_id: str, child_id: str, date_from: date, date_to: date) -> list[dict]:
        entries = self.store.list(teacher_id, date_from.isoformat(), date_to.isoformat(), child_id)
        return sorted(entries, key=lambda entry: (AREAS.index(entry["area"]), entry["observed_date"], entry["created_at"]))

    def text(self, teacher_id: str, child_id: str, date_from: date, date_to: date) -> str:
        """Paste-ready text: each entry's paragraph whole, as 관찰내용 (it is not split into parts)."""
        child = self.child(teacher_id, child_id, active=False)
        entries = self._ordered(teacher_id, child_id, date_from, date_to)
        if not entries:
            raise ApiError(status_code=422, code="EMPTY_JOURNAL_OUTPUT", message="이 기간에 출력할 관찰일지가 없어요.")
        lines = [f"이름: {child['name']}", f"성별: {child['gender'] or ''}", f"생년월일: {child['birth_date'] or ''}",
                 f"관찰 기간: {date_from.isoformat()} ~ {date_to.isoformat()}"]
        for entry in entries:
            lines.extend((
                "", f"[{entry['area']}] {entry['observed_date']}",
                "관찰내용: " + entry["content"],
            ))
        return "\n".join(lines) + "\n"

    def word_document(self, services, teacher_id: str, child_id: str, date_from: date, date_to: date) -> bytes:
        """One page an entry, on the teacher's uploaded form if there is one (else the default form)."""
        child = self.child(teacher_id, child_id, active=False)
        entries = self._ordered(teacher_id, child_id, date_from, date_to)
        if not entries:
            raise ApiError(status_code=422, code="EMPTY_JOURNAL_OUTPUT", message="이 기간에 출력할 관찰일지가 없어요.")
        room = self._room(teacher_id, child_id)
        with services.database.connect() as connection:
            teacher = connection.execute("SELECT display_name FROM teachers WHERE teacher_id=?", (teacher_id,)).fetchone()
        days = [{
            "이름": child["name"], "성별": child["gender"] or "", "생년월일": child["birth_date"] or "",
            "반": room["name"] if room else "", "관찰기간": f"{date_from.isoformat()} ~ {date_to.isoformat()}",
            "관찰일": entry["observed_date"], "관찰장소": "", "관찰시간": "", "관찰영역": entry["area"],
            "관찰내용": entry["content"], "해석및지원계획": "",
            "작성교사": teacher["display_name"] if teacher else "",
        } for entry in entries]
        form = output.template(services.database, teacher_id, include_document=True)
        if form is None:
            return word.default_form(days, whole_paragraph=True)
        rules = services.profile.get_document(teacher_id, "record_format")[0] or ""
        return word.fill_form(form["document"], days, rules, services, teacher_id, whole_paragraph=True)
