"""Keep other children's names out of a child's prompt and notice.

A notice must never name another child ("친구" is used instead), and the prompt for
one child must not carry another child's name or record.
"""
import re
from collections.abc import Iterable

# A name is masked only as a word of its own: nothing glued in front ("목소리" keeps "소리"), and after it only the
# 이-suffix, a particle, a space, punctuation or the end ("소리치고", "보라색", "큰 소리로" keep the word).
# A bare name (no particle after it) is a name only where a name can stand: at the start of the text, a sentence or a
# line, after a mark such as "," "·" or a quote, or after a word ending in a particle ("유준이는 소리 옆에서"). After a
# word that modifies it ("악기 소리 탐색", "큰 소리") it is the ordinary word and stays (R18, EV-80: the team chose the
# ordinary word over R14's "always mask").
_BEFORE = r"(?<![0-9A-Za-z가-힣])"
_PARTICLE = r"(?:하고|한테|에게|라고|처럼|보다|이랑|[이가은는을를와과랑의도만에께야아])"
_BOUNDARY = r"(?:[^가-힣]|$)"  # anything that is not Hangul ends the word: space, punctuation, "·", digits
_AFTER_I = rf"(?=(?:하고|한테|에게|라고|처럼|[를은는가와랑의도만에께야네였었])|{_BOUNDARY})"
# Endings of the word before a bare name that make it a name: particles and -에서/-께서.
_NAME_LEAD = re.compile(r"(?:에서|께서|하고|한테|에게|이랑|[이가은는을를와과랑의도만에])$")
_PARTICLE_FIX = (("을", "를"), ("은", "는"), ("과", "와"), ("이야", "야"), ("이랑", "랑"))


def _usable(names: Iterable[str]) -> list[str]:
    # One-letter names cannot be matched safely inside ordinary words.
    unique = {name.strip() for name in names if name and len(name.strip()) >= 2}
    return sorted(unique, key=len, reverse=True)


def mask_names(text: str, names: Iterable[str], replacement: str = "친구", labels: dict[str, str] | None = None) -> str:
    """Replace each name (with its 이-suffix and a following particle) by `replacement`, or by its own label."""
    used = set()
    for name in _usable(names):
        escaped = re.escape(name)
        word = (labels or {}).get(name, replacement)
        used.add(word)
        text = re.sub(_BEFORE + escaped + "이" + _AFTER_I, word, text)
        text = re.sub(_BEFORE + escaped + rf"(?={_PARTICLE})", word, text)
        text = re.sub(_BEFORE + escaped + rf"(?={_BOUNDARY})",
                      lambda match: word if _stands_as_name(match.string, match.start()) else match.group(0), text)
    for word in used:
        for wrong, right in _PARTICLE_FIX:
            text = text.replace(word + wrong, word + right)
    return text


FRIEND_LABELS = ("친구", "다른 친구", "또 다른 친구")


def named_in(text: str, names: Iterable[str]) -> list[str]:
    """The names that stand as a name in `text`, in the order they first appear."""
    found = []
    for name in _usable(names):
        masked = mask_names(text, [name], "\0")
        if "\0" in masked:
            found.append((masked.index("\0"), name))
    return [name for _, name in sorted(found)]


def friend_labels(text: str, names: Iterable[str]) -> dict[str, str] | None:
    """'친구', '다른 친구', '또 다른 친구' for two or more other children in one child's record (R19, EV-51).

    With one word for every child the draft cannot tell who did what ("친구가 발로 차서 … 친구가 도와주었다").
    """
    named = named_in(text, names)
    if len(named) < 2:
        return None
    return {name: FRIEND_LABELS[min(index, len(FRIEND_LABELS) - 1)] for index, name in enumerate(named)}


def _stands_as_name(text: str, start: int) -> bool:
    before = text[:start].rstrip(" \t")
    if not before or not re.match(r"[가-힣]", before[-1]):
        return True  # start of the text or a line, or after punctuation, a quote or a mark
    return bool(_NAME_LEAD.search(before.split()[-1]))


def output_names(names: Iterable[str], sent: str) -> list[str]:
    """Names to mask in the model's answer: all but those it was sent only as an ordinary word.

    What the model was sent was masked already, so a name left in it stands where a name cannot ("악기 소리 탐색").
    The model can only copy that word ("악기 소리를 탐색"), so masking it in the answer would break the word (R18, EV-80).
    `sent` is the request's user text: the system text is the fixed rules, whose ordinary words ("바스락 소리를") are
    not names.
    """
    return [name for name in names if not (name and name in sent and "\0" not in mask_names(sent, [name], "\0"))]


def find_names(text: str, names: Iterable[str]) -> list[str]:
    return [name for name in _usable(names) if name in text]
