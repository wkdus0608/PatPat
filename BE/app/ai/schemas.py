"""JSON schemas for structured output and the code-side validation of the results."""
import re

from app.ai.observations import confirmed_color, confirmed_injury_details
from app.ai.text_privacy import TRANSPORT, mask_transport_peers
from app.ai.types import AIBadOutput
from app.rules.loader import AREAS

FLAG_KINDS = ("conflict", "unresolved", "missing_fact", "ambiguous")
KIND_PRIORITY = {kind: index for index, kind in enumerate(FLAG_KINDS)}
MAX_FLAGS = 10
MAX_DETAIL_QUESTIONS = 6  # 얇은 입력 보충 질문(missing_fact)은 학급 전체에서 6개까지다(규칙 '역질문 정책').
MAX_DETAIL_QUESTIONS_PER_CHILD = 2

_STR = {"type": "string"}
_STR_LIST = {"type": "array", "items": _STR}
JOURNAL_WORD_FIELDS = ("이름", "성별", "반", "생년월일", "관찰일", "관찰기간", "관찰장소", "관찰시간", "관찰영역", "관찰내용",
                       "해석및지원계획", "작성교사")
JOURNAL_WORD_LAYOUT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["placements"],
    "properties": {"placements": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["slot", "fields"],
        "properties": {"slot": _STR,
                       "fields": {"type": "array", "items": {"type": "string", "enum": list(JOURNAL_WORD_FIELDS)}}},
    }}},
}

REVIEW_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["flags", "joint_events", "incident_child_ids"],
    "properties": {
        "flags": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "child_ids", "question", "options"],
                "properties": {
                    "kind": {"type": "string", "enum": list(FLAG_KINDS)},
                    "child_ids": _STR_LIST,
                    "question": _STR,
                    "options": _STR_LIST,
                },
            },
        },
        "joint_events": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["child_ids", "facts"],
                "properties": {
                    "child_ids": _STR_LIST,
                    "facts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["child_id", "fact"],
                            "properties": {"child_id": _STR, "fact": _STR},
                        },
                    },
                },
            },
        },
        "incident_child_ids": _STR_LIST,
    },
}

TEXT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {"text": _STR},
}

NOTICE_INCIDENT_HEADING = "특이사항"
INJURY_CONFIRMATION_LABELS = {"body_part": "부위 확인 필요", "laterality": "좌우 확인 필요", "care": "처치 확인 필요"}
INCIDENT_NOTICE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "special_notes", "missing_injury_details"],
    "properties": {
        "text": _STR,
        "special_notes": _STR,
        "missing_injury_details": {"type": "array", "items": {"type": "string", "enum": list(INJURY_CONFIRMATION_LABELS)}},
    },
}

RECORDING_OBSERVATIONS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["observations"],
    "properties": {"observations": {"type": "array", "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["recording_id", "quote", "scope", "child_id", "heard_name", "corrections"],
        "properties": {
            "recording_id": _STR, "quote": _STR, "child_id": _STR, "heard_name": _STR,
            "scope": {"type": "string", "enum": ["common", "individual", "unresolved"]},
            "corrections": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["original", "replacement", "occurrence"],
                "properties": {"original": _STR, "replacement": _STR, "occurrence": {"type": "integer"}},
            }},
        },
    }}},
}

REVIEW_WITH_METADATA_SCHEMA = {
    **REVIEW_SCHEMA,
    "required": [*REVIEW_SCHEMA["required"], "metadata"],
    "properties": {
        **REVIEW_SCHEMA["properties"],
        "metadata": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["block_id", "place", "time_text"],
                "properties": {"block_id": _STR, "place": _STR, "time_text": _STR},
            },
        },
    },
}

CONTENT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["content", "learning", "incident"],
    "properties": {
        "content": _STR,
        "learning": {"type": "array", "items": {
            "type": "object",
            "additionalProperties": False,
            "required": ["areas", "evidence", "text"],
            "properties": {
                "areas": {"type": "array", "items": {"type": "string", "enum": list(AREAS)}},
                "evidence": _STR,
                "text": _STR,
            },
        }},
        "incident": _STR,
    },
}

# 2026-12-04 mentor feedback: a quarterly journal entry is one area. 2026-12-05 user: it is one paragraph whose sentences
# all follow on from each other (development level -> support -> reaction -> support to come), not four separate parts.
AREA_JOURNAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["content"],
    "properties": {"content": _STR},
}

AREAS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["areas"],
    "properties": {"areas": {"type": "array", "items": {"type": "string", "enum": list(AREAS)}}},
}


def require_text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AIBadOutput(f"AI 응답에 '{key}'가 없거나 비어 있습니다.")
    return value.strip()


_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_UNOBSERVED_REFLECTION = re.compile(
    r"(느낌)을\s*살펴보는\s*모습이었|(관심)을\s*(?:넓혀|키워)\s*볼\s*수\s*있었"
)
_INCIDENT_START = re.compile(r"^(?:이후에?|그\s*뒤|나중에)\s")
_INCIDENT_DETAIL = re.compile(r"부딪|넘어[져졌짐]|쓸[렸림]|까[졌짐]|긁[혔힘]|다[쳤침]|다툼|밀었|밴드|상처")
_PEER_INJURY_DETAILS = re.compile(
    r"(?P<continuation>^|,\s*)(?:친구|또래|상대 아이)(?:가|는|도|의)\s+"
    r"(?:(?:왼쪽|오른쪽|좌측|우측)\s+)?[가-힣]{1,5}(?:이|가|을|를)\s+"
    r"(?:(?:살짝|약간|조금)\s+)?(?:긁혔|쓸렸|까졌|부었)"
    r"(?:(?:(?:어요|습니다|답니다)|고,?\s*\d+분\s*뒤\s+붉은\s*기가\s+(?:옅어졌|가라앉았)어요)\.$"
    r"|(?P<linked>으며,\s+|고,\s+))"
)
_COLOR_REVIEW = re.compile(r"^처음(?:\s+말한\s+색|(?:에는|에)\s+.{0,42}라고\s+(?:이야기|말)).{0,36}확인")


def _preserve_confirmed_color(text: str, source: str, *, journal: bool = False) -> str:
    color = confirmed_color(source)
    if not color or not text.strip():
        return text
    confirmed = f"교사가 확인한 색은 {color}임." if journal else f"선생님이 확인한 색은 {color}이었어요."
    sentences = _SENTENCE_BREAK.split(text.strip())
    for index, sentence in enumerate(sentences):
        if _COLOR_REVIEW.search(sentence):
            sentences[index] = confirmed
            if index + 1 < len(sentences):
                sentences[index + 1] = sentences[index + 1].removeprefix("그래도 ")
            return " ".join(sentences)
    return text if color in text else f"{text.rstrip()} {confirmed}"


def drop_unobserved_reflections(text: str, source: str) -> str:
    """Remove standalone, unsupported follow-up interpretations after the actual observation."""
    parts = re.split(r"(?<=[.!?])(\s+)", text)
    evidence = _bigrams(source)
    for index in range(2, len(parts), 2):
        match = _UNOBSERVED_REFLECTION.search(parts[index])
        focus = match and (match[1] or match[2])
        if not focus or focus in source:
            continue
        other_sentences = _bigrams(" ".join(parts[:index:2] + parts[index + 2::2]))
        new_evidence = (_bigrams(parts[index]) & evidence) - other_sentences
        if len(new_evidence) <= 3:
            parts[index - 1:index + 1] = ["", ""]
    return "".join(parts)


_ROUTINE_CLOSING = re.compile(
    r"(?:(?:자세한\s+(?:이야기|상황|내용)[은는]|"
    r"(?:(?:자세한\s+(?:이야기|상황|내용)가|[^\"“.!?\n]+?에\s*대해)\s+)?"
    r"(?:더\s+)?궁금하신\s*(?:경우|점은|점이\s*있으시면))\s+)?"
    r"하원\s*(?:시|때|하실\s*때)\s+(?:자세히\s+)?(?:전해|안내|말씀)\s*(?:해\s*)?"
    r"(?:드리(?:겠습니다|도록\s*하겠습니다)|드릴게요)[.!?^]*"
    r"|(?:어머님,\s*아버님께서도\s+)?집에서도?\s+[^\"“.!?\n]+?이야기를?\s*"
    r"(?:나눠|나누어)\s*(?:주시면|보시면)\s*좋을\s*것\s*같(?:습니다|아요)[.!?^]*"
)


def clean_routine_notice(text: str, source: str) -> str:
    text = drop_unobserved_reflections(text, source)
    parts = re.split(r"(?<=[.!?^])(\s+)", text)
    for index in range(0, len(parts), 2):
        if _ROUTINE_CLOSING.fullmatch(parts[index].strip()):
            parts[index] = ""
            if index:
                parts[index - 1] = ""
    return "".join(parts).strip()


def _separate_incident_intro(body: str, notes: str, source: str) -> tuple[str, str]:
    """Move preceding routine sentences only when the memo and notes mark a later incident."""
    def boundary(sentences: list[str]) -> int:
        return next((index for index, line in enumerate(sentences) if _INCIDENT_DETAIL.search(line)), 0)

    observed = _SENTENCE_BREAK.split(source.strip())
    written = _SENTENCE_BREAK.split(notes)
    observed_start, written_start = boundary(observed), boundary(written)
    if not observed_start or not written_start:
        return body, notes
    if not (_INCIDENT_START.match(observed[observed_start]) and _INCIDENT_START.match(written[written_start])):
        return body, notes

    reference = _bigrams(" ".join(observed[:observed_start]))
    for sentence in written[:written_start]:
        terms = _bigrams(sentence)
        if len(terms) < 8 or len(terms & reference) / len(terms) < 0.65:
            return body, notes
    body = " ".join(drop_repeated_sentences([body, *written[:written_start]]))
    return body, " ".join(written[written_start:])


def _recover_routine(source: str, *, journal: bool) -> str:
    sentences = _SENTENCE_BREAK.split(source.strip())
    boundary = next((index for index, line in enumerate(sentences) if _INCIDENT_START.match(line)), 0)
    routine = sentences[:boundary]
    if not routine or _INCIDENT_DETAIL.search(" ".join(routine)) or not _INCIDENT_DETAIL.search(" ".join(sentences[boundary:])):
        return ""
    # Change only a confirmed past-tense ending, leaving the entire observation intact.
    if any(len(line) < 3 or not line.endswith("다.") or not "가" <= line[-3] <= "힣"
           or (ord(line[-3]) - 0xAC00) % 28 != 20 for line in routine):
        return ""
    ending = "음." if journal else "어요."
    return " ".join(line[:-2] + ending for line in routine)


_PEER_REFERENCE = rf"(?:{TRANSPORT}|친구|또래)"
_SUBJECT_PARTICLE = r"(?:이가|이는|가|는|은|이)"


def _preserve_incident_facts(text: str, source: str, subject: str, *, journal: bool) -> str:
    """Preserve the stated outcome and the actor of an explicitly described dispute."""
    if "헛디뎌" in source and "넘어" not in source:
        text = text.replace("헛디뎌 넘어졌", "헛디뎠").replace("헛디뎌 넘어짐", "헛디딤")
    if not subject:
        return text
    actor = rf"(?:{re.escape(subject)}|{_PEER_REFERENCE}){_SUBJECT_PARTICLE}"
    pattern = re.compile(
        rf"(?:(?P<first>{actor})\s+)?(?P<holder>{actor})\s+잡(?:고\s+있던|은)\s+"
        rf"(?P<object>[가-힣 ]{{1,28}}?[을를])\s+(?:(?P<last>{actor})\s+)?당겼다\."
    )
    observations = [pattern.fullmatch(_INCIDENT_START.sub("", line)) for line in _SENTENCE_BREAK.split(source.strip())]
    matched = [item for item in observations if item and bool(item["first"]) != bool(item["last"])]
    if len(matched) != 1:
        return text
    event = matched[0]
    holder_is_subject = event["holder"].startswith(subject)
    puller_is_subject = (event["first"] or event["last"]).startswith(subject)
    if holder_is_subject == puller_is_subject:
        return text
    own, other, action = ("아동이", "또래가", "당김.") if journal else ("아이가", "친구가", "당겼어요.")
    holder, puller = (own, other) if holder_is_subject else (other, own)
    wording = f"{holder} 잡고 있던 {event['object']} {puller} {action}"
    sentence = re.compile(rf"(?=\S)[^.?!]*{re.escape(event['object'])}[^.?!]*당(?:겼어요|기는 일이 있었어요|김|겼음)\.")
    text = sentence.sub(wording, text, count=1)
    if journal and not holder_is_subject:
        # Preserve an explicitly observed peer injury in the internal record when the draft only records the impact.
        impact = re.search(rf"{re.escape(event['holder'])}\s+(?P<action>[^.?!]*?주저앉)아 (?P<injury>[^.?!]*쓸렸)다\.", source)
        if impact:
            abridged = f"또래가 {impact['action']}음."
            full = f"또래가 {impact['action']}아 {impact['injury']}음."
            text = text.replace(abridged, full, 1)
    return text


def render_notice(data: dict, *, incident: bool, unresolved_side: bool = False, source: str = "", subject: str = "") -> str:
    if not incident:
        text = clean_routine_notice(require_text(data, "text"), source)
        return _preserve_confirmed_color(text, source)

    body = data.get("text")
    if not isinstance(body, str):
        raise AIBadOutput("AI 응답에 알림장 본문이 없습니다.")
    special_notes = require_text(data, "special_notes")
    missing = data.get("missing_injury_details")
    if not isinstance(missing, list) or any(
        not isinstance(key, str) or key not in INJURY_CONFIRMATION_LABELS for key in missing
    ):
        raise AIBadOutput("AI 응답의 부상 확인 항목을 읽을 수 없습니다.")
    missing_details = set(missing) - confirmed_injury_details(source)
    if unresolved_side:
        missing_details.add("laterality")
    markers = [label for key, label in INJURY_CONFIRMATION_LABELS.items() if key in missing_details]
    body, special_notes = _separate_incident_intro(body.strip(), special_notes, source)
    special_notes = _preserve_incident_facts(special_notes, source, subject, journal=False)
    special_notes = "".join(
        _PEER_INJURY_DETAILS.sub(
            lambda match: (" " if match["continuation"] else "") + "친구가 다쳤어요." + (" " if match["linked"] else ""),
            part,
        )
        for part in re.split(r"(?<=[.!?])(\s+)", special_notes)
    )
    section = "\n".join((NOTICE_INCIDENT_HEADING, special_notes, *markers))
    body = clean_routine_notice(body, source) or _recover_routine(source, journal=False)
    body = mask_transport_peers(_preserve_confirmed_color(body, source), subject, "친구")
    return "\n\n".join(part for part in (body, section) if part)


def _bigrams(sentence: str) -> set[str]:
    compact = re.sub(r"\s+", "", sentence)
    return {compact[index:index + 2] for index in range(len(compact) - 1)}


def drop_repeated_sentences(parts: list[str], threshold: float = 0.6) -> list[str]:
    """앞에서 이미 쓴 한 문장의 글자 짝 중 60% 이상을 다시 쓴 문장은 같은 사실을 되풀이한 것이므로 뺀다.

    뒤 문장이 더 길어 새 사실이 있으면 겹치는 비율이 낮아 남는다. 글자 짝이 6개 미만인 짧은 문장은 건드리지 않는다.
    """
    kept: list[set[str]] = []
    result: list[str] = []
    for part in parts:
        sentences = []
        for sentence in _SENTENCE_BREAK.split(part.strip()):
            if not sentence:
                continue
            grams = _bigrams(sentence)
            if len(grams) >= 6 and any(len(grams & old) / len(grams) >= threshold for old in kept):
                continue
            kept.append(grams)
            sentences.append(sentence)
        if sentences:
            result.append(" ".join(sentences))
    return result


_HANDOFF = re.compile(r"건넸|건네|건넴")
_MUTUAL_PLAY = re.compile(r"주고\s*받|돌려줬|(?:함께|같이).{0,12}(?:놀|만들|쌓)")
_JOINT_PLAY_INTERPRETATION = re.compile(r"(?:블록|도구|놀잇감|재료|자동차).{0,14}주고\s*받|(?:함께|같이)\s*놀이")
_OBSERVED_UTTERANCE = re.compile(
    r"""["'“‘]([^"'”’\n]{1,80})["'”’]\s*이?라고\s*(?:말했|이야기했|대답했|물었|외쳤)"""
    r"(?:다|어요|습니다|음)(?=\s*(?:[.!?]|$))"
)
_JOURNAL_MOTIVE = re.compile(
    r"^(?:계기:\s*)?[^.!?\n]*(?:흥미|관심)를\s*보이는\s*(?:영유아|유아|영아|아이)들?을\s*고려하여\s*"
)


def _journal_subject(text: str, subject: str) -> str:
    text = mask_transport_peers(text, subject, "또래")
    if not subject:
        return text
    name = rf"(?<![가-힣]){re.escape(subject)}(?:이(?=[가는]))?(가|는|이|은)(?=\s)"
    text = re.sub(name, lambda match: "아동" + {"가": "이", "는": "은"}.get(match[1], match[1]), text)
    return text.replace(subject, "아동") if subject.startswith("⟦C:") else text


def render_journal(data: dict, source: str, areas: tuple[str, ...], *, subject: str = "") -> str:
    content = data.get("content")
    if not isinstance(content, str):
        raise AIBadOutput("AI 응답에 관찰내용이 없습니다.")
    if not subject and not re.search(r"흥미|관심", source):
        content, removed = _JOURNAL_MOTIVE.subn("", content, count=1)
        if removed and not re.search(r"교사|선생님|지원|제공", source):
            content = content.replace("만들도록 지원함.", "만듦.", 1)
    content = _preserve_confirmed_color(content, source, journal=True)
    incident = data.get("incident")
    if isinstance(incident, str) and incident.strip():
        recovered = _recover_routine(source, journal=True) if not content.strip() else ""
        content = _journal_subject(content.strip() or recovered, subject)
        incident = _preserve_incident_facts(incident, source, subject, journal=True)
        incident = _journal_subject(incident, subject)
        if recovered:
            # A generated chronology may repeat the recovered observation without adding a fact.
            words = _bigrams(content)
            tail = " 뒤 발생함."
            incident = " ".join(
                line for line in _SENTENCE_BREAK.split(incident)
                if not line.endswith(tail) or not (terms := _bigrams(line.removesuffix(tail)))
                or len(terms & words) / len(terms) < 0.65
            )
    parts = [content.strip()] if content.strip() else []
    if isinstance(incident, str) and incident.strip() and incident.strip() not in content:
        parts.append(incident.strip())  # 일어난 일(내용 → 사건사고)을 먼저 쓰고 해석(learning)은 마지막에 붙인다(2026-11-22 사용자 결정)
    selected = set(areas or AREAS)
    learning = data.get("learning")
    interpretations = []
    utterances = set(_OBSERVED_UTTERANCE.findall(source))
    one_way_handoff = _HANDOFF.search(source) and not _MUTUAL_PLAY.search(source)
    if isinstance(learning, list):
        for item in learning:
            if not isinstance(item, dict):
                continue
            labels, evidence, text = item.get("areas"), item.get("evidence"), item.get("text")
            if not isinstance(labels, list) or not labels or not all(
                isinstance(label, str) and label in selected for label in labels
            ):
                continue
            if not isinstance(evidence, str) or not evidence.strip() or evidence.strip() not in source:
                continue
            if isinstance(text, str) and text.strip() and not any(text.strip() in part for part in parts + interpretations):
                sentence = text.strip()
                if one_way_handoff and _JOINT_PLAY_INTERPRETATION.search(sentence):
                    continue
                quote = evidence.strip()
                if quote in utterances and not any(quote in part for part in parts):
                    parts.append(f'“{quote}”라는 발화가 있었음.')
                interpretations.append(sentence if sentence.endswith((".", "!", "?", "…")) else sentence + ".")
    parts = drop_repeated_sentences(parts + interpretations)
    if not parts:
        raise AIBadOutput("AI 응답에 작성된 관찰내용이 없습니다.")
    text = " ".join(parts)
    return _journal_subject(text, subject) if isinstance(incident, str) and incident.strip() else text


def cap_detail_questions(flags: list[dict], rank: dict[str, int] | None = None) -> list[dict]:
    """직접 입력으로 사실을 묻는 질문(missing_fact)은 아이마다 2개, 학급 전체 6개까지만 남긴다.

    남길 질문은 rank(아이 → 순위, 작을수록 먼저)로 고른다. 규칙은 하지 않은 일을 먼저, 그다음 입력이 짧은 아이부터
    묻게 하므로 모델이 나열한 순서와 무관해야 한다. rank에 없는 아이는 맨 뒤이고 같은 순위는 먼저 온 순서다.
    R27: 모든 아이의 첫 질문을 순위대로 먼저 채우고, 남는 자리에 두 번째 질문을 채운다(한 아이의 두 번째 질문 때문에
    다른 아이가 질문을 하나도 못 받으면 그 아이 알림장은 한 문장으로 끝난다). 남은 질문의 출력 순서는 원래 순서를 지킨다."""
    rank = rank or {}
    detail = [index for index, flag in enumerate(flags) if flag["kind"] == "missing_fact"]
    detail.sort(key=lambda index: (min((rank.get(child_id, len(rank)) for child_id in flags[index]["child_ids"]),
                                       default=len(rank)), index))
    keep, per_child = set(), {}
    for round_limit in range(1, MAX_DETAIL_QUESTIONS_PER_CHILD + 1):
        for index in detail:
            child_ids = flags[index]["child_ids"]
            if index in keep or len(keep) >= MAX_DETAIL_QUESTIONS or any(per_child.get(child_id, 0) >= round_limit
                                                                         for child_id in child_ids):
                continue
            keep.add(index)
            for child_id in child_ids:
                per_child[child_id] = per_child.get(child_id, 0) + 1
    return [flag for index, flag in enumerate(flags) if flag["kind"] != "missing_fact" or index in keep]


_INCIDENT_TONE_QUESTION = re.compile(
    r"(?:부드럽게|부드러운\s*(?:표현으로|말투로)|보호자\s*안내용으로)\s*"
    r"(?:쓸까요|써\s*(?:드릴까요|도\s*될까요)|전할까요|"
    r"(?:작성|표현|정리|안내)\s*(?:할까요|해\s*드릴까요))"
)


_ID_TOKEN = re.compile(rf"\s*{TRANSPORT}\s*")


def _review_id(value):
    """R26: with protected text the review prompt shows each child as 'I07 (C09)'. When the model writes the name alias
    (C09) where an id belongs, decoding turns it into that child's name token, so read the token as the child's id."""
    if isinstance(value, str) and (match := _ID_TOKEN.fullmatch(value)):
        return match[1]
    return value


def parse_review(data: dict, valid_child_ids: set[str], *, allow_common: bool = False,
                 detail_rank: dict[str, int] | None = None) -> dict:
    """Keep well-formed class or child questions, ordered by priority."""
    flags = []
    asked_incident_ids = []
    for raw in data.get("flags") or []:
        if not isinstance(raw, dict):
            continue
        kind = raw.get("kind")
        question = raw.get("question")
        options = [str(option).strip() for option in (raw.get("options") or []) if str(option).strip()]
        requested_ids = raw.get("child_ids")
        if not isinstance(requested_ids, list):
            continue
        child_ids = [child_id for child_id in map(_review_id, requested_ids) if isinstance(child_id, str) and child_id in valid_child_ids]
        if not isinstance(question, str) or not question.strip():
            continue
        # Legacy results and misclassified tone questions only mark the affected children as incidents.
        tone_options = {"부드럽게", "그대로"}.issubset(options)
        if kind == "incident" or tone_options or _INCIDENT_TONE_QUESTION.search(question):
            asked_incident_ids.extend(child_ids)
            continue
        is_common = allow_common and not requested_ids
        direct_answer_only = kind == "missing_fact" and raw.get("options") == []
        if kind not in KIND_PRIORITY or (not direct_answer_only and not 2 <= len(options) <= 4):
            continue
        if not child_ids and not is_common:
            continue
        flags.append({"kind": kind, "child_ids": child_ids, "question": question.strip(), "options": options})
    flags.sort(key=lambda flag: KIND_PRIORITY[flag["kind"]])
    flags = cap_detail_questions(flags, detail_rank)
    events = []
    for raw in data.get("joint_events") or []:
        if not isinstance(raw, dict):
            continue
        facts = {}
        for item in raw.get("facts") or []:
            child_id = _review_id(item.get("child_id")) if isinstance(item, dict) else None
            if child_id in valid_child_ids and isinstance(item.get("fact"), str):
                fact = item["fact"].strip()
                if not fact:
                    continue
                # the model sometimes splits one child's side into several items; keep them all, in order (R3)
                previous = facts.get(child_id)
                facts[child_id] = f"{previous} {fact}" if previous else fact
        if len(facts) >= 2:
            events.append({"child_ids": list(facts), "facts": facts})
    incident_ids = [child_id for child_id in map(_review_id, data.get("incident_child_ids") or []) if child_id in valid_child_ids]
    incident_ids = list(dict.fromkeys([*incident_ids, *asked_incident_ids]))
    return {"flags": flags[:MAX_FLAGS], "joint_events": events, "incident_child_ids": incident_ids}


def parse_areas(data: dict) -> list[str]:
    areas = [area for area in (data.get("areas") or []) if area in AREAS]
    return list(dict.fromkeys(areas))
