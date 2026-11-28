from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.sessions.schemas import AreaName


class JournalEntryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_id: str
    child_id: str
    session_id: str
    notice_id: str
    block_kind: Literal["common", "individual"] = Field(description="common은 반 전체에 같은 행, individual은 그 아이만의 행")
    observed_date: str = Field(description="관찰일")
    place: str | None = Field(description="관찰장소")
    time_text: str | None = Field(description="관찰시간(교사가 적은 그대로)")
    areas: list[str] = Field(description="관찰영역")
    content: str = Field(description="관찰내용")
    status: Literal["pending", "ready", "edited", "failed"]
    error_code: str | None
    included: bool = Field(description="false이면 내보내기에서 뺍니다.")
    is_draft: bool = Field(description="알림장 확정을 기다리는 관찰일지 초안")
    version: int = Field(description="수정 요청에 expected_version으로 그대로 보냅니다.")
    source_notice_version: int
    outdated: bool = Field(description="알림장이 이 행을 만든 뒤에 바뀌었으면 true. 다시 확정하거나 행을 다시 만들면 풀립니다.")
    updated_at: str


class JournalChild(BaseModel):
    model_config = ConfigDict(extra="forbid")

    child_id: str
    name: str
    gender: str | None
    birth_date: str | None


class JournalDayText(BaseModel):
    observed_date: str
    content: str
    areas: list[AreaName]
    places: list[str]
    times: list[str]


class JournalDayResponse(JournalDayText):
    edit_version: int
    revision: str
    editable: bool
    week_start: str = Field(description="그 주의 월요일")
    selected: bool = Field(description="true이면 그 주의 관찰일지 기록(주 1~2개). 출력·보관함·Word에는 이 날만 들어갑니다.")
    picked_by_teacher: bool = Field(description="교사가 그 주의 기록을 직접 골랐으면 true, 서버가 고른 것이면 false")


class WeekPick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dates: list[date] = Field(min_length=1, max_length=2, description="그 주에 관찰일지로 남길 날짜 1~2개")


class JournalArchiveEntry(JournalDayText):
    child_id: str
    child_name: str


class JournalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    child: JournalChild = Field(description="관찰일지 문서 머리(이름, 성별, 생년월일)")
    items: list[JournalEntryResponse]
    days: list[JournalDayResponse] = Field(description="확정된 관찰을 날짜별로 모은 본문. selected인 날이 그 주의 관찰일지다.")
    output_revision: str | None = None
    output_stale: bool = False


class JournalOutput(BaseModel):
    text: str
    revision: str
    has_word: bool
    can_export_word: bool


class JournalTemplate(BaseModel):
    filename: str | None


class DayEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observed_date: date
    expected_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    content: str


class DaysPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: list[DayEdit] = Field(min_length=1)


class EntryPatch(BaseModel):
    """Only the fields that are sent change. Editing content, place, time or areas keeps the row from being overwritten later."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    content: str | None = Field(default=None, max_length=3000)
    place: str | None = Field(default=None, max_length=100)
    time_text: str | None = Field(default=None, max_length=100)
    areas: list[AreaName] | None = None
    included: bool | None = None
