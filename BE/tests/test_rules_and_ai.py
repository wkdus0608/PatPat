"""B2: rule loader, privacy masking, lint, prompts, fake and Claude clients, usage gateway."""
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai import observations, prompts, schemas
from app.ai.anthropic_client import AnthropicClient, NotConfiguredAIClient
from app.ai.factory import create_ai_client
from app.ai.fake import FakeAIClient, default_areas
from app.ai.gateway import AIGateway
from app.ai.lint import keep_example_emoticons, lint_notice
from app.ai.privacy import find_names, friend_labels, mask_names, output_names
from app.ai.prompts import BlockCtx, ChildCtx, ClassCtx
from app.ai.types import (
    AIBadOutput, AINotConfigured, AIRateLimited, AIRefusal, AIRequest, AITask, AITruncated, AIUnavailable,
)
from app.core.config import Settings
from app.core.database import Database
from app.rules.loader import (
    AREA_JOURNAL_RULES, NOTICE_RULES, RULE_FILES, RulesError, age_band_from_label, child_term, load_rules,
)

RULES_PATH = Settings().rules_path


@pytest.fixture(scope="module")
def bundle():
    return load_rules(RULES_PATH)


# --- rule loader ---------------------------------------------------------------------------------------
def test_real_rules_load_and_are_deterministic(bundle):
    again = load_rules(RULES_PATH)
    assert again.text == bundle.text and again.rules_hash == bundle.rules_hash
    assert len(bundle.rules_hash) == 16
    for name in RULE_FILES:
        assert f"=== 규칙 파일: {name} ===" in bundle.text
    assert bundle.text.index("common/trend.md") < bundle.text.index("observation/examples.md")


def test_loader_rejects_missing_empty_and_headingless_files(tmp_path):
    copy = tmp_path / "rules"
    shutil.copytree(RULES_PATH, copy)
    (copy / "common/sensitive.md").write_text("   \n", encoding="utf-8")
    (copy / "notice/incident.md").unlink()
    (copy / "observation/guide.md").write_text("제목 없는 본문\n", encoding="utf-8")
    with pytest.raises(RulesError) as caught:
        load_rules(copy)
    message = str(caught.value)
    assert "common/sensitive.md: 비어 있습니다" in message
    assert "notice/incident.md: 파일이 없습니다" in message
    assert "observation/guide.md: 첫 줄이" in message


@pytest.mark.parametrize("label,band", [
    ("만 0세", "0-1세"), ("1세반", "0-1세"), ("0~1세", "0-1세"), ("만 2세", "2세"), ("2세", "2세"),
    ("만 3세", "3-5세"), ("4세반", "3-5세"), ("5", "3-5세"), ("", None), (None, None), ("햇살반", None), ("만 7세", None),
])
def test_age_band_from_teacher_label(label, band):
    assert age_band_from_label(label) == band


def test_child_term_follows_the_band():
    assert [child_term(band) for band in ("0-1세", "2세", "3-5세", None)] == ["영아", "영아", "유아", "영유아"]


# --- privacy -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,names,expected", [
    ("서윤이를 밀침", ["서윤"], "친구를 밀침"),
    ("서윤이가 울음", ["서윤"], "친구가 울음"),
    ("서윤이 넘어짐", ["서윤"], "친구 넘어짐"),
    ("서윤을 쓰다듬음", ["서윤"], "친구를 쓰다듬음"),
    ("서윤은 웃음", ["서윤"], "친구는 웃음"),
    ("서아는 웃음", ["서아"], "친구는 웃음"),
    ("서윤이랑 이든이가 놀이", ["서윤", "이든"], "친구랑 친구가 놀이"),
    ("서윤이와 함께", ["서윤"], "친구와 함께"),
    ("민들레를 봄", ["민"], "민들레를 봄"),
    ("이름 없음", ["서윤"], "이름 없음"),
    # R14 (EV-80): a name inside a word is a word, and the 이-suffix forms of a name ending in a consonant
    ("목소리가 크다", ["소리"], "목소리가 크다"),
    ("종소리를 들음", ["소리"], "종소리를 들음"),
    ("보라색 바구니", ["보라"], "보라색 바구니"),
    ("소리치고 뛰었다", ["소리"], "소리치고 뛰었다"),
    ("큰 소리로 노래", ["소리"], "큰 소리로 노래"),
    ("소리가 웃음", ["소리"], "친구가 웃음"),
    ("소리 탐색", ["소리"], "친구 탐색"),  # a bare name at the start of a sentence is a name
    # R18 (EV-80): a bare name after a word that modifies it is the ordinary word; after a particle it is a name
    ("음악 영역에서 악기 소리 탐색을 했다.", ["소리"], "음악 영역에서 악기 소리 탐색을 했다."),
    ("큰 소리, 작은 북", ["소리"], "큰 소리, 작은 북"),
    ("유준이는 소리 옆에서 북을 쳤다.", ["소리"], "유준이는 친구 옆에서 북을 쳤다."),
    ("북을 쳤다. 소리 옆에서 웃었다.", ["소리"], "북을 쳤다. 친구 옆에서 웃었다."),
    ("블록을 쌓았다.\n소리 따라 쌓음", ["소리"], "블록을 쌓았다.\n친구 따라 쌓음"),
    ("'소리 차례야'", ["소리"], "'친구 차례야'"),
    ("놀이터에서 소리 옆에 섰다", ["소리"], "놀이터에서 친구 옆에 섰다"),
    ("'내 다음은 유준이야'", ["유준"], "'내 다음은 친구야'"),
    ("유준이하고 놀았다", ["유준"], "친구하고 놀았다"),
    ("유준이한테 줬다", ["유준"], "친구한테 줬다"),
    ("다온, 이든과 함께", ["다온", "이든"], "친구, 친구와 함께"),
    ("이든·서윤 이야기", ["이든", "서윤"], "친구·친구 이야기"),
])
def test_mask_names_handles_korean_particles(text, names, expected):
    assert mask_names(text, names) == expected


def test_output_keeps_a_name_the_model_was_sent_only_as_a_word():
    # R18 (EV-80): "소리" reached the model only as an ordinary word, so its answer "악기 소리를" is that word
    sent = mask_names("음악 영역에서 악기 소리 탐색을 했다. 큰 소리로 노래를 불렀다.", ["소리", "유준"])
    assert output_names(["소리", "유준"], sent) == ["유준"]
    assert mask_names("악기 소리를 탐색했어요.", output_names(["소리"], sent)) == "악기 소리를 탐색했어요."
    # a name sent where a name stands, or never sent, is still masked in the answer
    assert output_names(["소리"], "소리가 웃었다.") == ["소리"]
    assert output_names(["소리"], "악기 소리 탐색. 소리가 웃었다.") == ["소리"]
    assert output_names(["서윤"], "블록을 쌓았다.") == ["서윤"]


def test_friend_labels_tell_two_or_more_other_children_apart_in_order():
    # R19 (EV-51)
    text = "다온이가 발로 찼다. 이든은 웃었다. 다온이가 울자 서윤이가 도와주었다."
    labels = friend_labels(text, ["서윤", "이든", "다온"])
    assert labels == {"다온": "친구", "이든": "다른 친구", "서윤": "또 다른 친구"}
    assert mask_names(text, ["서윤", "이든", "다온"], labels=labels) == (
        "친구가 발로 찼다. 다른 친구는 웃었다. 친구가 울자 또 다른 친구가 도와주었다.")
    assert mask_names("이든을 불렀다", ["이든"], labels={"이든": "다른 친구"}) == "다른 친구를 불렀다"
    assert friend_labels("다온이와 블록을 쌓았다. 악기 소리 탐색.", ["다온", "소리"]) is None  # one name, one word


def test_labels_follow_the_teachers_choice():
    text = "다온이가 찼다. 이든이가 도와주었다."
    flag = {"kind": observations.FRIEND_LABELS, "child_ids": ["c1"], "status": "answered", "answer": observations.FRIEND_SAME}
    assert observations.labels_for(text, ["다온", "이든"], [flag], "c1") is None
    skipped = {**flag, "status": "skipped", "answer": None}
    assert observations.labels_for(text, ["다온", "이든"], [skipped], "c1") == {"다온": "친구", "이든": "다른 친구"}


def test_find_names_ignores_one_letter_names():
    assert find_names("서윤이가 민들레를 봄", ["서윤", "민"]) == ["서윤"]


# --- lint / schemas ---------------------------------------------------------------------------------------
def test_lint_flags_teacher_led_words_but_not_filled_in_feelings():
    # 2026-12-05 user decision: feelings the memo lacks ('신나게') may be filled in, so only teacher-led wording is flagged
    warnings = lint_notice("선생님이 낙엽 줍기를 유도했어요. 아이들은 신나게 놀았어요.")
    assert [(item["code"], item["word"]) for item in warnings] == [("TEACHER_LED", "유도했")]
    assert lint_notice("아이들이 신나서 달렸어요.") == []


def test_notice_keeps_example_and_observed_emoticons():
    text = "블록을 놓았답니다^^\n\n편안한 저녁 보내세요 :)"
    assert keep_example_emoticons(text, "편안한 저녁 보내세요 :)", "") == text.replace("^^", "")
    assert keep_example_emoticons(text, "편안한 저녁 보내세요 :)", "아이의 종이에 ^^가 있었음") == text
    assert keep_example_emoticons(text, None, "") == text


def test_parse_review_keeps_valid_flags_in_priority_order():
    valid = {"A", "B"}
    data = {
        "flags": [
            {"kind": "ambiguous", "child_ids": ["A"], "question": "애매해요?", "options": ["네", "아니요"]},
            {"kind": "incident", "child_ids": ["A", "Z"], "question": "사건사고?", "options": ["부드럽게", "그대로"]},
            {"kind": "incident", "child_ids": ["Z"], "question": "모르는 아이", "options": ["네", "아니요"]},
            {"kind": "conflict", "child_ids": ["A"], "question": "한 가지 선택지", "options": ["네"]},
            {"kind": "weird", "child_ids": ["A"], "question": "종류 없음", "options": ["네", "아니요"]},
        ],
        "joint_events": [
            {"child_ids": ["A", "B"], "facts": [{"child_id": "A", "fact": "a"}, {"child_id": "B", "fact": "b"}]},
            {"child_ids": ["A"], "facts": [{"child_id": "A", "fact": "혼자"}]},
        ],
        "incident_child_ids": ["A", "Z"],
    }
    parsed = schemas.parse_review(data, valid)
    # 사건사고 질문은 버리고 그 아이들을 사건사고로만 옮긴다(부드러운 사건사고 알림장이 기본이다).
    assert [flag["kind"] for flag in parsed["flags"]] == ["ambiguous"]
    assert len(parsed["joint_events"]) == 1 and parsed["incident_child_ids"] == ["A"]


def test_parse_review_keeps_every_split_fact_of_a_child():
    """EV-21: the care given to the bitten child came as a separate item and used to be overwritten (R3)."""
    data = {"flags": [], "incident_child_ids": [], "joint_events": [{"child_ids": ["A", "B"], "facts": [
        {"child_id": "A", "fact": "친구의 팔을 묾"},
        {"child_id": "B", "fact": "친구에게 팔을 물림"},
        {"child_id": "B", "fact": "차가운 수건을 대 줌"},
        {"child_id": "B", "fact": " "},
    ]}]}
    parsed = schemas.parse_review(data, {"A", "B"})
    assert parsed["joint_events"][0]["facts"] == {"A": "친구의 팔을 묾", "B": "친구에게 팔을 물림 차가운 수건을 대 줌"}


def test_review_keeps_questions_about_observed_movements_with_the_word_softly():
    question = "붓을 부드럽게 쓸 때 아이가 어떤 손동작을 보였나요?"
    fact = {"kind": "missing_fact", "child_ids": ["A"], "question": question, "options": []}
    result = schemas.parse_review({"flags": [fact]}, {"A"})
    assert result["flags"] == [fact] and result["incident_child_ids"] == []


def test_parse_review_caps_flags_at_ten():
    flags = [{"kind": "ambiguous", "child_ids": ["A"], "question": f"질문 {i}", "options": ["네", "아니요"]} for i in range(15)]
    assert len(schemas.parse_review({"flags": flags}, {"A"})["flags"]) == 10


def test_json_schemas_close_every_object():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    for schema in (schemas.REVIEW_SCHEMA, schemas.TEXT_SCHEMA, schemas.CONTENT_SCHEMA,
                   schemas.RECORDING_OBSERVATIONS_SCHEMA, schemas.AREA_JOURNAL_SCHEMA, schemas.AREA_JOURNAL_AUTO_SCHEMA):
        walk(schema)


# --- prompts ---------------------------------------------------------------------------------------------------
CLS = ClassCtx("만 2세", "2세")


def test_notice_and_journal_tasks_each_share_one_system_block_with_their_own_rules(bundle):
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "낙엽 줍기", ("자연탐구",))
    common = BlockCtx("c1", None, "낙엽놀이", ("자연탐구",))
    requests = [
        prompts.build_review(bundle, cls=CLS, roster=[child], common=common, blocks=[block]),
        prompts.build_common(bundle, cls=CLS, common=common, all_names=["다온"], writing_examples=None),
        prompts.build_individual(bundle, cls=CLS, child=child, block=block, common=common, common_paragraph="공통", other_names=[],
                                 mode="normal", answers=[], joint_facts=[], recent_notices=[], writing_examples="내 글"),
        prompts.build_revise(bundle, child=child, current_text="글", instruction="짧게", source_text="입력", other_names=[]),
        prompts.build_journal_common(bundle, cls=CLS, text="공통", common=common),
        prompts.build_journal_individual(bundle, cls=CLS, child=child, text="개별", block=block, common=common, incident=False),
        prompts.build_recording_observations(bundle, transcripts={"r1": "다온이가 낙엽을 주웠어요."}, roster=[child]),
        prompts.build_weekly_journal(bundle, child_id=child.child_id, sources=[]),
        prompts.build_journal_word_layout(bundle, layout=[{"text": "관찰내용:"}], instructions="관찰내용만 채워 주세요."),
        prompts.build_area_journal(bundle, cls=CLS, child=child, area="자연탐구", observed_date="2026-12-04", memo="낙엽 놀이"),
        # 2026-12-07 (user): the area journal is also written from the confirmed notices in one click; it is the same group
        prompts.build_area_journal_auto(bundle, cls=CLS, child=child, allowed=["자연탐구"], written=[],
                                        candidates=[{"n": 1, "date": "2026-12-04", "incident": False, "common": "",
                                                     "own": "낙엽 놀이를 했어요.", "special": ""}]),
    ]
    # 2026-12-07: the area suggestion is gone; AITask.AREAS stays in the enum only because a test that is not ours names it
    assert {request.task for request in requests} == set(AITask) - {AITask.AREAS}
    # 2026-12-04: the quarterly area journal is its own group. 2026-12-07 (user): it reads its own rule files instead of the
    # date-based journal's, and the recording extraction (part of the notice path) reads the notice rules, not every file.
    groups = {
        "notice": {AITask.REVIEW, AITask.COMMON, AITask.INDIVIDUAL, AITask.REVISE},
        "recording": {AITask.RECORDING_OBSERVATIONS},
        "journal": {AITask.JOURNAL_COMMON, AITask.JOURNAL_INDIVIDUAL, AITask.WEEKLY_JOURNAL, AITask.JOURNAL_WORD_LAYOUT},
        "area_journal": {AITask.AREA_JOURNAL, AITask.AREA_JOURNAL_AUTO},
    }
    blocks = {}
    for name, tasks in groups.items():
        texts = {request.system_text for request in requests if request.task in tasks}
        assert len(texts) == 1, name  # one byte-identical block per group, so each stays cacheable
        blocks[name] = texts.pop()
        # 2026-12-04: notice calls get their own preface (fill the memo in to fit the child's age); the rest keep the old one
        preface = {"notice": prompts.NOTICE_PREFACE, "area_journal": prompts.AREA_JOURNAL_PREFACE}.get(name, prompts.SYSTEM_PREFACE)
        assert blocks[name].startswith(preface)
    # R22 (user decision): a notice is what happened that day, not the curriculum; journals follow the 5 areas
    assert "common/StandardCurriculum.md" not in blocks["notice"] and "observation/" not in blocks["notice"]
    assert "notice/guide.md" in blocks["notice"] and "common/questioning.md" in blocks["notice"]
    assert "notice/" not in blocks["journal"] and "common/questioning.md" not in blocks["journal"]
    assert "common/StandardCurriculum.md" in blocks["journal"] and "observation/examples.md" in blocks["journal"]
    # 2026-12-07: the recording extraction reads exactly the notice rules (no curriculum, areas or observation files)
    assert blocks["recording"].removeprefix(prompts.SYSTEM_PREFACE) == blocks["notice"].removeprefix(prompts.NOTICE_PREFACE)
    assert blocks["recording"].removeprefix(prompts.SYSTEM_PREFACE).endswith(bundle.text_for(NOTICE_RULES))
    # the area journal reads its own two observation files, not the date-based journal's old ones
    area_rules = blocks["area_journal"].removeprefix(prompts.AREA_JOURNAL_PREFACE)
    assert area_rules.endswith(bundle.text_for(AREA_JOURNAL_RULES))
    assert "observation/area_guide.md" in area_rules and "observation/area_examples.md" in area_rules
    assert "observation/guide.md" not in area_rules and "observation/examples.md" not in area_rules
    assert "observation/area_" not in blocks["journal"] and "legacy/" not in bundle.text


def test_notice_calls_say_nothing_about_areas(bundle):
    """2026-12-07 user: areas are the journal's only. Even when a block carries an area, no notice call mentions one."""
    child = ChildCtx("A", "다온", age_months=30)
    block = BlockCtx("b1", "A", "낙엽 줍기", ("자연탐구", "신체운동·건강"))
    common = BlockCtx("c1", None, "낙엽놀이", ("자연탐구",), place="공원", time_text="10:30")
    notice_requests = [
        prompts.build_review(bundle, cls=CLS, roster=[child], common=common, blocks=[block]),
        prompts.build_review(bundle, cls=CLS, roster=[child], common=common, blocks=[block], omissions_only=True),
        prompts.build_common(bundle, cls=CLS, common=common, all_names=["다온"], writing_examples=None),
        prompts.build_individual(bundle, cls=CLS, child=child, block=block, common=common, common_paragraph="공통", other_names=[],
                                 mode="normal", answers=[], joint_facts=[], recent_notices=[], writing_examples="내 글"),
        prompts.build_revise(bundle, child=child, current_text="글", instruction="짧게", source_text="입력", other_names=[]),
    ]
    for request in notice_requests:
        assert "영역" not in request.system_text, request.task
        assert "영역" not in request.user_text, request.task
        assert "자연탐구" not in request.user_text and "areas" not in request.payload, request.task
    # the place and the time still reach the notice drafts
    assert "장소: 공원" in notice_requests[2].user_text and "시간: 10:30" in notice_requests[2].user_text
    # the journal drafts keep the areas
    journal = prompts.build_journal_common(bundle, cls=CLS, text="공통", common=common)
    assert "영역: 자연탐구" in journal.user_text


def test_drafts_may_make_things_up_except_incidents_health_facts_and_other_names(bundle):
    """2026-12-05 user decision: the ban on making things up is gone. Notices and area journals fill scenes in to fit the
    child's age; only incidents, health or care facts and other children's names stay out unless the teacher wrote them."""
    for preface in (prompts.NOTICE_PREFACE, prompts.AREA_JOURNAL_PREFACE):
        assert "지어내지 않는 것" not in preface and "장소 이름" not in preface and "몇 시" not in preface
        assert "그럴듯하게 지어 채" in preface
        assert "사건사고" in preface and "건강·돌봄 사실" in preface and "다른 아이의 이름은 쓰지 않는다" in preface
    guide = bundle.files["notice/guide.md"]
    assert "## 지어내지 않는 것" not in guide and "## 사실로만 쓰는 것" in guide
    assert "입력에 없는 관심은 지어내지 않는다" not in bundle.files["common/trend.md"]
    # 2026-12-07 user: where an old rule conflicts with the current one, the current one is right; the old text is
    # unlinked, not deleted. The notice and area journal files no longer carry the old "only when the input says so" rules.
    assert "입력에 영유아의 관심·행동이 있을 때만 쓴다" not in bundle.files["common/trend.md"]
    assert "입력에 없으면 쓰지 않는다" not in bundle.files["common/questioning.md"]
    assert "글에 시각이나 장소 이름을 지어 쓰지 않는다" not in bundle.files["common/questioning.md"]
    area_guide = bundle.files["observation/area_guide.md"]
    assert "이 작업에는 지어냄 금지가 없다" in area_guide
    assert "입력에 근거가 있을 때만 쓴다" not in area_guide and "입력에 없는 사실을 더하지 않는다" not in area_guide
    # the old sentences are kept, in the date-based journal's guide and in a file no AI call loads
    assert "입력에 영유아의 관심·행동이 있을 때만 쓴다" in bundle.files["observation/guide.md"]
    archive = (Path(RULES_PATH) / "legacy" / "old_rules.md").read_text(encoding="utf-8")
    assert "입력에 없으면 쓰지 않는다" in archive and "글에 시각이나 장소 이름을 지어 쓰지 않는다" in archive
    assert "legacy/old_rules.md" not in RULE_FILES
    # the dated journal and the recording extraction still write only from their sources
    assert "근거가 있을 때만 쓴다" in prompts.SYSTEM_PREFACE


def test_only_incident_notices_are_told_about_home_requests(bundle):
    """SPEC 8: an ordinary notice must not ask the family to do something at home (R4, EV-22·EV-26)."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "점심을 거의 먹지 않았다.", ("신체운동·건강",))

    def prompt(incident):
        return prompts.build_individual(bundle, cls=CLS, child=child, block=block, common=None, common_paragraph="",
                                        other_names=[], mode="incident_soft" if incident else "normal", answers=[],
                                        joint_facts=[], recent_notices=[], writing_examples=None, incident=incident).user_text

    assert "가정에서 해 달라는 부탁" in prompt(False) and "가정 연계" not in prompt(False)
    assert "가정에서 해 달라는 부탁" not in prompt(True) and "가정 연계" in prompt(True)


def test_individual_prompt_keeps_facts_written_after_a_memo_label(bundle):
    """R7 (EV-24): facts after "메모:" are the day's facts; a request to write something is not."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "산책했다. 메모: 12시 30분에 감기약을 먹임.", ("신체운동·건강",))
    text = prompts.build_individual(bundle, cls=CLS, child=child, block=block, common=None, common_paragraph="",
                                    other_names=[], mode="normal", answers=[], joint_facts=[], recent_notices=[],
                                    writing_examples=None).user_text
    assert "'메모:' 뒤에 적은 내용도 교사가 확인한 오늘의 사실" in text and "써 달라는 요청은 사실이 아니므로" in text
    assert "'투약함' → '약을 먹였어요'" in text and "높임말('드렸어요')을 쓰지 않는다" in text  # R8


def test_individual_prompt_contains_nothing_of_other_children(bundle):
    child = ChildCtx("A", "다온", "서윤이와 자주 놂. 낙엽을 좋아함")
    block = BlockCtx("b1", "A", "서윤이를 밀침. 이든이도 옆에 있었음", ("사회관계",))
    request = prompts.build_individual(
        bundle, cls=CLS, child=child, block=block, common=None, common_paragraph="공통 단락", other_names=["서윤", "이든"],
        mode="incident_soft",
        answers=[{"question": "이든·서윤 이야기는 사건사고로 보여요. 부드럽게 쓸까요?", "answer": "부드럽게"}],
        joint_facts=["서윤이가 넘어져 울음"], recent_notices=["어제는 서윤이와 놀았어요"], writing_examples=None,
    )
    serialized = request.user_text + json.dumps(request.payload, ensure_ascii=False)
    for other in ("서윤", "이든"):
        assert other not in serialized
    assert "다온" in request.user_text and "친구" in request.user_text
    assert "사건사고(부드럽게 쓰기)" in request.user_text


def test_common_prompt_masks_every_child_name(bundle):
    common = BlockCtx("c1", None, "다온이가 먼저 낙엽을 주움. 서윤이도 따라 함", ("자연탐구",))
    request = prompts.build_common(bundle, cls=CLS, common=common, all_names=["다온", "서윤"], writing_examples=None)
    assert "다온" not in request.user_text.split("[반 공통 블록]")[1] and "서윤" not in request.user_text


def test_teacher_examples_replace_the_default_tone_and_are_capped(bundle):
    common = BlockCtx("c1", None, "낙엽놀이")
    with_examples = prompts.build_common(bundle, cls=CLS, common=common, all_names=[], writing_examples="가" * 9000)
    assert with_examples.user_text.count("가") < 7000 and "교사가 직접 쓴 글" in with_examples.user_text
    default = prompts.build_common(bundle, cls=CLS, common=common, all_names=[], writing_examples="  ")
    assert "기본 말투 샘플" in default.user_text


def test_unknown_class_age_is_stated_instead_of_guessed(bundle):
    request = prompts.build_common(bundle, cls=ClassCtx("", None), common=BlockCtx("c1", None, "놀이"), all_names=[], writing_examples=None)
    assert "알 수 없음" in request.user_text and "영유아" in request.user_text


# --- fake client -------------------------------------------------------------------------------------------------
def _review_request(bundle, blocks):
    roster = [ChildCtx(child_id, name) for child_id, name, _ in blocks]
    block_ctx = [BlockCtx(f"b-{child_id}", child_id, text, ("사회관계",)) for child_id, _, text in blocks]
    return prompts.build_review(bundle, cls=CLS, roster=roster, common=None, blocks=block_ctx)


def test_fake_review_marks_incidents_without_asking_and_hides_the_other_childs_name(bundle):
    fake = FakeAIClient()
    result = fake.complete(_review_request(bundle, [("A", "이든", "서윤을 밀침"), ("B", "서윤", "넘어져서 울음"), ("C", "지안", "블록 쌓기")]))
    assert result.data["flags"] == []  # 보호자 안내용으로 쓸지 묻지 않는다
    assert result.data["incident_child_ids"] == ["A", "B"]
    facts = {item["child_id"]: item["fact"] for item in result.data["joint_events"][0]["facts"]}
    assert "서윤" not in facts["A"] and "친구" in facts["A"]
    quiet = fake.complete(_review_request(bundle, [("C", "지안", "블록 쌓기")]))
    assert quiet.data["flags"] == [] and quiet.data["incident_child_ids"] == []


def test_fake_handlers_can_be_replaced_and_calls_are_recorded(bundle):
    fake = FakeAIClient({AITask.AREA_JOURNAL: lambda request: {"content": "그림을 그려 봄."}})
    request = _request(bundle)
    assert fake.complete(request).data == {"content": "그림을 그려 봄."}
    assert fake.calls_for(AITask.AREA_JOURNAL) == [request]
    del fake.handlers[AITask.AREA_JOURNAL]
    with pytest.raises(AIUnavailable):
        fake.complete(request)


def test_fake_keyword_areas_for_the_weekly_journal():
    # the weekly journal's fake still picks an area from the words of a scene (the area suggestion itself is gone)
    assert default_areas("낙엽을 던지며 큰거! 하고 말함") == ["신체운동·건강", "의사소통", "자연탐구"]


# --- Claude client -----------------------------------------------------------------------------------------------
class StubMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


class StubSDK:
    def __init__(self, response=None, error=None):
        self.messages = StubMessages(response, error)
        self.beta = SimpleNamespace(messages=StubMessages(response, error))


def _response(payload=None, *, stop_reason="end_turn", text=None):
    body = text if text is not None else json.dumps(payload or {"text": "결과"}, ensure_ascii=False)
    return SimpleNamespace(
        stop_reason=stop_reason, model="claude-opus-5-5",
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=body)],
        usage=SimpleNamespace(input_tokens=12, output_tokens=7, cache_creation_input_tokens=300, cache_read_input_tokens=None),
    )


def _request(bundle):  # any request will do for the client tests; one of the journal's is the simplest
    return prompts.build_area_journal(bundle, cls=CLS, child=ChildCtx("A", "다온", age_months=26), area="자연탐구",
                                      observed_date="2026-12-04", memo="낙엽 줍기")


def test_claude_request_marks_the_rules_block_for_caching(bundle):
    client = AnthropicClient(api_key="x", model="claude-opus-5-5", effort="medium")
    kwargs = client.build_kwargs(_request(bundle))
    assert kwargs["model"] == "claude-opus-5-5" and kwargs["max_tokens"] == 16000
    assert kwargs["system"] == [{"type": "text", "text": _request(bundle).system_text, "cache_control": {"type": "ephemeral"}}]
    assert kwargs["messages"] == [{"role": "user", "content": _request(bundle).user_text}]
    assert kwargs["output_config"]["effort"] == "medium"
    assert kwargs["output_config"]["format"] == {"type": "json_schema", "schema": schemas.AREA_JOURNAL_SCHEMA}
    assert "thinking" not in kwargs  # Opus 5.5 always thinks; no parameter needed


@pytest.mark.parametrize("model,expected", [
    ("claude-opus-5-5", True), ("claude-sonnet-5-5", True), ("claude-haiku-5-5", False), ("claude-opus-4-8", False)])
def test_server_side_fallbacks_follow_the_model(model, expected):
    kwargs = AnthropicClient(api_key="x", model=model).build_kwargs(AIRequest(AITask.COMMON, "s", "u", None))
    assert ("fallbacks" in kwargs) is expected
    if expected:
        assert kwargs["betas"] == ["server-side-fallback-2026-07-01"] and kwargs["fallbacks"] == "default"
        assert "output_config" not in kwargs  # no schema and no effort given
    assert "fallbacks" not in AnthropicClient(api_key="x", model=model, fallbacks=False).build_kwargs(AIRequest(AITask.COMMON, "s", "u", None))


def test_claude_success_parses_json_and_maps_usage(bundle):
    sdk = StubSDK(_response({"content": "낙엽을 주워 봄."}))
    result = AnthropicClient(api_key="x", model="claude-opus-5-5", sdk=sdk).complete(_request(bundle))
    assert result.data == {"content": "낙엽을 주워 봄."} and result.model == "claude-opus-5-5"
    assert (result.usage.input_tokens, result.usage.cache_creation_input_tokens, result.usage.cache_read_input_tokens) == (12, 300, 0)
    assert len(sdk.beta.messages.calls) == 1 and sdk.messages.calls == []  # fallbacks need the beta endpoint


def test_claude_uses_plain_endpoint_when_fallbacks_are_off(bundle):
    sdk = StubSDK(_response({"content": ""}))
    AnthropicClient(api_key="x", model="claude-haiku-5-5", sdk=sdk).complete(_request(bundle))
    assert len(sdk.messages.calls) == 1 and sdk.beta.messages.calls == []


@pytest.mark.parametrize("response,error", [
    (_response(stop_reason="refusal", text=""), AIRefusal),
    (_response(stop_reason="max_tokens", text="{"), AITruncated),
    (_response(text="JSON 아님"), AIBadOutput),
    (_response(text="[1, 2]"), AIBadOutput),
])
def test_claude_response_problems_raise_typed_errors(bundle, response, error):
    with pytest.raises(error):
        AnthropicClient(api_key="x", model="claude-opus-5-5", sdk=StubSDK(response)).complete(_request(bundle))


class StatusError(Exception):
    def __init__(self, status_code=None):
        super().__init__("boom")
        self.status_code = status_code


@pytest.mark.parametrize("status,error,code", [
    (429, AIRateLimited, "AI_RATE_LIMITED"), (401, AINotConfigured, "AI_AUTH"), (503, AIUnavailable, "AI_UNAVAILABLE"),
    (None, AIUnavailable, "AI_UNAVAILABLE")])
def test_claude_api_errors_are_mapped_by_status(bundle, status, error, code):
    client = AnthropicClient(api_key="x", model="claude-opus-5-5", sdk=StubSDK(error=StatusError(status)))
    with pytest.raises(error) as caught:
        client.complete(_request(bundle))
    assert caught.value.code == code


def test_factory_builds_the_configured_client():
    assert isinstance(create_ai_client(Settings(ai_provider="fake")), FakeAIClient)
    unconfigured = create_ai_client(Settings(ai_provider="anthropic", anthropic_api_key=""))
    assert isinstance(unconfigured, NotConfiguredAIClient)
    with pytest.raises(AINotConfigured):
        unconfigured.complete(AIRequest(AITask.COMMON, "s", "u", None))
    configured = create_ai_client(Settings(ai_provider="anthropic", anthropic_api_key="key", ai_model="claude-sonnet-5-5", ai_effort="low"))
    assert isinstance(configured, AnthropicClient) and configured.model == "claude-sonnet-5-5" and configured.effort == "low"
    with pytest.raises(ValueError):
        create_ai_client(Settings(ai_provider="other"))


def test_default_settings_leave_the_api_key_empty():
    assert Settings().anthropic_api_key == "" and Settings().ai_provider == "anthropic"


# --- usage gateway ---------------------------------------------------------------------------------------------------
def test_gateway_records_usage_and_failures(tmp_path, bundle):
    database = Database(str(tmp_path / "usage.sqlite3"))
    fake = FakeAIClient({AITask.COMMON: lambda request: (_ for _ in ()).throw(AIUnavailable("끊김"))})
    gateway = AIGateway(fake, database, "hash123")
    gateway.call(_request(bundle), teacher_id="T", session_id="S")
    with pytest.raises(AIUnavailable):
        gateway.call(prompts.build_common(bundle, cls=CLS, common=BlockCtx("c", None, "놀이"), all_names=[], writing_examples=None),
                     teacher_id="T", session_id="S")
    with database.connect() as connection:
        rows = connection.execute("SELECT task, status, error_code, rules_hash, session_id FROM ai_calls ORDER BY rowid").fetchall()
    assert [tuple(row) for row in rows] == [("area_journal", "ok", None, "hash123", "S"), ("common", "error", "AI_UNAVAILABLE", "hash123", "S")]


def test_notice_prompts_show_the_common_time_as_the_common_activitys(tmp_path):
    """R9 (EV-25): a nap is not at the common activity's 10:00. Own values stay; journal prompts are unchanged."""
    from tests.flow_helpers import add_children, block_of, fill, open_session, running_env, V2

    with running_env(tmp_path) as env:
        add_children(env, ["다온", "이든"])
        session = open_session(env)
        fill(env, session, None, "간식 시간에 생일 축하를 했다.", ("사회관계",), place="교실", time_text="10:00")
        fill(env, session, "다온", "다온이는 낮잠 시간에 뒤척였다.", ("신체운동·건강",))
        fill(env, session, "이든", "이든이는 블록을 쌓았다.", ("자연탐구",), place="블록 영역", time_text="11:00")
        job = env.client.post(f"{V2}/sessions/{session['session_id']}/generate", headers=env.headers).json()
        assert job["status"] == "completed", job
        calls = {call.payload["name"]: call.user_text for call in env.app.state.ai_client.calls_for(AITask.INDIVIDUAL)}
        assert "시간: 이 아이 입력에는 없음(반 공통 활동의 시간은 10:00" in calls["다온"]
        assert "장소: 이 아이 입력에는 없음(반 공통 활동의 장소는 교실" in calls["다온"]
        assert "장소: 블록 영역" in calls["이든"] and "시간: 11:00" in calls["이든"]
        review = env.app.state.ai_client.calls_for(AITask.REVIEW)[0].user_text
        assert "이 아이 입력에는 없음(반 공통 활동의 시간은 10:00" in review
        # the journal still gets the place/time it had before (calculated by its own path)
        journal = [call.user_text for call in env.app.state.ai_client.calls_for(AITask.JOURNAL_INDIVIDUAL)]
        assert all("이 아이 입력에는 없음" not in text for text in journal)


def test_review_prompt_puts_what_happened_to_a_child_on_that_childs_side(bundle):
    """R11 (EV-21): the bitten child's care belongs to the bitten child's facts even when written in the biter's block."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "블록을 쌓았다.", ("자연탐구",))
    text = prompts.build_review(bundle, cls=CLS, roster=[child], common=None, blocks=[block]).user_text
    assert "그 아이에게 일어난 일(다친 곳, 받은 처치, 들은 사과)을 모두 그 아이 쪽에 쓴다" in text


def test_review_prompt_keeps_a_mention_out_of_joint_events(bundle):
    """R16 (EV-71): a child only mentioned in another child's block got that child's action as its own side."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "블록을 쌓았다.", ("자연탐구",))
    text = prompts.build_review(bundle, cls=CLS, roster=[child], common=None, blocks=[block]).user_text
    assert "사건사고이거나 얽힌 아이들 각자의 입력에 그 일이 함께 적혀 있을 때만 넣는다" in text
    assert "그 일은 입력을 적은 아이의 관찰로만 둔다" in text


def test_journal_prompt_keeps_learning_within_what_was_observed(bundle):
    """R17 (EV-31): the learning sentence widened one word read on one sign to the signs around it."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "블록을 쌓았다.", ("자연탐구",))
    text = prompts.build_journal_individual(bundle, cls=CLS, child=child, text="블록을 쌓았다.", block=block,
                                            common=None, incident=False).user_text
    assert "text의 경험은 관찰에 나온 그 대상과 행동으로 쓴다" in text and "‘주변’, ‘여러’, ‘다른’ 대상으로 넓히지 않는다" in text


def test_journal_prompt_keeps_incident_facts_out_of_content(bundle):
    """R12 (EV-29): an incident written in both content and incident showed up twice in the journal."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "친구에게 손등을 물려 울었다.", ("사회관계",))
    text = prompts.build_journal_individual(bundle, cls=CLS, child=child, text="친구에게 손등을 물려 울었다.", block=block,
                                            common=None, incident=True).user_text
    # R13: incidents go in content, in the order they happened; incident stays empty (no repetition, no reordering)
    assert "content 안에 일어난 순서대로 쓰고, incident는 빈 문자열로 둔다" in text and "같은 사건을 두 번 쓰지 않는다" in text


def test_individual_prompt_keeps_limiting_and_negative_words(bundle):
    """R15 (EV-60): '…만 했다' must not become '…을 했다'."""
    child = ChildCtx("A", "다온")
    block = BlockCtx("b1", "A", "블록만 쌓았다.", ("자연탐구",))
    text = prompts.build_individual(bundle, cls=CLS, child=child, block=block, common=None, common_paragraph="",
                                    other_names=[], mode="normal", answers=[], joint_facts=[], recent_notices=[],
                                    writing_examples=None).user_text
    assert "제한·부정 표현('만', '뿐', '안', '못', '않았다', '지 않고')은 뜻이 바뀌지 않게 살린다" in text
