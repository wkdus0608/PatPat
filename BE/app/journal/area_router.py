"""/api/v2 routes of the quarterly area journal (2026-12-04): five curriculum areas per child per quarter, each entry one
connected paragraph (2026-12-05: development level -> support -> reaction -> support to come, not four separate parts)."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.common_responses import COMMON_ERROR_RESPONSES
from app.auth.dependencies import CurrentTeacher
from app.children.router import private_response
from app.jobs.router import JobResponse, job_response
from app.journal.area import NOTICE_CANDIDATES, resolve_range
from app.journal.router import _word_response
from app.schemas.common import ErrorResponse
from app.services import Services, get_services
from app.sessions.schemas import AreaName

area_journal_router = APIRouter(
    tags=["area-journal"],
    dependencies=[Depends(private_response)],
    responses={
        **{status: COMMON_ERROR_RESPONSES[status] for status in (401, 404, 409, 422, 500)},
        503: {"model": ErrorResponse, "description": "AI를 쓸 수 없음(키 미등록·점검·한도). code로 구분합니다."},
    },
)

ServicesDependency = Annotated[Services, Depends(get_services)]
FromQuery = Annotated[date | None, Query(alias="from", description="기간 시작일. 없으면 이번 분기(달력 기준) 첫날")]
ToQuery = Annotated[date | None, Query(alias="to", description="기간 종료일. 없으면 이번 분기 마지막 날")]


class AreaJournalDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: AreaName
    observed_date: date
    memo: str = Field(min_length=1, max_length=5000, description="교사가 적은 관찰 메모(뼈대). 활동 이름만 적어도 된다.")


class AreaJournalAutoDraft(BaseModel):
    """2026-12-07: nothing to fill in. `area` only narrows the pick to one still-empty area."""

    model_config = ConfigDict(extra="forbid")

    date_from: date | None = Field(default=None, description="기간 시작일. 없으면 이번 분기 첫날")
    date_to: date | None = Field(default=None, description="기간 종료일. 없으면 이번 분기 마지막 날")
    area: AreaName | None = Field(default=None, description="영역을 정하면 그 영역으로, 없으면 AI가 비어 있는 영역 중에서 고른다.")
    exclude_notice_ids: list[str] = Field(default_factory=list, max_length=NOTICE_CANDIDATES,
                                          description="이미 보여 준 근거 알림장(다른 내용으로 다시 만들 때)")
    force: bool = Field(default=False, description="맞는 내용이 없다는 결과 뒤에 '그래도 채워 쓰기': 가장 가까운 알림장으로 쓴다.")


class AreaJournalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: AreaName
    observed_date: date
    memo: str = Field(default="", max_length=5000)
    content: str = Field(max_length=6000, description="관찰일지 한 단락: 관찰한 행동 → 교사의 지원 → 평가(아이 개월 수의 표준보육과정 구간 기준) → 추후 계획")


class AreaJournalPatch(BaseModel):
    """Only the fields that are sent change; the paragraph must stay filled."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    area: AreaName | None = None
    observed_date: date | None = None
    memo: str | None = Field(default=None, max_length=5000)
    content: str | None = Field(default=None, max_length=6000)


class AreaJournalEntry(BaseModel):
    entry_id: str
    child_id: str
    area: str
    observed_date: str
    memo: str
    content: str = Field(description="관찰일지 한 단락")
    age_months: int | None = Field(description="관찰일 기준 개월 수(저장할 때 계산)")
    version: int
    created_at: str
    updated_at: str


class AreaJournalChild(BaseModel):
    child_id: str
    name: str
    age_months: int | None = Field(description="오늘 기준 개월 수")
    filled_areas: list[str] = Field(description="기간 안에 한 건 이상 쓴 영역(5영역 순서)")
    notice_count: int = Field(description="기간 안에 확정한 알림장 수(관찰일지 작성하기가 여기서 고른다)")
    entries: list[AreaJournalEntry]


class AreaJournalOverview(BaseModel):
    date_from: str
    date_to: str
    areas: list[str]
    children: list[AreaJournalChild]


def _entry(entry: dict) -> AreaJournalEntry:
    return AreaJournalEntry(**{key: entry[key] for key in AreaJournalEntry.model_fields})


@area_journal_router.get(
    "/area-journals", response_model=AreaJournalOverview, summary="분기 영역 관찰일지 현황",
    description="명단의 아이마다 기간 안의 영역 관찰일지와 채운 영역을 돌려줍니다. 기간을 비우면 이번 분기(1~3월, 4~6월, 7~9월, 10~12월)입니다.",
)
def overview(teacher: CurrentTeacher, services: ServicesDependency, date_from: FromQuery = None,
             date_to: ToQuery = None) -> AreaJournalOverview:
    start, end = resolve_range(date_from, date_to)
    data = services.area_journal.overview(teacher.teacher_id, start, end)
    return AreaJournalOverview(**{**data, "children": [
        AreaJournalChild(**{**child, "entries": [_entry(entry) for entry in child["entries"]]}) for child in data["children"]
    ]})


@area_journal_router.post(
    "/children/{child_id}/area-journals/draft", status_code=202, response_model=JobResponse,
    summary="영역 관찰일지 AI 초안",
    description="메모와 아이 개월 수로 관찰한 행동 → 교사의 지원 → 평가 → 추후 계획이 이어지는 한 단락 초안(content)을 만듭니다. "
                "결과는 작업의 result입니다.",
)
def draft(child_id: str, body: AreaJournalDraft, teacher: CurrentTeacher, services: ServicesDependency,
          protect_text: bool = False) -> JobResponse:
    return job_response(services.area_journal.draft(
        teacher.teacher_id, child_id, area=body.area, observed_date=body.observed_date, memo=body.memo,
        protect_text=protect_text,
    ))


@area_journal_router.post(
    "/children/{child_id}/area-journals/auto-draft", status_code=202, response_model=JobResponse,
    summary="영역 관찰일지 AI 초안(알림장에서 골라 쓰기)",
    description="기간 안에 확정한 알림장 가운데 아직 채우지 않은 영역을 채울 내용을 AI가 하나 골라 그 영역에 맞게 한 단락(content)으로 씁니다. "
                "영역·관찰일·메모를 보낼 필요가 없습니다. 결과는 작업의 result(area, observed_date, memo=근거 문장, content, age_months)입니다. "
                "저장은 하지 않으니 교사가 고친 뒤 POST /children/{child_id}/area-journals로 저장합니다. "
                "알림장에 그 영역과 이어지는 내용이 없으면 글 없이 result={fits: false, areas}이고, force=true로 다시 부르면 채워 씁니다. "
                "영역을 모두 채웠으면 AREAS_ALL_FILLED, 확정한 알림장이 없으면 NO_NOTICE_SOURCE입니다.",
)
def auto_draft(child_id: str, body: AreaJournalAutoDraft, teacher: CurrentTeacher, services: ServicesDependency,
               protect_text: bool = False) -> JobResponse:
    start, end = resolve_range(body.date_from, body.date_to)
    return job_response(services.area_journal.auto_draft(
        teacher.teacher_id, child_id, date_from=start, date_to=end, area=body.area,
        exclude_notice_ids=body.exclude_notice_ids, force=body.force, protect_text=protect_text,
    ))


@area_journal_router.post(
    "/children/{child_id}/area-journals", status_code=201, response_model=AreaJournalEntry, summary="영역 관찰일지 저장",
)
def create(child_id: str, body: AreaJournalCreate, teacher: CurrentTeacher, services: ServicesDependency) -> AreaJournalEntry:
    values = {**body.model_dump(), "observed_date": body.observed_date.isoformat()}
    return _entry(services.area_journal.create(teacher.teacher_id, child_id, values))


@area_journal_router.patch("/area-journals/{entry_id}", response_model=AreaJournalEntry, summary="영역 관찰일지 수정")
def update(entry_id: str, body: AreaJournalPatch, teacher: CurrentTeacher, services: ServicesDependency) -> AreaJournalEntry:
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    changes = {key: value for key, value in changes.items() if value is not None}
    if "observed_date" in changes:
        changes["observed_date"] = changes["observed_date"].isoformat()
    return _entry(services.area_journal.update(teacher.teacher_id, entry_id, changes, body.expected_version))


@area_journal_router.delete("/area-journals/{entry_id}", status_code=204, summary="영역 관찰일지 삭제")
def delete(entry_id: str, teacher: CurrentTeacher, services: ServicesDependency) -> Response:
    services.area_journal.delete(teacher.teacher_id, entry_id)
    return Response(status_code=204)


@area_journal_router.get(
    "/children/{child_id}/area-journals/export", response_class=PlainTextResponse,
    responses={200: {"content": {"text/plain": {}}, "description": "붙여 넣기용 글"}}, summary="영역 관찰일지 글 출력",
)
def export_text(child_id: str, teacher: CurrentTeacher, services: ServicesDependency, date_from: FromQuery = None,
                date_to: ToQuery = None) -> PlainTextResponse:
    start, end = resolve_range(date_from, date_to)
    return PlainTextResponse(services.area_journal.text(teacher.teacher_id, child_id, start, end))


@area_journal_router.post("/children/{child_id}/area-journals/word", summary="영역 관찰일지 Word 출력")
def export_word(child_id: str, teacher: CurrentTeacher, services: ServicesDependency, date_from: FromQuery = None,
                date_to: ToQuery = None) -> Response:
    start, end = resolve_range(date_from, date_to)
    child = services.area_journal.child(teacher.teacher_id, child_id, active=False)
    return _word_response(child["name"], services.area_journal.word_document(services, teacher.teacher_id, child_id, start, end))
