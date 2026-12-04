"""2026-12-04 mentor feedback: after the drafts are made, a teacher goes back to the notes to fix a mistake or add more,
and makes the drafts again (fictional teachers and children only)."""
from app.ai.fake import DEFAULT_HANDLERS
from app.ai.types import AITask, AIUnavailable
from tests.flow_helpers import V2, add_children, block_of, fill, get_session, open_session, running_env

NAMES = ["다온", "이든", "서윤"]
OMITTED = "다온이는 점심을 안 먹었어요."
# no reason word the omission check knows, and a negation of its own: only the remembered questions keep it from being asked
REASON = "기분이 안 좋다고 해서 선생님과 책을 읽었어요"


def post(env, path, expect=200, **body):
    response = env.client.post(f"{V2}{path}", headers=env.headers, **({"json": body} if body else {}))
    assert response.status_code == expect, response.text
    return response.json()


def notices_by_name(env, session_id):
    state = get_session(env, session_id)
    return {notice["child_name"]: notice for notice in state["notices"]}


def drafted_with_one_answer(env):
    ids = dict(zip(NAMES, add_children(env, NAMES)))
    session = open_session(env)
    sid = session["session_id"]
    fill(env, session, "다온", OMITTED)
    fill(env, session, "이든", "이든이는 블록으로 높은 탑을 쌓았어요.")
    asked = post(env, f"/sessions/{sid}/generate", expect=202)
    assert asked["result"]["phase"] == "asking"
    flags = get_session(env, sid)["flags"]
    assert [flag["child_ids"] for flag in flags] == [[ids["다온"]]] and "점심을 안 먹었어요" in flags[0]["question"]
    post(env, f"/sessions/{sid}/answers", expect=202, answers=[{"flag_id": flags[0]["flag_id"], "answer": REASON}])
    assert get_session(env, sid)["status"] == "reviewing"
    return ids, sid


def test_going_back_from_the_drafts_keeps_the_answers_in_the_notes_and_skips_confirmed_children(tmp_path):
    with running_env(tmp_path) as env:
        ids, sid = drafted_with_one_answer(env)
        before = notices_by_name(env, sid)
        confirmed = post(env, f"/notices/{before['이든']['notice_id']}/confirm", expected_version=before["이든"]["version"])
        assert confirmed["notice"]["status"] == "완료"

        reopened = post(env, f"/sessions/{sid}/reopen")
        assert reopened["status"] == "writing" and reopened["flags"] == []
        assert block_of(reopened, "다온")["text"] == OMITTED + "\n" + REASON  # the teacher sees what they answered
        assert {notice["child_name"] for notice in reopened["notices"]} == {"다온", "이든"}  # the drafts stay

        # back to the drafts without making them again, then to the notes once more (nothing left to fold)
        assert post(env, f"/sessions/{sid}/resume")["status"] == "reviewing"
        assert block_of(post(env, f"/sessions/{sid}/reopen"), "다온")["text"] == OMITTED + "\n" + REASON

        state = get_session(env, sid)
        fill(env, state, "다온", block_of(state, "다온")["text"] + "\n오후에는 크레파스로 해님을 그렸어요.")
        again = post(env, f"/sessions/{sid}/generate", expect=202)
        assert again["result"]["phase"] == "reviewing"  # the question already answered is not asked again
        assert again["result"]["drafted"] == 1  # only the child whose notice is not confirmed

        after = notices_by_name(env, sid)
        daon = env.app.state.services.notices.get_by_session_child(sid, ids["다온"])
        assert after["다온"]["version"] == before["다온"]["version"] + 1
        assert "해님" in daon["edited_text"] and REASON in daon["edited_text"]
        assert after["이든"]["status"] == "완료" and after["이든"]["version"] == confirmed["notice"]["version"]

        post(env, f"/notices/{after['다온']['notice_id']}/confirm", expected_version=after["다온"]["version"])
        post(env, f"/sessions/{sid}/reopen")
        blocked = env.client.post(f"{V2}/sessions/{sid}/generate", headers=env.headers)
        assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ALL_CONFIRMED"
        assert get_session(env, sid)["status"] == "writing"


def test_a_changed_sentence_is_asked_about_again(tmp_path):
    with running_env(tmp_path) as env:
        ids, sid = drafted_with_one_answer(env)
        state = post(env, f"/sessions/{sid}/reopen")
        fill(env, state, "다온", "다온이는 낮잠을 자지 않았어요.")  # a new thing, so it is asked
        asked = post(env, f"/sessions/{sid}/generate", expect=202)
        assert asked["result"]["phase"] == "asking"
        flags = get_session(env, sid)["flags"]
        assert len(flags) == 1 and "낮잠" in flags[0]["question"]


def test_resume_needs_drafts_and_reopen_needs_questions_or_drafts(tmp_path):
    with running_env(tmp_path) as env:
        add_children(env, NAMES)
        session = open_session(env)
        sid = session["session_id"]
        missing = env.client.post(f"{V2}/sessions/{sid}/resume", headers=env.headers)
        assert missing.status_code == 409 and missing.json()["error"]["code"] == "NO_DRAFTS"
        assert env.client.post(f"{V2}/sessions/{sid}/reopen", headers=env.headers).status_code == 409
        other = env.client.post(f"{V2}/sessions/{sid}/reopen", headers=env.headers_b)
        assert other.status_code == 404  # another teacher's session


def test_answers_of_a_failed_round_are_kept_when_making_the_drafts_again(tmp_path):
    with running_env(tmp_path) as env:
        ids = dict(zip(NAMES, add_children(env, NAMES)))
        session = open_session(env)
        sid = session["session_id"]
        fill(env, session, "다온", OMITTED)

        def down(_request):
            raise AIUnavailable("AI 서비스에 연결할 수 없습니다.")

        env.app.state.ai_client.handlers[AITask.INDIVIDUAL] = down
        post(env, f"/sessions/{sid}/generate", expect=202)
        flag = get_session(env, sid)["flags"][0]
        failed = post(env, f"/sessions/{sid}/answers", expect=202, answers=[{"flag_id": flag["flag_id"], "answer": REASON}])
        assert failed["status"] == "failed" and get_session(env, sid)["status"] == "failed"

        env.app.state.ai_client.handlers[AITask.INDIVIDUAL] = DEFAULT_HANDLERS[AITask.INDIVIDUAL]
        retry = post(env, f"/sessions/{sid}/generate", expect=202)
        assert retry["result"]["phase"] == "reviewing"  # not asked again
        state = get_session(env, sid)
        assert block_of(state, "다온")["text"] == OMITTED + "\n" + REASON
        assert REASON in env.app.state.services.notices.get_by_session_child(sid, ids["다온"])["edited_text"]
