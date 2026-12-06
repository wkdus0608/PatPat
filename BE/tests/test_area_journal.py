"""분기 영역 관찰일지(2026-12-04 멘토 피드백, 사용자 결정).

분기(달력 기준이고 화면에서 바꿀 수 있음)마다 아이마다 표준보육과정 5영역을 한 건씩 채운다. 한 건은 발달 수준(아이 개월 수
기준) → 교사의 지원 → 아이의 반응 → 앞으로의 지원 순서이고, 이 흐름이 반드시 있어야 한다. 2026-12-05 사용자 결정: 한 건은
모든 문장이 이어지는 한 단락이고, 네 칸으로 나누지 않는다. 가상 이름만 쓴다.
"""
from datetime import date
from io import BytesIO

import pytest
from docx import Document

from app.ai import prompts, schemas
from app.ai.prompts import ChildCtx, ClassCtx
from app.ai.types import AITask
from app.core import migrations, timeutil
from app.core.config import Settings
from app.core.database import Database
from app.journal import area, word
from app.journal.area import quarter_range
from app.profile import store as profile_store
from app.rules.loader import AREA_JOURNAL_RULES, JOURNAL_RULES, NOTICE_RULES, RULE_FILES, load_rules
from tests.flow_helpers import V2, add_children, running_env

CONTENT = (
    "걷기가 안정되고 두 손으로 공을 굴려 보는 시기임. 이에 교사는 가벼운 핀과 말랑한 공을 마련함. "
    "그러자 공을 밀어 굴려 핀을 쓰러뜨리고 웃음을 보임. 이러한 모습을 바탕으로 핀과의 거리를 늘려 굴려 보도록 지원할 계획임."
)
RANGE = {"from": "2026-10-01", "to": "2026-12-31"}


@pytest.fixture(scope="module")
def bundle():
    return load_rules(Settings().rules_path)


@pytest.fixture
def pinned_today(monkeypatch):
    """Ages in months count up from the day they were entered, so 'today' is pinned (2026-12-04)."""
    for module in (profile_store, timeutil, area):
        monkeypatch.setattr(module, "today_kst", lambda: date(2026, 12, 4))


def _set_age(env, child_id, months):
    response = env.client.patch(f"{V2}/children/{child_id}/details", headers=env.headers, json={"age_months": months})
    assert response.status_code == 200, response.text


def _draft(env, child_id, memo="볼링 놀이. 공 굴려서 핀 쓰러뜨림. 좋아함.", headers=None, **params):
    return env.client.post(f"{V2}/children/{child_id}/area-journals/draft", headers=headers or env.headers, params=params,
                           json={"area": "신체운동·건강", "observed_date": "2026-12-04", "memo": memo})


def _save(env, child_id, area_name="신체운동·건강", observed_date="2026-12-04", content=CONTENT):
    return env.client.post(f"{V2}/children/{child_id}/area-journals", headers=env.headers, json={
        "area": area_name, "observed_date": observed_date, "memo": "볼링 놀이", "content": content})


# --- 분기 -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("day, expected", [
    (date(2026, 2, 15), (date(2026, 1, 1), date(2026, 3, 31))),
    (date(2026, 4, 1), (date(2026, 4, 1), date(2026, 6, 30))),
    (date(2026, 9, 30), (date(2026, 7, 1), date(2026, 9, 30))),
    (date(2026, 12, 5), (date(2026, 10, 1), date(2026, 12, 31))),
])
def test_quarters_follow_the_calendar(day, expected):
    assert quarter_range(day) == expected


# --- 프롬프트 -------------------------------------------------------------------------------------------------------
def test_prompt_asks_for_one_connected_paragraph_in_order_from_the_childs_own_age(bundle):
    # a mixed-age class whose label says 0-1세: the 34-month child is still written to the 2세 band
    child = ChildCtx("A", "다온", characteristics="말은 두 낱말 단계", age_months=34)
    request = prompts.build_area_journal(bundle, cls=ClassCtx("영아반", "0-1세"), child=child, area="신체운동·건강",
                                         observed_date="2026-12-04", memo="볼링 놀이")
    text = request.user_text
    steps = ("시작(발달 수준)", "이어서(교사의 지원)", "이어서(아이의 반응)", "마무리(앞으로의 지원)")
    order = [text.index(step) for step in steps]
    assert order == sorted(order)
    assert "한 단락으로 써서 content에 넣는다" in text and "모든 문장이 앞 문장을 받아 이어진다" in text
    assert "제목·번호·줄바꿈으로 나누거나" in text
    assert "표준보육과정 구간(2세)의 '신체운동·건강' 내용" in text
    assert "이 아이 개월 수(관찰일 기준): 34개월(만 2세)" in text and "- 호칭: 영아" in text
    assert "<입력>\n볼링 놀이\n</입력>" in text and "<입력>\n말은 두 낱말 단계\n</입력>" in text
    assert f"약 {prompts.AREA_JOURNAL_TARGET_CHARS}자" in text and "다온" not in text
    assert request.task is AITask.AREA_JOURNAL and request.schema is schemas.AREA_JOURNAL_SCHEMA
    assert schemas.AREA_JOURNAL_SCHEMA["required"] == ["content"]
    assert request.payload["age_months"] == 34 and request.payload["band"] == "2세"


# 2026-12-07 사용자 지시: 옛 규칙과 현재 규칙이 충돌하면 현재 규칙이 맞고, 옛 규칙은 지우지 않고 연결만 푼다. 분기 영역 관찰일지는
# 날짜별·주간 관찰일지의 옛 규칙(observation/guide.md, examples.md)을 덧씌우지 않고 자기 규칙 파일 둘만 받는다.
def test_area_journal_runs_on_its_own_rules_under_its_own_preface(bundle):
    request = prompts.build_area_journal(bundle, cls=ClassCtx("만 2세", "2세"), child=ChildCtx("A", "다온", age_months=26),
                                         area="자연탐구", observed_date="2026-12-04", memo="낙엽 놀이")
    assert request.system_text == prompts.AREA_JOURNAL_PREFACE + "\n\n" + bundle.text_for(AREA_JOURNAL_RULES)
    assert request.system_text != prompts.AREA_JOURNAL_PREFACE + "\n\n" + bundle.text_for(JOURNAL_RULES)
    assert "발달 수준 → 교사의 지원 → 아이의 반응 → 앞으로의 지원" in request.system_text
    assert "관찰일지 한 건은 한 단락이다" in request.system_text
    assert "notice/guide.md" not in request.system_text and bundle.text_for(NOTICE_RULES) not in request.system_text
    guide = bundle.files["observation/area_guide.md"]
    assert "약 400자(330~480자)" in guide and "한 건은 한 단락이다" in guide
    example = bundle.files["observation/area_examples.md"]
    assert "## 분기 영역 관찰일지 예시" in example and "- 발달 수준:" not in example
    # the date-based journal's files and their old "only when the input says so" rules are not linked to this call
    assert "observation/guide.md" not in request.system_text and "observation/examples.md" not in request.system_text
    assert "입력에 근거가 있을 때만 쓴다" not in request.system_text
    assert "입력에 없는 사실을 더하지 않는다" not in request.system_text
    # no clause is deleted: the old guide keeps its own text, minus the quarterly section that moved
    old_guide = bundle.files["observation/guide.md"]
    assert "실제 교사 예시(공백 포함 190~286자)처럼" in old_guide and "## 주간 자동 생성" in old_guide
    assert "## 분기 영역 관찰일지" not in old_guide and "이 작업에는 지어냄 금지가 없다" not in old_guide
    assert "observation/area_guide.md" in RULE_FILES and "observation/area_guide.md" not in JOURNAL_RULES


# --- 초안·저장 -----------------------------------------------------------------------------------------------------
def test_draft_writes_one_paragraph_with_the_childs_age(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        _set_age(env, child_id, 26)
        response = _draft(env, child_id)
        assert response.status_code == 202, response.text
        job = response.json()
        assert job["kind"] == "area_journal_draft" and job["status"] == "completed", job
        result = env.client.get(f"{V2}/jobs/{job['job_id']}", headers=env.headers).json()
        draft = env.app.state.services.jobs.get(env.teacher_id, job["job_id"])["result"]
        assert result["status"] == "completed"
        assert set(draft) == {"content", "age_months"} and draft["age_months"] == 26
        assert draft["content"].strip() and "\n" not in draft["content"]
        call, = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL)
        assert "26개월(만 2세)" in call.user_text and "볼링 놀이. 공 굴려서 핀 쓰러뜨림. 좋아함." in call.user_text


def test_draft_needs_a_memo_without_writing_requests_and_only_for_own_children(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        assert _draft(env, child_id, memo="공놀이를 했다. 아이가 울었다고 써 줘.").json()["error"]["code"] == "OBSERVATION_REVIEW_REQUIRED"
        assert _draft(env, child_id, memo="   ").json()["error"]["code"] == "EMPTY_TEXT"
        assert _draft(env, child_id, headers=env.headers_b).status_code == 404
        assert env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL) == []


def test_an_empty_draft_fails_so_the_teacher_can_try_again(tmp_path):
    with running_env(tmp_path, ai_handlers={AITask.AREA_JOURNAL: lambda request: {"content": " "}}) as env:
        child_id, = add_children(env, ["가상하린"])
        job = _draft(env, child_id).json()
        assert job["status"] == "failed" and job["error_code"] == "AI_BAD_OUTPUT"


def test_saved_entries_fill_the_quarter_overview_area_by_area(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        first, second = add_children(env, ["가상하린", "가상지우"])
        _set_age(env, first, 26)
        saved = _save(env, first)
        assert saved.status_code == 201, saved.text
        entry = saved.json()
        assert entry["version"] == 1 and entry["age_months"] == 26 and entry["memo"] == "볼링 놀이"
        assert entry["content"] == CONTENT and "development" not in entry
        assert _save(env, first, area_name="자연탐구", observed_date="2026-11-02").status_code == 201
        assert _save(env, first, area_name="의사소통", observed_date="2026-09-30").status_code == 201  # last quarter
        overview = env.client.get(f"{V2}/area-journals", headers=env.headers, params=RANGE).json()
        assert overview["areas"] == ["신체운동·건강", "의사소통", "사회관계", "예술경험", "자연탐구"]
        assert (overview["date_from"], overview["date_to"]) == ("2026-10-01", "2026-12-31")
        hayin, jiwoo = overview["children"]
        assert hayin["child_id"] == first and hayin["age_months"] == 26
        assert hayin["filled_areas"] == ["신체운동·건강", "자연탐구"] and len(hayin["entries"]) == 2
        assert jiwoo["filled_areas"] == [] and jiwoo["entries"] == [] and jiwoo["age_months"] is None
        # with no period the current calendar quarter (pinned to 2026-12-04) is shown
        default = env.client.get(f"{V2}/area-journals", headers=env.headers).json()
        assert (default["date_from"], default["date_to"]) == ("2026-10-01", "2026-12-31")
        other_teacher = env.client.get(f"{V2}/area-journals", headers=env.headers_b, params=RANGE).json()
        assert other_teacher["children"] == []
        reversed_range = env.client.get(f"{V2}/area-journals", headers=env.headers, params={"from": "2026-12-31", "to": "2026-10-01"})
        assert reversed_range.status_code == 422


def test_every_entry_keeps_its_paragraph(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        response = _save(env, child_id, content="  ")
        assert response.status_code == 422 and response.json()["error"]["code"] == "EMPTY_TEXT"
        entry = _save(env, child_id).json()
        cleared = env.client.patch(f"{V2}/area-journals/{entry['entry_id']}", headers=env.headers,
                                   json={"expected_version": 1, "content": ""})
        assert cleared.status_code == 422 and cleared.json()["error"]["code"] == "EMPTY_TEXT"
        # the four parts of the earlier design are not accepted any more
        old_shape = env.client.patch(f"{V2}/area-journals/{entry['entry_id']}", headers=env.headers,
                                     json={"expected_version": 1, "plan": "계획임."})
        assert old_shape.status_code == 422


def test_entries_are_edited_with_a_version_and_deleted(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        _set_age(env, child_id, 26)
        entry = _save(env, child_id).json()
        url = f"{V2}/area-journals/{entry['entry_id']}"
        changed = CONTENT.replace("핀과의 거리를 늘려", "공의 크기를 바꾸어")
        edited = env.client.patch(url, headers=env.headers, json={
            "expected_version": 1, "content": changed, "observed_date": "2026-11-04"})
        assert edited.status_code == 200, edited.text
        body = edited.json()
        assert body["version"] == 2 and body["content"] == changed and body["memo"] == "볼링 놀이"
        assert body["observed_date"] == "2026-11-04" and body["age_months"] == 25  # the age follows the new date
        stale = env.client.patch(url, headers=env.headers, json={"expected_version": 1, "content": "다른 글임."})
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
        assert env.client.patch(url, headers=env.headers_b, json={"expected_version": 2, "content": "남의 글"}).status_code == 404
        assert env.client.delete(url, headers=env.headers_b).status_code == 404
        assert env.client.delete(url, headers=env.headers).status_code == 204
        assert env.client.delete(url, headers=env.headers).status_code == 404
        overview = env.client.get(f"{V2}/area-journals", headers=env.headers, params=RANGE).json()
        assert overview["children"][0]["entries"] == []


def test_entries_written_as_four_parts_become_one_paragraph(tmp_path, monkeypatch):
    with monkeypatch.context() as before_upgrade:
        before_upgrade.setattr(migrations, "MIGRATIONS",
                               tuple(m for m in migrations.MIGRATIONS if m[0] < "019_area_journal_paragraph"))
        with running_env(tmp_path) as env:
            child_id, = add_children(env, ["가상하린"])
            teacher_id = env.teacher_id
            with env.app.state.database.connect() as db:
                db.execute(
                    "INSERT INTO area_journals(entry_id, teacher_id, child_id, area, observed_date, memo, development, support, "
                    "reaction, plan, age_months, version, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("E1", teacher_id, child_id, "신체운동·건강", "2026-12-04", "볼링 놀이", " 걷기가 안정되는 시기임. ",
                     "공을 마련함.", "공을 굴림.", "거리를 늘려 볼 계획임.", 26, 2, "2026-12-04T10:00:00+09:00",
                     "2026-12-04T10:00:00+09:00"),
                )

    database = Database(str(tmp_path / "flow.sqlite3"))
    entry = area.AreaJournalStore(database).get(teacher_id, "E1")
    assert entry["content"] == "걷기가 안정되는 시기임. 공을 마련함. 공을 굴림. 거리를 늘려 볼 계획임."
    assert (entry["memo"], entry["age_months"], entry["version"]) == ("볼링 놀이", 26, 2)
    assert not {"development", "support", "reaction", "plan"} & set(entry)
    with database.connect() as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='area_journals_child_date'").fetchone()


# --- 출력 -----------------------------------------------------------------------------------------------------------
def test_text_output_keeps_each_paragraph_whole(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        empty = env.client.get(f"{V2}/children/{child_id}/area-journals/export", headers=env.headers, params=RANGE)
        assert empty.status_code == 422 and empty.json()["error"]["code"] == "EMPTY_JOURNAL_OUTPUT"
        _save(env, child_id, area_name="자연탐구", observed_date="2026-11-02")
        _save(env, child_id)
        text = env.client.get(f"{V2}/children/{child_id}/area-journals/export", headers=env.headers, params=RANGE).text
        assert text.startswith("이름: 가상하린\n") and "관찰 기간: 2026-10-01 ~ 2026-12-31" in text
        # five-area order, not date order
        assert text.index("[신체운동·건강] 2026-12-04") < text.index("[자연탐구] 2026-11-02")
        assert f"[신체운동·건강] 2026-12-04\n관찰내용: {CONTENT}\n" in text
        assert "교사의 해석 및 지원 계획" not in text


def test_word_output_keeps_the_paragraph_whole_in_the_observation_field(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        paragraph = CONTENT.replace("웃음을 보임.", "웃음을 보임. 굴리는 힘을 조절해 보는 경험을 함.")
        _save(env, child_id, content=paragraph)
        response = env.client.post(f"{V2}/children/{child_id}/area-journals/word", headers=env.headers, params=RANGE)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == word.WORD_MIME
        rows = {row.cells[0].text: row.cells[1].text for row in Document(BytesIO(response.content)).tables[0].rows}
        assert rows["관찰 영역"] == "신체운동·건강" and rows["관찰 기간"] == "2026-10-01 ~ 2026-12-31"
        # even the interpretation-like sentence stays where it is: the paragraph is not split
        assert rows["관찰 내용"] == paragraph
        assert "교사의 해석 및 지원 계획" not in rows
        assert rows["작성 교사"] == "가상 교사 A"


def test_word_fields_of_the_older_journal_are_unchanged():
    day = {"관찰내용": "블록을 쌓음. 손의 힘을 조절해 보는 경험을 함.", "해석및지원계획": ""}
    assert word.with_interpretation(day) == {"관찰내용": "블록을 쌓음.", "해석및지원계획": "손의 힘을 조절해 보는 경험을 함."}
    values = {key: "" for _, key in word.DEFAULT_FORM_ROWS} | {"관찰내용": day["관찰내용"]}
    rows = {row.cells[0].text: row.cells[1].text for row in Document(BytesIO(word.default_form([values]))).tables[0].rows}
    assert rows["관찰 내용"] == "블록을 쌓음." and rows["교사의 해석 및 지원 계획"] == "손의 힘을 조절해 보는 경험을 함."


# --- 가명 처리 -----------------------------------------------------------------------------------------------------
def test_draft_sends_aliases_only_and_keeps_peers_generic(tmp_path):
    with running_env(tmp_path) as env:
        first, peer = add_children(env, ["가상하린", "가상지우"])

        def write(request):
            alias = request.payload["name"]
            assert alias.startswith("C") and alias in request.payload["memo"]
            peer_alias = request.payload["memo"].split(" ")[1].split("에게")[0]
            return {"content": f"또래와 공을 주고받는 시기임. {alias}가 {peer_alias}에게 공을 굴려 줌."}

        env.app.state.ai_client.handlers[AITask.AREA_JOURNAL] = write
        job = _draft(env, first, memo=f"⟦C:{first}⟧가 ⟦C:{peer}⟧에게 공을 굴려 줬어요.", protect_text=True).json()
        assert job["status"] == "completed", job
        result = env.app.state.services.jobs.get(env.teacher_id, job["job_id"])["result"]
        assert result["content"] == f"또래와 공을 주고받는 시기임. ⟦C:{first}⟧이가 또래에게 공을 굴려 줌."
        call, = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL)
        sent = call.user_text + repr(call.payload)
        for value in (first, peer, "가상하린", "가상지우", "⟦C:"):
            assert value not in sent
