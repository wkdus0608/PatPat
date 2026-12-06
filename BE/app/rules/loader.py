"""Load the rule markdown files as one fixed block for the AI system prompt.

The files are read once at startup and joined in a fixed order, so the resulting
text is byte-identical across calls (a prerequisite for prompt caching) and its
hash identifies exactly which rules produced a draft.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

RULE_FILES: tuple[str, ...] = (
    "common/trend.md",
    "common/StandardCurriculum.md",
    "common/sensitive.md",
    "common/questioning.md",
    "notice/guide.md",
    "notice/incident.md",
    "notice/default_tone.md",
    "observation/guide.md",
    "observation/examples.md",
    "observation/area_guide.md",
    "observation/area_examples.md",
)

# R22 (user decision): a notice tells parents what happened that day and has nothing to do with the curriculum;
# an observation journal follows the 5 curriculum areas in a plain record style. Each call gets only its own rules.
NOTICE_RULES: tuple[str, ...] = (
    "common/trend.md",
    "common/sensitive.md",
    "common/questioning.md",
    "notice/guide.md",
    "notice/incident.md",
    "notice/default_tone.md",
)
# The date-based record and the weekly journal keep the old observation rules (observation/guide.md, examples.md).
JOURNAL_RULES: tuple[str, ...] = (
    "common/trend.md",
    "common/StandardCurriculum.md",
    "common/sensitive.md",
    "observation/guide.md",
    "observation/examples.md",
)
# 2026-12-07 (user): where an old rule and the current rule conflict, the current one is right; the old text is kept but
# unlinked. The quarterly area journal and the notice therefore stop sharing the old observation rules: the area journal
# has its own two files, and the notice never gets the curriculum, the areas or the observation files.
AREA_JOURNAL_RULES: tuple[str, ...] = (
    "common/trend.md",
    "common/StandardCurriculum.md",
    "common/sensitive.md",
    "observation/area_guide.md",
    "observation/area_examples.md",
)


AREAS: tuple[str, ...] = ("신체운동·건강", "의사소통", "사회관계", "예술경험", "자연탐구")


class RulesError(RuntimeError):
    """A rule file is missing, empty, or malformed; the server must not run without them."""


@dataclass(frozen=True)
class RulesBundle:
    files: dict[str, str]
    text: str  # every rule file; rules_hash identifies this whole set
    rules_hash: str

    def text_for(self, names: tuple[str, ...]) -> str:
        """The same block format as `text`, limited to the given files (still byte-identical across calls)."""
        return _join(self.files, names)


def _join(files: dict[str, str], names: tuple[str, ...]) -> str:
    return "\n\n".join(f"=== 규칙 파일: {name} ===\n{files[name]}" for name in names)


def load_rules(root: str | Path) -> RulesBundle:
    base = Path(root)
    problems: list[str] = []
    files: dict[str, str] = {}
    for name in RULE_FILES:
        path = base / name
        if not path.is_file():
            problems.append(f"{name}: 파일이 없습니다.")
            continue
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            problems.append(f"{name}: 비어 있습니다.")
            continue
        if not text.lstrip().startswith("# "):
            problems.append(f"{name}: 첫 줄이 '# 제목'이 아닙니다.")
            continue
        files[name] = text.replace("\r\n", "\n").strip() + "\n"
    if problems:
        raise RulesError("규칙 파일 점검 실패: " + "; ".join(problems))
    body = _join(files, RULE_FILES)
    return RulesBundle(files=files, text=body, rules_hash=sha256(body.encode("utf-8")).hexdigest()[:16])


def age_band_from_label(label: str | None) -> str | None:
    """Map a teacher-entered class age ('만 2세', '1세반', '0~1세') to a curriculum band."""
    if not label:
        return None
    match = re.search(r"\d+", label)
    if not match:
        return None
    age = int(match.group())
    if age in (0, 1):
        return "0-1세"
    if age == 2:
        return "2세"
    if 3 <= age <= 5:
        return "3-5세"
    return None


def age_band_from_months(months: list[int]) -> str | None:
    """The curriculum band of a class from its children's ages in months (2026-12-04: the first setup asks each child's
    age in months, not the class age). The middle child decides, so one younger or older child does not move the band."""
    if not months:
        return None
    middle = sorted(months)[len(months) // 2]
    if middle < 24:
        return "0-1세"
    if middle < 36:
        return "2세"
    return "3-5세" if middle < 72 else None


def child_term(band: str | None) -> str:
    """영아(0~2세) / 유아(3~5세); 영유아 when the class age is unknown."""
    if band == "3-5세":
        return "유아"
    if band in ("0-1세", "2세"):
        return "영아"
    return "영유아"
