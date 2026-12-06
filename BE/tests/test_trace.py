"""Per-request trace log (logs/trace.jsonl): one line per AI request, without names or secrets (fictional data only)."""
import json

from app.ai import prompts
from app.ai.prompts import ChildCtx, ClassCtx
from app.ai.types import AITask, AIUnavailable
from app.core.trace import pseudonym
from tests.flow_helpers import V2, block_of, fill, get_session
from tests.test_pipeline_api import class_of_five, generate, play_day
from tests.flow_helpers import running_env


def read_trace(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_one_generate_job_is_one_line_with_every_step_and_no_child_name(tmp_path):
    trace_path = tmp_path / "logs" / "trace.jsonl"
    with running_env(tmp_path, trace_path=str(trace_path), commit="abc1234") as env:
        ids, session = class_of_five(env)
        play_day(env, session)
        fill(env, session, "서윤", "서윤이는 엄마 번호 010-1234-5678을 말했어요.", ("사회관계",))
        job = generate(env, session["session_id"])
        assert job["status"] == "completed"

    lines = read_trace(trace_path)
    assert len(lines) == 1
    line = lines[0]
    assert line["request_id"] == job["job_id"] and line["kind"] == "generate" and line["ref_id"] == session["session_id"]
    assert line["user"] == pseudonym(env.teacher_id) and env.teacher_id not in json.dumps(line)
    assert line["commit"] == "abc1234" and line["model"] and line["prompt_version"].startswith("rules ")
    assert line["error"] is None and isinstance(line["latency_ms"], int)
    assert line["output"] == job["result"]
    # review, common paragraph, and the four per-child drafts that ran in worker threads
    # (2026-12-04: 지안 has no memo and is written from the activity and age, so four drafts instead of three)
    assert sorted(step["task"] for step in line["steps"]) == ["common", *["individual"] * 4, "review"]
    assert all(step["output"] is not None and step["error"] is None for step in line["steps"])
    # the teacher's input is kept, names become child ids, phone numbers are masked
    children = {item["child_id"]: item for item in line["input"]["children"]}
    assert "낙엽을 두 손 가득" in children[ids["다온"]]["text"] and children[ids["하린"]]["absent"] is True
    dumped = json.dumps(line, ensure_ascii=False)
    for name in ("다온", "이든", "서윤", "하린", "지안"):
        assert name not in dumped
    assert f"<{ids['다온']}>" in dumped
    assert "010-1234-5678" not in dumped and "<전화번호>" in dumped


def test_a_failed_job_records_the_error_code(tmp_path):
    trace_path = tmp_path / "trace.jsonl"
    with running_env(tmp_path, trace_path=str(trace_path)) as env:
        _, session = class_of_five(env)
        play_day(env, session)

        def down(_request):
            raise AIUnavailable("AI 서비스에 연결할 수 없습니다.")

        env.app.state.ai_client.handlers[AITask.REVIEW] = down
        job = generate(env, session["session_id"])
        assert job["status"] == "failed"

    (line,) = read_trace(trace_path)
    assert line["error"] == "AI_UNAVAILABLE" and line["output"] is None
    assert [step["task"] for step in line["steps"]] == ["review"] and line["steps"][0]["error"] == "AI_UNAVAILABLE"


def test_an_ai_call_outside_a_job_gets_its_own_line(tmp_path):
    trace_path = tmp_path / "trace.jsonl"
    with running_env(tmp_path, trace_path=str(trace_path)) as env:
        ids, session = class_of_five(env)
        # 2026-12-07: the area suggestion that stood here is gone; a lone call through the gateway behaves the same way
        services = env.app.state.services
        request = prompts.build_area_journal(
            services.rules, cls=ClassCtx("만 2세", "2세"), child=ChildCtx(ids["다온"], "다온", age_months=30), area="신체운동·건강",
            observed_date="2026-11-06", memo="다온이는 블록을 높이 쌓았어요.",
        )
        services.ai.call(request, teacher_id=env.teacher_id, session_id=session["session_id"])

    (line,) = read_trace(trace_path)
    assert line["kind"] == "area_journal" and [step["task"] for step in line["steps"]] == ["area_journal"]
    assert "블록을 높이 쌓았어요" in json.dumps(line["input"], ensure_ascii=False)


def test_without_a_trace_path_nothing_is_written(tmp_path):
    with running_env(tmp_path) as env:  # Settings built directly: trace_path is empty
        _, session = class_of_five(env)
        play_day(env, session)
        assert generate(env, session["session_id"])["status"] == "completed"
    assert not any(tmp_path.rglob("trace.jsonl"))
