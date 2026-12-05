"""/api/v2 routes of the quarterly area journal (2026-12-04): five curriculum areas per child per quarter, four parts each."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.common_responses import COMMON_ERROR_RESPONSES
from app.auth.dependencies import CurrentTeacher
from app.children.router import private_response
from app.jobs.router import JobResponse, job_response
from app.journal.area import resolve_range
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


class AreaJournalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: AreaName
    observed_date: date
    memo: str = Field(default="", max_length=5000)
    development: str = Field(max_length=3000, description="발달 수준(아이 개월 수 기준)")
    support: str = Field(max_length=3000, description="교사가 해 준 지원")
    reaction: str = Field(max_length=3000, description="아이의 반응")
    plan: str = Field(max_length=3000, description="앞으로의 지원")


class AreaJournalPatch(BaseModel):
    """Only the fields that are sent change; the four parts must stay filled."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    area: AreaName | None = None
    observed_date: date | None = None
    memo: str | None = Field(default=None, max_length=5000)
    development: str | None = Field(default=None, max_length=3000)
    support: str | None = Field(default=None, max_length=3000)
    reaction: str | None = Field(default=None, max_length=3000)
    plan: str | None = Field(default=None, max_length=3000)


class AreaJournalEntry(BaseModel):
    entry_id: str
    child_id: str
    area: str
    observed_date: str
    memo: str
    development: str
    support: str
    reaction: str
    plan: str
    age_months: int | None = Field(description="관찰일 기준 개월 수(저장할 때 계산)")
    version: int
    created_at: str
    updated_at: str


class AreaJournalChild(BaseModel):
    child_id: str
    name: str
    age_months: int | None = Field(description="오늘 기준 개월 수")
    filled_areas: list[str] = Field(description="기간 안에 한 건 이상 쓴 영역(5영역 순서)")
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
    description="메모와 아이 개월 수로 발달 수준·교사의 지원·아이의 반응·앞으로의 지원 네 부분 초안을 만듭니다. 결과는 작업의 result입니다.",
)
def draft(child_id: str, body: AreaJournalDraft, teacher: CurrentTeacher, services: ServicesDependency,
          protect_text: bool = False) -> JobResponse:
    return job_response(services.area_journal.draft(
        teacher.teacher_id, child_id, area=body.area, observed_date=body.observed_date, memo=body.memo,
        protect_text=protect_text,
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
