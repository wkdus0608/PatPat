import pytest

from app.ai.types import AITask
from app.ai.schemas import render_journal, render_notice
from app.ai.text_privacy import TextPrivacy
from tests.flow_helpers import V2, add_children, fill, get_session, open_session, running_env


def test_text_generation_uses_aliases_across_questions_and_both_drafts(tmp_path):
    ids = []

    # 2026-12-04 '안 먹음·불참만 묻기': only a question about what the child did not do is asked, so the memo has one
    def review(request):
        first = request.payload["roster"][0]
        return {"flags": [{"kind": "missing_fact", "child_ids": [first["child_id"]],
                          "question": first["name"] + "가 간식을 안 먹은 이유와 그 시간에 한 일을 알려 주세요.", "options": []}],
                "joint_events": [], "incident_child_ids": []}

    def individual(request):
        return {"text": request.payload["name"] + "가 빨간 블록 두 개를 쌓았어요."}

    handlers = {AITask.REVIEW: review, AITask.INDIVIDUAL: individual}
    with running_env(tmp_path, ai_handlers=handlers) as env:
        ids.extend(add_children(env, ["가상하린", "가상지우"]))
        session = open_session(env)
        session_id = session["session_id"]
        token = f"⟦C:{ids[0]}⟧"
        fill(env, session, "가상하린", f"{token}가 가상지우에게 블록 두 개를 건넸어요. {token}는 간식을 안 먹었어요.")
        client, headers = env.client, env.headers
        client.put(f"{V2}/teacher/documents/writing_examples", headers=headers,
                   json={"text": "가상하린과 가상지우가 함께했어요."})
        result = client.post(f"{V2}/sessions/{session_id}/generate", params={"protect_text": True, "prepare_journals": True},
                             headers=headers)
        assert result.status_code == 202, result.text
        flag, = get_session(env, session_id)["flags"]
        assert flag["child_ids"] == [ids[0]]
        assert token in flag["question"]
        answer = client.post(f"{V2}/sessions/{session_id}/answers", headers=headers,
                             json={"answers": [{"flag_id": flag["flag_id"],
                                                "answer": "가상하린은 배부르다고 해서 그 시간에 빨간 블록을 쌓았어요."}]})
        assert answer.json()["status"] == "completed", answer.text
        notice, = get_session(env, session_id)["notices"]
        detail = client.get(f"{V2}/notices/{notice['notice_id']}", headers=headers).json()
        assert token in detail["text"]
        calls = env.app.state.ai_client.calls
        assert any(call.task == AITask.JOURNAL_INDIVIDUAL for call in calls)
        for call in calls:
            complete_input = call.user_text + repr(call.payload)
            for value in [*ids, "가상하린", "가상지우", "가상 교사 A", "⟦C:"]:
                assert value not in complete_input


def test_standalone_journal_draft_uses_alias_and_keeps_peer_generic(tmp_path):
    with running_env(tmp_path) as env:
        first, peer = add_children(env, ["가상하린", "가상지우"])

        def write(request):
            assert "가상하린" not in request.user_text and "가상지우" not in request.user_text
            alias = request.payload["name"]
            assert alias.startswith("C") and alias in request.payload["text"]
            peer_alias = request.payload["text"].split(" ")[1].split("에게")[0]
            return {"content": f"{alias}가 {peer_alias}에게 블록을 건넴.", "learning": [], "incident": ""}

        env.app.state.ai_client.handlers[AITask.JOURNAL_INDIVIDUAL] = write
        route = f"{V2}/children/{first}/journal/draft"
        response = env.client.post(route, params={"protect_text": True}, headers=env.headers,
                                   json={"content": f"⟦C:{first}⟧가 ⟦C:{peer}⟧에게 블록을 건넸어요."})
        assert response.status_code == 202, response.text
        # '가상하린' ends in a final consonant: the screen shows '가상하린이가' (R23)
        assert response.json()["result"]["content"] == f"⟦C:{first}⟧이가 또래에게 블록을 건넴."


def test_masked_peer_injury_leaves_the_teachers_action_visible():
    own = "64ee8f9a-b185-4213-a7a3-45644fbab480"
    peer = "3f79d947-cad9-4b33-9421-1ff728df6d25"
    privacy = TextPrivacy([(own, "가상아동가"), (peer, "가상아동나")], "가상교사", own)
    alias = privacy.names[peer]
    data = privacy.decode({"text": "", "missing_injury_details": [],
                           "special_notes": f"{alias}이가 뒤로 주저앉았어요. {alias}이의 오른쪽 손바닥이 살짝 쓸렸으며, 교사가 확인했어요."})
    assert render_notice(data, incident=True) == "특이사항\n또래가 뒤로 주저앉았어요. 친구가 다쳤어요. 교사가 확인했어요."


def test_journal_keeps_confirmed_utterance_used_as_learning_evidence():
    interpretation = "맞는 자리를 말로 표현해 봄."
    data = {"content": "조각을 뒤집어 다시 끼움.", "incident": "",
            "learning": [{"areas": ["의사소통"], "evidence": "여기 들어가네", "text": interpretation}]}
    source = "조각을 뒤집어 다시 끼웠다. '여기 들어가네'라고 말했다."
    assert render_journal(data, source, ("의사소통",)) == (
        "조각을 뒤집어 다시 끼움. “여기 들어가네”라는 발화가 있었음. " + interpretation
    )
    uncertain = "조각을 뒤집어 다시 끼웠다. '여기 들어가네'라고 말했다고 들었으나 확인하지 못했다."
    assert "발화가 있었음" not in render_journal(data, uncertain, ("의사소통",))


def test_particle_after_a_restored_alias_follows_the_real_names_final_consonant():
    # R23: the model sees only 'C02', so '도윤가'·'서준는' appeared; the particle is rewritten for the real name
    own, vowel, peer = ("64ee8f9a-b185-4213-a7a3-45644fbab480", "3f79d947-cad9-4b33-9421-1ff728df6d25",
                        "11111111-2222-4333-8444-555555555555")
    roster = [(own, "가상도윤"), (vowel, "가상지아"), (peer, "가상서준")]
    privacy = TextPrivacy(roster, "가상교사", None)
    # a wrong particle is fixed; a right one stays as written so quotes still match the teacher's memo
    written = {"가": "이가", "이": "이", "이가": "이가", "는": "이는", "은": "은", "이는": "이는", "를": "이를",
               "을": "을", "와": "이와", "과": "과", "랑": "이랑", "이랑": "이랑", "의": "의", "이의": "이의",
               "에게": "에게", "이에게": "이에게", "도": "도", "라고": "이라고"}
    for particle, expected in written.items():
        assert privacy.decode(f"{privacy.names[own]}{particle} 웃었어요.") == f"⟦C:{own}⟧{expected} 웃었어요."
    for particle, expected in {"이가": "가", "이": "가", "은": "는", "을": "를", "과": "와", "이랑": "랑"}.items():
        assert privacy.decode(f"{privacy.names[vowel]}{particle} 웃었어요.") == f"⟦C:{vowel}⟧{expected} 웃었어요."
    assert privacy.decode(f"{privacy.names[own]} 어머님") == f"⟦C:{own}⟧ 어머님"
    one = TextPrivacy(roster, "가상교사", own)
    assert one.decode(f"{one.names[peer]}이 울자 {one.names[own]}가 {one.names[peer]}을 안아 주었어요.") == (
        f"또래가 울자 ⟦C:{own}⟧이가 또래를 안아 주었어요."
    )


def test_review_ids_written_as_name_aliases_still_point_at_the_child():
    # R26: the review prompt shows 'I01 (C02)'; in 5 of 9 live runs the model wrote C02 where the id belongs, and every
    # question, incident and joint event of that run was dropped
    from app.ai import schemas

    bitten, biter = "64ee8f9a-b185-4213-a7a3-45644fbab480", "3f79d947-cad9-4b33-9421-1ff728df6d25"
    privacy = TextPrivacy([(bitten, "가상서준"), (biter, "가상도윤")], "가상교사", None)
    privacy.encode(f"{bitten} {biter}")
    first, second = privacy.names[bitten], privacy.names[biter]
    question = f"{first}이가 물린 뒤 어떻게 놀았는지 알려 주세요."
    output = {
        "flags": [{"kind": "missing_fact", "child_ids": [first], "question": question, "options": []}],
        "joint_events": [{"child_ids": [first, second], "facts": [
            {"child_id": first, "fact": "친구에게 팔을 물림"}, {"child_id": second, "fact": "친구의 팔을 묾"}]}],
        "incident_child_ids": [first, second],
    }
    parsed = schemas.parse_review(privacy.decode(output), {bitten, biter})
    assert [flag["child_ids"] for flag in parsed["flags"]] == [[bitten]]
    assert parsed["flags"][0]["question"] == f"⟦C:{bitten}⟧이가 물린 뒤 어떻게 놀았는지 알려 주세요."
    assert parsed["incident_child_ids"] == [bitten, biter]
    assert parsed["joint_events"][0]["facts"] == {bitten: "친구에게 팔을 물림", biter: "친구의 팔을 묾"}
    # a token for a child who is not on the roster is still dropped
    stranger = "11111111-2222-4333-8444-555555555555"
    assert schemas.parse_review({"incident_child_ids": [f"⟦C:{stranger}⟧"]}, {bitten})["incident_child_ids"] == []


# --- R29: 질문에는 그 아이의 이름이 있어야 한다 -----------------------------------------------------------------------
CHILD = "11111111-2222-3333-4444-555555555555"


@pytest.mark.parametrize("question, name, expected", [
    ("이 아이가 처음에 활동에 관심을 보이지 않은 이유를 알려 주세요.", "하준", "하준이가 처음에 활동에 관심을 보이지 않은 이유를 알려 주세요."),
    ("아이가 점심을 거의 먹지 않은 이유를 알려 주세요.", "서아", "서아가 점심을 거의 먹지 않은 이유를 알려 주세요."),
    (f"⟦C:{CHILD}⟧ 아이가 퍼즐을 맞추는 모습을 알려 주세요.", "수아", "수아가 퍼즐을 맞추는 모습을 알려 주세요."),
    ("수아 아이가 퍼즐을 어떻게 맞췄나요?", "수아", "수아가 퍼즐을 어떻게 맞췄나요?"),
    ("그 아이의 점심 모습을 알려 주세요.", "하준", "하준이의 점심 모습을 알려 주세요."),
    ("이 아이에게 어떻게 하셨나요?", "나은", "나은이에게 어떻게 하셨나요?"),
    ("해당 영아는 도움을 받았나요?", "서아", "서아는 도움을 받았나요?"),
    ("하준이가 점심을 먹지 않은 이유를 알려 주세요.", "하준", "하준이가 점심을 먹지 않은 이유를 알려 주세요."),
    ("아이스크림을 먹었나요? 아이들은 어땠나요?", "하준", "아이스크림을 먹었나요? 아이들은 어땠나요?"),
    ("다른 아이가 먼저 가져갔나요?", "하준", "다른 아이가 먼저 가져갔나요?"),
])
def test_questions_about_one_child_name_that_child(question, name, expected):
    from app.ai.text_privacy import refer_by_name
    assert refer_by_name(question, CHILD, name) == expected
