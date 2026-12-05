"""분기 영역 관찰일지(2026-12-04 멘토 피드백).

어린이집은 분기(3개월)마다 아이마다 표준보육과정 5영역을 한 건씩 채운다(아이 6명이면 분기에 30건). 한 건은 발달 수준
(아이 개월 수로 추정) → 교사의 지원 → 아이의 반응 → 앞으로의 지원 순서다. 교사가 메모를 적으면 AI가 네 부분 초안을 쓰고,
교사가 고쳐 저장한다. 분기는 달력 기준(1~3월, 4~6월, 7~9월, 10~12월)이 기본이고 화면에서 기간을 바꿀 수 있다.
"""
from datetime import date, timedelta

from app.ai import observations, prompts, schemas
from app.ai.anthropic_client import NotConfiguredAIClient
from app.ai.privacy import mask_names
from app.ai.prompts import ChildCtx, ClassCtx
from app.ai.types import AIBadOutput
from app.core.errors import ApiError
from app.core.timeutil import age_months_on, new_id, now_iso, today_kst
from app.journal import output, word
from app.rules.loader import AREAS, age_band_from_label

PARTS: tuple[str, ...] = schemas.AREA_JOURNAL_PARTS
PART_LABELS = {"development": "발달 수준", "support": "교사의 지원", "reaction": "아이의 반응", "plan": "앞으로의 지원"}
EDITABLE = ("area", "observed_date", "memo", *PARTS)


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


def _not_found() -> ApiError:
    return ApiError(status_code=404, code="NOT_FOUND", message="관찰일지를 찾을 수 없어요.")


def _check_parts(values: dict) -> None:
    if any(not str(values.get(part) or "").strip() for part in PARTS):
        raise ApiError(status_code=422, code="EMPTY_TEXT",
                       message="발달 수준, 교사의 지원, 아이의 반응, 앞으로의 지원을 모두 채워 주세요.")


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
                "INSERT INTO area_journals(entry_id, teacher_id, child_id, area, observed_date, memo, development, support, "
                "reaction, plan, age_months, version, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?,?)",
                (entry_id, teacher_id, child_id, values["area"], values["observed_date"], values.get("memo") or "",
                 *(values[part].strip() for part in PARTS), age_months, stamp, stamp),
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
            parts = {part: mask_names(str(result.data.get(part) or "").strip(), other_names, replacement="또래") for part in PARTS}
            if not all(parts.values()):
                raise AIBadOutput("관찰일지 네 부분 가운데 비어 있는 부분이 있어요. 다시 만들어 주세요.")
            return {**parts, "age_months": months}

        return self.jobs.start(teacher_id, "area_journal_draft", child_id, write)

    # --- saving ----------------------------------------------------------------------------------------------------------
    def create(self, teacher_id: str, child_id: str, values: dict) -> dict:
        self.child(teacher_id, child_id)
        _check_parts(values)
        return self.store.create(teacher_id, child_id, values, self.profile.age_months(child_id, values["observed_date"]))

    def update(self, teacher_id: str, entry_id: str, changes: dict, expected_version: int) -> dict:
        current = self.store.get(teacher_id, entry_id)
        if current is None:
            raise _not_found()
        _check_parts({**current, **changes})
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
        result = []
        for row in children:
            own = [entry for entry in entries if entry["child_id"] == row["child_id"]]
            filled = [area for area in AREAS if any(entry["area"] == area for entry in own)]
            result.append({
                "child_id": row["child_id"], "name": row["name"],
                "age_months": age_months_on(row["age_months"], row["age_months_as_of"]),
                "filled_areas": filled, "entries": own,
            })
        return {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "areas": list(AREAS), "children": result}

    def _ordered(self, teacher_id: str, child_id: str, date_from: date, date_to: date) -> list[dict]:
        entries = self.store.list(teacher_id, date_from.isoformat(), date_to.isoformat(), child_id)
        return sorted(entries, key=lambda entry: (AREAS.index(entry["area"]), entry["observed_date"], entry["created_at"]))

    def text(self, teacher_id: str, child_id: str, date_from: date, date_to: date) -> str:
        """Paste-ready text in the daycare form's order: 관찰내용 (development, support, reaction), then the plan."""
        child = self.child(teacher_id, child_id, active=False)
        entries = self._ordered(teacher_id, child_id, date_from, date_to)
        if not entries:
            raise ApiError(status_code=422, code="EMPTY_JOURNAL_OUTPUT", message="이 기간에 출력할 관찰일지가 없어요.")
        lines = [f"이름: {child['name']}", f"성별: {child['gender'] or ''}", f"생년월일: {child['birth_date'] or ''}",
                 f"관찰 기간: {date_from.isoformat()} ~ {date_to.isoformat()}"]
        for entry in entries:
            lines.extend((
                "", f"[{entry['area']}] {entry['observed_date']}",
                "관찰내용: " + observed_text(entry),
                "교사의 해석 및 지원 계획: " + entry["plan"],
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
            "관찰내용": observed_text(entry), "해석및지원계획": entry["plan"],
            "작성교사": teacher["display_name"] if teacher else "",
        } for entry in entries]
        form = output.template(services.database, teacher_id, include_document=True)
        if form is None:
            return word.default_form(days)
        rules = services.profile.get_document(teacher_id, "record_format")[0] or ""
        return word.fill_form(form["document"], days, rules, services, teacher_id)


def observed_text(entry: dict) -> str:
    """관찰내용 in the order the mentor asked for: development level, the teacher's support, the child's reaction."""
    return " ".join(entry[part].strip() for part in ("development", "support", "reaction") if entry[part].strip())
