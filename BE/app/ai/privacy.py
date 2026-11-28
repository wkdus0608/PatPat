"""Keep other children's names out of a child's prompt and notice.

A notice must never name another child ("친구" is used instead), and the prompt for
one child must not carry another child's name or record.
"""
import re
from collections.abc import Iterable

# A name is masked only as a word of its own: nothing glued in front ("목소리" keeps "소리"), and after it only the
# 이-suffix, a particle, a space, punctuation or the end ("소리치고", "보라색", "큰 소리로" keep the word). A name followed
# by a space cannot be told from an ordinary word by code ("소리 탐색"), so it is still masked: a leaked name is worse
# than an odd word (R14, EV-80).
_BEFORE = r"(?<![0-9A-Za-z가-힣])"
_PARTICLE = r"(?:하고|한테|에게|라고|처럼|보다|이랑|[이가은는을를와과랑의도만에께야아])"
_BOUNDARY = r"(?:[^가-힣]|$)"  # anything that is not Hangul ends the word: space, punctuation, "·", digits
_AFTER_I = rf"(?=(?:하고|한테|에게|라고|처럼|[를은는가와랑의도만에께야네였었])|{_BOUNDARY})"
_AFTER_NAME = rf"(?={_PARTICLE}|{_BOUNDARY})"
_PARTICLE_FIX = (("을", "를"), ("은", "는"), ("과", "와"), ("이야", "야"), ("이랑", "랑"))


def _usable(names: Iterable[str]) -> list[str]:
    # One-letter names cannot be matched safely inside ordinary words.
    unique = {name.strip() for name in names if name and len(name.strip()) >= 2}
    return sorted(unique, key=len, reverse=True)


def mask_names(text: str, names: Iterable[str], replacement: str = "친구") -> str:
    """Replace each name (with its 이-suffix and a following particle) by `replacement`."""
    for name in _usable(names):
        escaped = re.escape(name)
        text = re.sub(_BEFORE + escaped + "이" + _AFTER_I, replacement, text)
        text = re.sub(_BEFORE + escaped + _AFTER_NAME, replacement, text)
    for wrong, right in _PARTICLE_FIX:
        text = text.replace(replacement + wrong, replacement + right)
    return text


def find_names(text: str, names: Iterable[str]) -> list[str]:
    return [name for name in _usable(names) if name in text]
