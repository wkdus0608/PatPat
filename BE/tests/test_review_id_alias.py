"""역질문에 아이 이름 대신 가명 ID(I01)가 그대로 보이던 문제의 회귀 테스트."""
from app.ai.text_privacy import TextPrivacy
from app.ai.types import AITask
from tests.flow_helpers import V2, add_children, fill, get_session, open_session, running_env

ASKED = "오전 간식으로 나온 귤을 먹지 않은 이유와 그 시간에 한 일을 알려 주세요."


def test_review_question_written_with_the_id_alias_names_the_child(tmp_path):
    seen = []

    def review(request):
        alias = request.payload["roster"][0]["child_id"]  # the model sees an alias such as I01
        seen.append(alias)
        return {"flags": [{"kind": "missing_fact", "child_ids": [alias], "question": f"{alias}이 {ASKED}",
                           "options": []}],
                "joint_events": [], "incident_child_ids": []}

    with running_env(tmp_path, ai_handlers={AITask.REVIEW: review}) as env:
        child_id, = add_children(env, ["가상하린"])
        session = open_session(env)
        fill(env, session, "가상하린", "오전 간식으로 나온 귤을 먹지 않았음.")
        result = env.client.post(f"{V2}/sessions/{session['session_id']}/generate", params={"protect_text": True},
                                 headers=env.headers)
        assert result.status_code == 202, result.text
        flag, = get_session(env, session["session_id"])["flags"]
        assert seen[0].startswith("I")
        assert flag["child_ids"] == [child_id]
        # the app shows this token as the child's name
        assert flag["question"] == f"⟦C:{child_id}⟧이 {ASKED}"


def test_id_alias_in_a_sentence_is_restored_like_the_name_alias():
    own, peer, block = ("64ee8f9a-b185-4213-a7a3-45644fbab480", "3f79d947-cad9-4b33-9421-1ff728df6d25",
                        "11111111-2222-4333-8444-555555555555")
    privacy = TextPrivacy([(own, "가상서준"), (peer, "가상지아")], "가상교사", own)
    privacy.encode(f"{own} {peer} {block}")  # I01, I02, I03 in order of appearance
    assert privacy.decode(f"I01 ({privacy.names[own]})은 웃었어요.") == f"⟦C:{own}⟧은 웃었어요."
    assert privacy.decode("I02이 울었어요.") == "또래가 울었어요."  # another child's name is never shown
    assert privacy.decode("I03 기록") == "I03 기록"  # not a child
    assert privacy.decode({"child_ids": ["I01"]}) == {"child_ids": [own]}
