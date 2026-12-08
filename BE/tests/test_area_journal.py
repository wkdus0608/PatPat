"""분기 영역 관찰일지(2026-12-04 멘토 피드백, 사용자 결정).

분기(달력 기준이고 화면에서 바꿀 수 있음)마다 아이마다 표준보육과정 5영역을 한 건씩 채운다. 한 건은 관찰한 행동 → 교사의
지원 → 평가(아이 개월 수 기준) → 추후 계획 순서이고, 이 흐름이 반드시 있어야 한다(순서는 2026-12-08 사용자 지시). 2026-12-05 사용자 결정: 한 건은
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
from tests.flow_helpers import V2, add_children, fill, get_session, open_session, running_env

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
    # 2026-12-08 사용자 지시(멘토 피드백: 객관적 행동 관찰 → 교사의 지원 → 추후 계획·평가)로 순서가 바뀌었다.
    # 예전 기대값: 시작(발달 수준) → 이어서(교사의 지원) → 이어서(아이의 반응) → 마무리(앞으로의 지원).
    steps = ("시작(관찰)", "이어서(교사의 지원)", "이어서(평가)", "마무리(추후 계획)")
    order = [text.index(step) for step in steps]
    assert order == sorted(order)
    assert "한 단락으로 써서 content에 넣는다" in text and "모든 문장이 앞 문장을 받아 이어진다" in text
    assert "제목·번호·줄바꿈으로 나누거나" in text
    assert "표준보육과정 구간(2세)의 '신체운동·건강' 내용" in text
    # a memo is the teacher's own record: all of it goes in, and nothing is cut to two or three things
    assert "메모의 행동과 말은 빠짐없이 살리고" in text and "2~3가지만" not in text
    # the assessment never turns a quarrel or something not done yet into an ability shown
    assert "관찰에 없는 능력을 보였다고 쓰지 않는다" in text and "'~하는 경험이 필요함'으로 쓴다" in text
    assert "지적하지 않고, 보인 모습만 평가한다" in text
    # putting what was seen first must not move later events in front of the help that came before them
    assert "일어난 순서를 바꾸지 않는다" in text and "교사의 지원 문장 뒤에 쓴다" in text
    # after an incident only what the teacher wrote counts as what the teacher did
    assert "메모에 적힌 조치(처치·연락 등)만이다" in text and "했다고 지어 쓰지 않는다" in text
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
    assert "관찰한 행동 → 교사의 지원 → 평가 → 추후 계획" in request.system_text  # 2026-12-08 새 순서
    assert "발달 수준 → 교사의 지원" not in request.system_text  # the old order reaches the model nowhere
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


# --- 알림장에서 골라 쓰기 (2026-12-07 사용자 지시) ---------------------------------------------------------------------
# 교사는 영역·관찰일·메모를 고르지 않는다. '관찰일지 작성하기' 한 번으로 AI가 확정한 알림장에서 아직 채우지 않은 영역을 채울
# 내용을 하나 골라 그 영역에 맞게 쓴다. 영역을 고르면 그 영역으로 쓴다. 메모로 쓰는 길(draft)은 수동 작성으로 그대로 남는다.
def _confirmed_notice(env, name, day, text, common="바깥놀이터에서 낙엽을 모았어요.", confirm=True):
    session = open_session(env, day)
    fill(env, session, None, common)
    fill(env, session, name, text)
    sid = session["session_id"]
    assert env.client.post(f"{V2}/sessions/{sid}/generate", headers=env.headers).status_code == 202
    row = next(item for item in get_session(env, sid)["notices"] if item["child_name"] == name)
    notice = env.client.get(f"{V2}/notices/{row['notice_id']}", headers=env.headers).json()
    if confirm:
        response = env.client.post(f"{V2}/notices/{notice['notice_id']}/confirm", headers=env.headers,
                                   json={"expected_version": notice["version"]})
        assert response.status_code == 200, response.text
    return notice


def _auto(env, child_id, headers=None, params=None, **body):
    return env.client.post(f"{V2}/children/{child_id}/area-journals/auto-draft", headers=headers or env.headers,
                           params=params, json={**RANGE_BODY, **body})


def _result(env, response):
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["status"] == "completed", job
    return env.app.state.services.jobs.get(env.teacher_id, job["job_id"])["result"]


RANGE_BODY = {"date_from": "2026-10-01", "date_to": "2026-12-31"}


def test_auto_draft_writes_an_entry_from_a_confirmed_notice_with_nothing_filled_in(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        child_id, peer = add_children(env, ["가상하린", "가상지우"])
        _set_age(env, child_id, 26)
        older = _confirmed_notice(env, "가상하린", "2026-11-02", "노란 나뭇잎을 풀로 붙였어요.")
        newer = _confirmed_notice(env, "가상하린", "2026-11-04", "모래에 물을 부어 산을 만들었어요.")
        response = _auto(env, child_id)
        assert response.json()["kind"] == "area_journal_auto_draft"
        draft = _result(env, response)
        assert set(draft) == {"area", "observed_date", "memo", "content", "age_months", "source_notice_id"}
        # the model picked the newest notice and the first empty area; the date is the notice's own date
        assert draft["area"] == "신체운동·건강" and draft["observed_date"] == "2026-11-04"
        assert draft["source_notice_id"] == newer["notice_id"] and draft["age_months"] == 25  # 26 today, 25 on the notice date
        assert draft["memo"] and draft["content"].strip() and "\n" not in draft["content"]
        call, = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)
        assert call.system_text == prompts.system_text(env.app.state.services.area_journal.rules, AITask.AREA_JOURNAL)
        assert "[채울 영역] 신체운동·건강, 의사소통, 사회관계, 예술경험, 자연탐구" in call.user_text
        assert "[이미 쓴 영역] 없음" in call.user_text
        assert "[후보 1] 2026-11-04 알림장" in call.user_text and "[후보 2] 2026-11-02 알림장" in call.user_text
        for block in (newer["text"] + "\n\n" + older["text"]).split("\n\n"):  # both notices, in labelled parts
            assert block.strip() in call.user_text
        assert "반 공통 단락(배경):\n<입력>" in call.user_text and "이 아이 단락:\n<입력>" in call.user_text
        assert "가상지우" not in call.user_text  # a peer's name never reaches the model
        assert env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL) == []
        # the draft is not saved: the teacher reads and saves it
        overview = env.client.get(f"{V2}/area-journals", headers=env.headers, params=RANGE).json()
        assert overview["children"][0]["entries"] == [] and overview["children"][0]["notice_count"] == 2
        assert overview["children"][1]["notice_count"] == 0  # the peer's notices of those days are not confirmed


def test_auto_draft_skips_the_areas_already_written_and_can_be_narrowed_to_one(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "노란 나뭇잎을 풀로 붙였어요.")
        for filled in ("신체운동·건강", "의사소통"):
            assert _save(env, child_id, area_name=filled, observed_date="2026-11-02").status_code == 201
        assert _result(env, _auto(env, child_id))["area"] == "사회관계"  # the first area still empty
        call = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)[-1]
        assert "[채울 영역] 사회관계, 예술경험, 자연탐구" in call.user_text
        assert "[이미 쓴 영역] 신체운동·건강(2026-11-02), 의사소통(2026-11-02)" in call.user_text
        assert "채울 영역 가운데 후보로 가장 잘 채울 수 있는 한 영역을 고른다" in call.user_text
        # the teacher chose an empty area: only that one is allowed and the prompt says so
        assert _result(env, _auto(env, child_id, area="자연탐구"))["area"] == "자연탐구"
        chosen = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)[-1]
        assert "[채울 영역] 자연탐구" in chosen.user_text and "교사가 영역을 '자연탐구'로 정했다" in chosen.user_text
        filled = _auto(env, child_id, area="의사소통")
        assert filled.status_code == 409 and filled.json()["error"]["code"] == "AREA_ALREADY_FILLED"
        for rest in ("사회관계", "예술경험", "자연탐구"):
            _save(env, child_id, area_name=rest, observed_date="2026-11-02")
        full = _auto(env, child_id)
        assert full.status_code == 409 and full.json()["error"]["code"] == "AREAS_ALL_FILLED"
        assert len(env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)) == 2


def test_auto_draft_needs_a_confirmed_notice_in_the_period_and_can_avoid_one_already_shown(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        none = _auto(env, child_id)
        assert none.status_code == 422 and none.json()["error"]["code"] == "NO_NOTICE_SOURCE"
        _confirmed_notice(env, "가상하린", "2026-11-02", "나뭇잎을 붙였어요.", confirm=False)  # still being reviewed
        assert _auto(env, child_id).json()["error"]["code"] == "NO_NOTICE_SOURCE"
        first = _confirmed_notice(env, "가상하린", "2026-09-20", "지난 분기 알림장이에요.")
        assert _auto(env, child_id).json()["error"]["code"] == "NO_NOTICE_SOURCE"  # outside the period
        second = _confirmed_notice(env, "가상하린", "2026-11-04", "모래놀이를 했어요.")
        third = _confirmed_notice(env, "가상하린", "2026-11-06", "리듬악기를 흔들었어요.")
        assert _result(env, _auto(env, child_id))["source_notice_id"] == third["notice_id"]
        again = _result(env, _auto(env, child_id, exclude_notice_ids=[third["notice_id"]]))
        assert again["source_notice_id"] == second["notice_id"]
        last = _auto(env, child_id, exclude_notice_ids=[third["notice_id"], second["notice_id"]])
        assert last.status_code == 422 and last.json()["error"]["message"] == "골라 쓸 다른 알림장이 더 없어요."
        assert first["notice_id"] not in {third["notice_id"], second["notice_id"]}
        assert len(env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)) == 2


# 2026-12-08 (user): '최근 20건'이 아니라 분기 전체의 확정한 알림장에서 고른다.
def test_auto_draft_chooses_from_every_confirmed_notice_of_the_period(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        oldest = _confirmed_notice(env, "가상하린", "2026-10-01", "그림책을 보며 멍멍 소리를 냈어요.")
        for day in range(2, 27):  # 25 newer ones, more than the 20 that used to be read
            _confirmed_notice(env, "가상하린", f"2026-10-{day:02d}", f"블록을 {day}개 쌓았어요.")
        sent = []

        def pick_the_oldest(request):
            sent.append(request.payload["candidates"])
            last = request.payload["candidates"][-1]
            return {"source": last["n"], "area": "의사소통", "evidence": last["own"], "content": "소리를 내며 그림책을 봄."}

        env.app.state.ai_client.handlers[AITask.AREA_JOURNAL_AUTO] = pick_the_oldest
        draft = _result(env, _auto(env, child_id))
        assert len(sent[0]) == 26 and sent[0][-1]["date"] == "2026-10-01"
        assert draft["source_notice_id"] == oldest["notice_id"] and draft["observed_date"] == "2026-10-01"
        # '다른 내용으로 다시' can have left out more than the old limit of 50 ids
        many = [f"shown-{number}" for number in range(area.NOTICE_CANDIDATES)]
        assert _auto(env, child_id, exclude_notice_ids=many).status_code == 202


@pytest.mark.parametrize("parts, common", [
    # the child has a part of their own: the shared paragraph is background, its first sentence is enough
    (("바깥놀이터에서 낙엽을 모았어요. 다 함께 \"와!\" 하고 웃었어요.", "낙엽을 밟았어요.", ""), "바깥놀이터에서 낙엽을 모았어요."),
    (("유희실에서 공놀이를 했어요", "공을 굴렸어요.", ""), "유희실에서 공놀이를 했어요"),
    # no own part: what happened that day is all in the shared paragraph
    (("낙엽을 모았어요. 바구니에 담았어요.", "", "특이사항\n넘어졌어요."), "낙엽을 모았어요. 바구니에 담았어요."),
])
def test_a_candidate_keeps_the_shared_paragraph_short_when_the_child_has_a_part(parts, common):
    split = dict(zip(("common", "own", "special"), parts))
    assert area.candidate_parts(split) == {**split, "common": common}


# 2026-12-08 (user): 알림장에 그 영역으로 쓸 내용이 없으면 억지로 쓰지 않고 알려 주고, 교사가 원하면 채워 쓴다.
def _says_nothing_fits_unless_forced(request):
    if request.payload["force"]:
        return {"fits": True, "source": 1, "area": request.payload["allowed"][0], "evidence": "블록을 쌓았어요.",
                "content": "블록을 쌓으며 놀이함."}
    return {"fits": False, "source": 0, "area": request.payload["allowed"][0], "evidence": "", "content": ""}


def test_auto_draft_says_when_nothing_fits_and_writes_anyway_only_when_asked(tmp_path, pinned_today):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        notice = _confirmed_notice(env, "가상하린", "2026-11-02", "블록을 쌓았어요.")
        env.app.state.ai_client.handlers[AITask.AREA_JOURNAL_AUTO] = _says_nothing_fits_unless_forced
        assert _result(env, _auto(env, child_id, area="의사소통")) == {"fits": False, "areas": ["의사소통"]}
        assert _save(env, child_id, "신체운동·건강").status_code == 201
        assert _result(env, _auto(env, child_id)) == {"fits": False, "areas": ["의사소통", "사회관계", "예술경험", "자연탐구"]}
        draft = _result(env, _auto(env, child_id, area="의사소통", force=True))
        assert draft["source_notice_id"] == notice["notice_id"] and draft["area"] == "의사소통" and draft["content"]
        asked = [call.user_text for call in env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)]
        assert "억지로 잇지 말고" in asked[0] and "반드시 쓴다" not in asked[0]
        assert "반드시 쓴다" in asked[-1] and "억지로 잇지 말고" not in asked[-1]


def test_a_forced_draft_must_still_come_back_with_text(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "블록을 쌓았어요.")
        env.app.state.ai_client.handlers[AITask.AREA_JOURNAL_AUTO] = lambda request: {
            "fits": False, "source": 0, "area": "의사소통", "evidence": "", "content": ""}
        job = _auto(env, child_id, area="의사소통", force=True).json()
        assert job["status"] == "failed" and job["error_code"] == "AI_BAD_OUTPUT"


def test_auto_draft_is_only_for_the_teachers_own_children(tmp_path):
    with running_env(tmp_path) as env:
        child_id, = add_children(env, ["가상하린"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "나뭇잎을 붙였어요.")
        assert _auto(env, child_id, headers=env.headers_b).status_code == 404
        assert env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO) == []
        invalid = env.client.post(f"{V2}/children/{child_id}/area-journals/auto-draft", headers=env.headers,
                                  json={**RANGE_BODY, "area": "수학"})
        assert invalid.status_code == 422
        extra = env.client.post(f"{V2}/children/{child_id}/area-journals/auto-draft", headers=env.headers,
                                json={**RANGE_BODY, "memo": "직접 쓴 메모"})
        assert extra.status_code == 422  # nothing to fill in: no memo, no date, no free text


@pytest.mark.parametrize("pick", [
    {"source": 9, "area": "의사소통"},   # a notice that was not offered
    {"source": 1, "area": "자연탐구"},   # an area that was not allowed
])
def test_a_pick_outside_what_was_offered_fails_so_the_teacher_can_try_again(tmp_path, pick):
    def write(request):
        return {"evidence": "나뭇잎을 붙였어요.", "content": "시기임.", **pick}

    with running_env(tmp_path, ai_handlers={AITask.AREA_JOURNAL_AUTO: write}) as env:
        child_id, = add_children(env, ["가상하린"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "나뭇잎을 붙였어요.")
        job = _auto(env, child_id, area="의사소통").json()
        assert job["status"] == "failed" and job["error_code"] == "AI_BAD_OUTPUT"


def test_an_empty_auto_draft_fails_and_a_peers_name_is_masked(tmp_path):
    def empty(request):
        return {"source": 1, "area": "의사소통", "evidence": "나뭇잎을 붙였어요.", "content": " "}

    def peer(request):
        return {"source": 1, "area": "의사소통", "evidence": "가상지우와 나뭇잎을 붙였어요.",
                "content": "가상지우에게 말을 건네며 나뭇잎을 붙이는 시기임."}

    with running_env(tmp_path, ai_handlers={AITask.AREA_JOURNAL_AUTO: empty}) as env:
        child_id, _peer = add_children(env, ["가상하린", "가상지우"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "나뭇잎을 붙였어요.")
        assert _auto(env, child_id).json()["error_code"] == "AI_BAD_OUTPUT"
        env.app.state.ai_client.handlers[AITask.AREA_JOURNAL_AUTO] = peer
        draft = _result(env, _auto(env, child_id))
        assert "가상지우" not in draft["content"] + draft["memo"] and "또래" in draft["content"]


def test_auto_draft_sends_aliases_only_and_hands_back_the_name_token(tmp_path):
    def write(request):
        alias = request.payload["name"]
        assert alias.startswith("C")
        return {"source": 1, "area": "사회관계", "evidence": f"{alias}가 나뭇잎을 붙였어요.",
                "content": f"또래 곁에서 {alias}가 나뭇잎을 붙여 보는 시기임."}

    with running_env(tmp_path, ai_handlers={AITask.AREA_JOURNAL_AUTO: write}) as env:
        first, peer = add_children(env, ["가상하린", "가상지우"])
        _confirmed_notice(env, "가상하린", "2026-11-02", "가상하린이는 나뭇잎을 붙였어요. 가상지우와 함께했어요.")
        draft = _result(env, _auto(env, first, params={"protect_text": "true"}))
        assert f"⟦C:{first}⟧" in draft["content"] and f"⟦C:{first}⟧" in draft["memo"]
        call, = env.app.state.ai_client.calls_for(AITask.AREA_JOURNAL_AUTO)
        sent = call.user_text + repr(call.payload)
        for value in (first, peer, "가상하린", "가상지우", "⟦C:"):
            assert value not in sent


@pytest.mark.parametrize("text, stored, parts", [
    # the day's shared paragraph, the child's own part, the incident section
    ("다 함께 낙엽을 주웠어요.\n\n하린이는 블록을 쌓았어요.\n\n특이사항\n블록을 쌓다 다퉜어요.", "다 함께 낙엽을 주웠어요.",
     ("다 함께 낙엽을 주웠어요.", "하린이는 블록을 쌓았어요.", "특이사항\n블록을 쌓다 다퉜어요.")),
    # the teacher reworded the shared paragraph in the notice: its position still tells it apart
    ("낙엽을 모두 함께 주웠어요.\n\n하린이는 블록을 쌓았어요.", "다 함께 낙엽을 주웠어요.",
     ("낙엽을 모두 함께 주웠어요.", "하린이는 블록을 쌓았어요.", "")),
    # a session with no shared paragraph: everything is the child's own
    ("하린이는 블록을 쌓았어요.\n\n탑을 보며 웃었어요.", "", ("", "하린이는 블록을 쌓았어요.\n탑을 보며 웃었어요.", "")),
    # only the child's part is left (the teacher removed the shared paragraph), or only the shared paragraph is there
    ("하린이는 블록을 쌓았어요.", "다 함께 낙엽을 주웠어요.", ("", "하린이는 블록을 쌓았어요.", "")),
    ("다 함께 낙엽을 주웠어요.\n\n특이사항\n넘어졌어요.", "다 함께 낙엽을 주웠어요.", ("다 함께 낙엽을 주웠어요.", "", "특이사항\n넘어졌어요.")),
])
def test_a_notice_is_split_into_the_shared_paragraph_the_childs_part_and_the_incident(text, stored, parts):
    assert area.split_notice(text, stored) == dict(zip(("common", "own", "special"), parts))


def test_auto_draft_prompt_asks_for_the_pick_and_keeps_the_paragraph_rules(bundle):
    child = ChildCtx("A", "다온", characteristics="말은 두 낱말 단계", age_months=34)
    candidates = [
        {"n": 1, "date": "2026-11-06", "incident": True, "common": "다 함께 블록놀이를 했어요.", "own": "블록을 높이 쌓았어요.",
         "special": "특이사항\n블록을 쌓다 다퉜어요."},
        {"n": 2, "date": "2026-11-04", "incident": False, "common": "", "own": "모래에 물을 부어 산을 만들었어요.", "special": ""},
    ]
    request = prompts.build_area_journal_auto(
        bundle, cls=ClassCtx("영아반", "0-1세"), child=child, candidates=candidates, allowed=["의사소통", "자연탐구"],
        written=[{"area": "신체운동·건강", "date": "2026-11-04"}])
    text = request.user_text
    assert request.task is AITask.AREA_JOURNAL_AUTO and request.schema is schemas.AREA_JOURNAL_AUTO_SCHEMA
    assert request.system_text == prompts.AREA_JOURNAL_PREFACE + "\n\n" + bundle.text_for(AREA_JOURNAL_RULES)
    # 2026-12-08 (user): the model may answer that nothing fits, so "fits" joined the answer
    assert schemas.AREA_JOURNAL_AUTO_SCHEMA["required"] == ["fits", "source", "area", "evidence", "content"]
    assert "[채울 영역] 의사소통, 자연탐구" in text and "[이미 쓴 영역] 신체운동·건강(2026-11-04)" in text
    assert "[후보 1] 2026-11-06 알림장 (사건사고 있음)" in text and "[후보 2] 2026-11-04 알림장\n" in text
    assert "<입력>\n모래에 물을 부어 산을 만들었어요.\n</입력>" in text and "<입력>\n말은 두 낱말 단계\n</입력>" in text
    # what the whole class did is background only, and the incident goes in only when it is what was picked
    first = text[text.index("[후보 1]"):text.index("[후보 2]")]
    assert first.index("반 공통 단락(배경):") < first.index("이 아이 단락:") < first.index("특이사항:")
    assert "반 공통 단락(배경)" not in text[text.index("[후보 2]"):]
    assert "이 아이가 한 것으로 옮기지 않는다" in text and "다른 내용을 골랐으면 특이사항은 한 문장도 옮기지 않는다" in text
    assert "고른 내용이 사건사고일 때만 사건사고를 쓰고" in text and "알림장에 사건사고가 있으면" not in text
    assert "본문 어디에도 영역 이름과 '영역'이라는 말을 쓰지 않는다" in text  # the model opened some entries with the area name
    assert "보호자에게 하는 말(하원 시 안내" in text and "다온" not in text
    # the same paragraph rules as the memo-based draft, naming the notice (not a memo) as the source of the facts
    # from a notice only what belongs to the area is taken, except that an incident keeps every fact (2026-12-08)
    assert "행동·말 2~3가지만 쓴다" in text and "알림장 이야기를 처음부터 끝까지 옮기지 않고" in text
    assert "부위·정도·조치는 하나도 빼지 않는다" in text and "알림장의 행동과 말은 빠짐없이 살리고" not in text
    assert "시작(관찰)" in text and "한 단락으로 써서 content에 넣는다" in text and "표준보육과정 구간(2세)의 고른 영역 내용" in text
    assert "알림장에 있는 지원은 그대로 살리고" in text and "메모에 있는 지원" not in text
    assert request.payload["allowed"] == ["의사소통", "자연탐구"] and request.payload["used_dates"] == ["2026-11-04"]


@pytest.mark.parametrize("written, expected", [
    ("선생님을 올려다보며 웃음.", "교사를 올려다보며 웃음."),
    ("선생님이 말을 건네자 선생님께 감.", "교사가 말을 건네자 교사에게 감."),
    ("선생님과 선생님의 손을 봄. 선생님께서도 웃음.", "교사와 교사의 손을 봄. 교사도 웃음."),
    ("“선생님, 이거 봐요!”라고 말하며 선생님은 지켜봄.", "“선생님, 이거 봐요!”라고 말하며 교사는 지켜봄."),
    ('"선생님이 해 줘"라고 함.', '"선생님이 해 줘"라고 함.'),
])
def test_a_journal_says_teacher_the_formal_way_but_keeps_the_childs_words(written, expected):
    # 2026-12-08: the journal is a record, so the notice's '선생님' does not carry over (mentor feedback)
    assert area.formal_teacher(written) == expected
