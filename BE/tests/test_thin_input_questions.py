"""얇은 입력의 아이에게만 질문 1~2개로 사실을 더 모은 뒤 길게 쓴다(2026-11-21 사용자 결정).

2026-12-04 사용자 결정 '안 먹음·불참만 묻기'로 알림장 생성 경로는 이 보충 질문을 하지 않고, 짧은 메모를 아이 개월 수에
맞게 채운다. 질문 상한과 얇은 입력 고르기 코드는 남아 있어 그 단위 테스트는 그대로 두고, 프롬프트와 규칙 문서를 보는
마지막 두 테스트만 새 방침으로 바꿨다(기록: FE/TEST_RESULTS.md)."""
import pytest

from app.ai import prompts, schemas
from app.ai.prompts import BlockCtx, ChildCtx, ClassCtx
from app.core.config import Settings
from app.pipeline.service import MAX_THIN_CHILDREN, THIN_INPUT_MAX_CHARS, thin_input_children
from app.rules.loader import load_rules

CLS = ClassCtx("만 2세", "2세")


@pytest.fixture(scope="module")
def bundle():
    return load_rules(Settings().rules_path)


def block(child_id, text):
    return BlockCtx(f"b-{child_id}", child_id, text, ("예술경험",))


def missing_fact(child_ids, question="어떻게 했나요?"):
    return {"kind": "missing_fact", "child_ids": child_ids, "question": question, "options": []}


# --- 질문 개수 상한(코드) ---------------------------------------------------------------------------------------------
def test_detail_questions_are_capped_at_two_per_child_and_six_per_class():
    valid = {f"C{n}" for n in range(1, 6)}
    flags = [missing_fact(["C1"], f"C1 질문 {n}") for n in range(4)]
    flags += [missing_fact([f"C{n}"], f"C{n} 질문") for n in range(2, 6)]
    kept = schemas.parse_review({"flags": flags}, valid)["flags"]
    assert [flag["question"] for flag in kept] == ["C1 질문 0", "C1 질문 1", "C2 질문", "C3 질문", "C4 질문", "C5 질문"]
    many = schemas.parse_review({"flags": [missing_fact([child]) for child in sorted(valid)] * 2}, valid)["flags"]
    assert len(many) == 6 and all(sum(flag["child_ids"] == [child] for flag in many) <= 2 for child in valid)


def test_the_detail_cap_leaves_other_question_kinds_alone():
    flags = [{"kind": "conflict", "child_ids": ["A"], "question": "같은 일인가요?", "options": ["같은 상황", "따로"]}]
    flags += [{"kind": "ambiguous", "child_ids": ["A"], "question": f"애매 {n}", "options": ["네", "아니요"]} for n in range(4)]
    flags += [missing_fact(["A"], f"사실 {n}") for n in range(3)]
    kept = schemas.parse_review({"flags": flags}, {"A"})["flags"]
    assert [flag["kind"] for flag in kept].count("conflict") == 1
    assert [flag["kind"] for flag in kept].count("ambiguous") == 4
    assert [flag["kind"] for flag in kept].count("missing_fact") == 2


# --- 대상 아이 고르기(코드) -------------------------------------------------------------------------------------------
def test_thin_children_are_the_short_inputs_shortest_first():
    names = {"A": "가", "B": "나", "C": "다"}
    blocks = {"A": block("A", "블록을 쌓았다. 무너졌다."), "B": block("B", "퍼즐을 맞췄다."), "C": block("C", "가" * (THIN_INPUT_MAX_CHARS + 1))}
    picked = thin_input_children(names, blocks, set())
    assert [item["child_id"] for item in picked] == ["B", "A"]
    assert picked[0] == {"child_id": "B", "name": "나", "chars": 8, "single": True}
    assert picked[1]["single"] is False


def test_thin_children_leave_out_empty_long_and_already_asked_inputs():
    names = {"A": "가", "B": "나", "C": "다", "D": "라"}
    blocks = {"A": block("A", ""), "B": block("B", "가" * THIN_INPUT_MAX_CHARS), "C": block("C", "가" * (THIN_INPUT_MAX_CHARS + 1)),
              "D": block("D", "짧은 입력이다.")}
    assert [item["child_id"] for item in thin_input_children(names, blocks, set())] == ["D", "B"]
    assert [item["child_id"] for item in thin_input_children(names, blocks, {"D"})] == ["B"]


def test_at_most_six_children_are_asked_and_the_shortest_come_first():
    names = {f"C{n}": f"아이{n}" for n in range(8)}
    blocks = {child_id: block(child_id, "가" * (10 + 5 * index)) for index, child_id in enumerate(names)}
    picked = thin_input_children(names, blocks, set())
    assert len(picked) == MAX_THIN_CHILDREN == 6
    assert [item["child_id"] for item in picked] == [f"C{n}" for n in range(6)]


# --- 프롬프트와 규칙 ---------------------------------------------------------------------------------------------------
def test_review_prompt_lists_the_thin_children_only_when_asked(bundle):
    roster = [ChildCtx("A", "다온"), ChildCtx("B", "서윤")]
    blocks = [block("A", "퍼즐을 맞췄다."), block("B", "블록을 쌓았다. 무너졌다.")]
    plain = prompts.build_review(bundle, cls=CLS, roster=roster, common=None, blocks=blocks)
    assert "[얇은 입력 보충 질문]" not in plain.user_text and "thin_children" not in plain.payload
    thin = [{"child_id": "A", "name": "다온", "chars": 8, "single": True}, {"child_id": "B", "name": "서윤", "chars": 13, "single": False}]
    asked = prompts.build_review(bundle, cls=CLS, roster=roster, common=None, blocks=blocks, thin_children=thin)
    assert "[얇은 입력 보충 질문]" in asked.user_text
    assert "- A (다온): 8자\n" in asked.user_text and "질문 2개까지" not in asked.user_text
    assert "- B (서윤): 13자" in asked.user_text and "짧다는 것만으로 묻지 않는다" in asked.user_text
    assert asked.payload["thin_children"] == thin
    assert asked.system_text == plain.system_text  # 규칙 묶음은 그대로라 캐시가 유지된다


def test_individual_prompt_preserves_every_fact_and_fills_short_notes_to_the_childs_age(bundle):
    # 예전 기대값: '사실이 한두 개면 관찰 문장과 안내로 마친다'(짧은 메모는 짧게). 2026-12-04부터 짧은 메모도 줄이지 않고
    # 아이 개월 수에 맞는 장면으로 약 600자(공통 단락이 없으면 개별 단락만으로)를 채운다.
    child = ChildCtx("A", "다온", age_months=30)
    request = prompts.build_individual(
        bundle, cls=CLS, child=child, block=block("A", "퍼즐을 맞췄다."), common=None, common_paragraph="", other_names=[],
        mode="normal", answers=[{"question": "어떻게 했나요?", "answer": "조각을 돌려 가며 끼웠다."}], joint_facts=[],
        recent_notices=[], writing_examples=None,
    )
    text = request.user_text
    assert "빠진 사실이 없는지 대조한다" in text and "사실이 한두 개면" not in text
    assert "사실을 하나씩 떼어 나열하지 않는다" in text and "문장마다 이름으로 시작하지 않는다" in text
    assert "[개월 수] 30개월(만 2세)" in text and "메모가 한 줄이어도 줄이지 않는다" in text
    assert request.payload["age_months"] == 30 and request.payload["target_chars"] == prompts.NOTICE_TOTAL_CHARS
    assert "- 어떻게 했나요? → 조각을 돌려 가며 끼웠다." in text


def test_the_rules_state_the_same_limits_the_code_enforces(bundle):
    # 예전 기대값: 보충 질문의 150자·6개와 가이드의 '한두 개면 관찰과 안내로 마친다'. 2026-12-04부터 보충 질문은 하지 않고
    # (그 사실이 문서에 남아 있어야 한다), 가이드는 프롬프트의 분량(공통 약 200자, 합쳐 약 600자)과 같은 수를 적는다.
    questioning = bundle.files["common/questioning.md"]
    assert f"학급 전체 {schemas.MAX_DETAIL_QUESTIONS}개" in questioning and "아이마다 1개" in questioning
    assert "## 얇은 입력 보충 질문 (2026-12-04부터 하지 않음)" in questioning
    assert f"({THIN_INPUT_MAX_CHARS}자 이하)" in questioning and MAX_THIN_CHILDREN == schemas.MAX_DETAIL_QUESTIONS
    guide = bundle.files["notice/guide.md"]
    assert "## 개월 수에 맞게 채우기" in guide and "긴 예시" in guide
    assert f"약 {prompts.COMMON_TARGET_CHARS}자" in guide and "약 600자" in guide and 550 <= prompts.NOTICE_TOTAL_CHARS <= 650
    assert "한두 개면 관찰과 안내로 마친다" not in guide and "개별 내용을 지어내지 않는다" not in guide
    assert "긴 예시" in bundle.files["notice/incident.md"]
