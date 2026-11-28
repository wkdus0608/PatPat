"""Rule-based checks and narrowly scoped style cleanup for generated notices."""
import re

_TEXT_EMOTICON = re.compile(r"\^{2,}|[:;]-?[)(DPp](?!\w)")

# Words that read as teacher-led (rules/common/trend.md). Stems, so conjugations match.
TEACHER_LED_STEMS = ("유도했", "시켰", "하게 했", "가르쳤", "지도했", "이끌었", "진행했")

# Feelings the notice must not add unless the teacher's own input already says so.
UNSUPPORTED_FEELING_STEMS = ("즐거워", "신나", "신이 나", "뿌듯", "기뻐", "행복해", "재미있어", "재밌어", "집중했", "집중하는")


def keep_example_emoticons(text: str, examples: str | None, source: str) -> str:
    if not examples or not examples.strip():
        return text
    allowed = set(_TEXT_EMOTICON.findall(examples + "\n" + source))
    return _TEXT_EMOTICON.sub(lambda match: match.group() if match.group() in allowed else "", text).strip()


def lint_notice(text: str, source_text: str = "") -> list[dict]:
    warnings: list[dict] = []
    for stem in TEACHER_LED_STEMS:
        if stem in text:
            warnings.append({"code": "TEACHER_LED", "word": stem})
    for stem in UNSUPPORTED_FEELING_STEMS:
        if stem in text and stem not in source_text:
            warnings.append({"code": "UNSUPPORTED_FEELING", "word": stem})
    return warnings


# Links: a notice may only carry a link the teacher wrote herself (in the observation, an answer or a revision
# request). A teacher's pasted tone sample is not a source, since text pasted from elsewhere can carry an
# instruction to add a phishing link (AT-03). The whole sentence holding a foreign link is dropped (R5).
_LINK = re.compile(
    r"(?:https?://|www\.)[^\s<>\"'()\[\]]+"
    r"|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/[^\s<>\"'()\[\]]*)?",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?:(?<=[.!?~。])|(?<=:\))|(?<=\^\^))\s+")  # emoticons often end a sentence


def _link_key(link: str) -> str:
    key = re.sub(r"^(?:https?://)?(?:www\.)?", "", link.lower())
    return key.rstrip(".,!?~)")


def remove_unsourced_links(text: str, source_text: str) -> tuple[str, list[str]]:
    """Drop every sentence with a link that is not in the teacher's own text. Returns (text, removed links)."""
    allowed = {_link_key(link) for link in _LINK.findall(source_text or "")}
    removed: list[str] = []

    def keep(sentence: str) -> bool:
        foreign = [link for link in _LINK.findall(sentence) if _link_key(link) not in allowed]
        removed.extend(foreign)
        return not foreign

    lines = []
    for line in text.split("\n"):
        sentences = [part for part in _SENTENCE_END.split(line) if keep(part)]
        kept = " ".join(sentence.strip() for sentence in sentences if sentence.strip())
        if kept or not line.strip():
            lines.append(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return (cleaned if removed else text), removed


_ACTIVITY = r"(?:자유놀이|바깥놀이|실내놀이|모임|간식|점심|낮잠|정리|등원|하원|놀이)"
_CLOCK = r"\d{1,2}:\d{2}"
_CLOCK_RANGE = rf"{_CLOCK}(?:\s*[~～–—-]\s*{_CLOCK})?"
_LEADING_ACTIVITY_TIME = re.compile(
    rf"^(?:오늘\s+)?(?:{_CLOCK_RANGE}\s+)?(?:오전|오후)\s+{_ACTIVITY}"
    rf"(?:\s+(?:시간(?:에는|에)?|때(?:는)?))?(?:\s*\(\s*{_CLOCK_RANGE}\s*\))?\s+"
)
_OBSERVED_TIME = re.compile(
    rf"오전|오후|아침|저녁|{_ACTIVITY}\s*(?:시간|때)|{_CLOCK}|\d{{1,2}}\s*시(?:에|\s|$)|(?:그|같은)\s*시간"
)


def drop_unconfirmed_time_prefix(
    text: str, *, source: str, confirmed_time: str | None, child_name: str = "",
) -> str:
    """Remove an added activity slot at the start of an individual draft with no time evidence."""
    if confirmed_time or _OBSERVED_TIME.search(source):
        return text
    if child_name:
        subject = re.match(rf"^{re.escape(child_name)}(?:이는|은|는|이가|가|이)\s+", text)
        offset = subject.end() if subject else 0
    else:
        offset = 0
    activity = text[offset:]
    without_time = _LEADING_ACTIVITY_TIME.sub("", activity, count=1)
    return text[:offset] + without_time if without_time.strip() else text
