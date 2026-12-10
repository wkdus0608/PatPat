"""Remove roster identifiers at the external model boundary for typed observations."""
import json
import re
import secrets
import unicodedata
from collections import defaultdict

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
TRANSPORT = rf"⟦C:({UUID})⟧"
CONTACT = r"(?i:[\w.+-]+@[\w.-]+\.[a-z]{2,})|(?<!\d)(?:\+82[ -]?)?0?1[016789][ -]?\d{3,4}[ -]?\d{4}(?!\d)"
# R23: the model sees only an alias (C02), so the particle after it ignores the real name's final consonant.
# Read the particle (and a leading '이' the model may add), then rewrite it for the word that replaces the alias.
_AFTER_SUFFIX = r"랑|라고|에게|한테|처럼|보다|까지|부터|가|은|는|을|를|과|와|의|도|만|에|께"
RESULT_NAME = re.compile(
    rf"(?<![a-z0-9_])(C\d{{2,}})(?![a-z0-9_])(이(?={_AFTER_SUFFIX}))?(이랑|이라고|이|{_AFTER_SUFFIX})?",
    re.IGNORECASE,
)
# The review prompt shows each child as 'I07 (C09)', and the model sometimes writes the id alias in a sentence
# ('I01이 귤을 …'). The group is the id alias; a copied '(C09)' label after it is part of the same mention.
ID_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_])(I\d{2,})(?![A-Za-z0-9_])(?:\s*\(C\d{2,}\))?")
# Only a particle that is wrong for the word changes; a right one stays as written ('도윤은', '도윤이 울었다'), so a
# quote the model copied from the teacher's memo still matches the memo.
_AFTER_VOWEL = {"이": "가", "은": "는", "을": "를", "과": "와", "이랑": "랑", "이라고": "라고"}
_AFTER_CONSONANT = {"가": "이가", "는": "이는", "를": "이를", "와": "이와", "랑": "이랑", "라고": "이라고"}


def has_final_consonant(word: str) -> bool:
    last = word[-1:]
    return "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 != 0


def attach_particle(word: str, suffix: str | None, particle: str | None) -> str:
    """Fix the particle written after an alias for `word`: a name ending in a consonant takes '이' before a
    vowel-form particle (notice guide: '도윤가' → '도윤이가'); any other word drops '이' and takes the vowel form."""
    if not particle:
        return ""
    if has_final_consonant(word):
        return "이" + particle if suffix else _AFTER_CONSONANT.get(particle, particle)
    return _AFTER_VOWEL.get(particle, particle)


# R29: a question about one child must name that child. The model often writes '이 아이가', '아이가' or, after the alias
# is restored, '<이름> 아이가'. The server knows the name, so these are rewritten here with the right particle.
_CHILD_NOUN = r"(?:아이|아동|영아|유아)"
_CHILD_PARTICLE = r"이랑|에게|한테|이|가|은|는|을|를|의|도|와|과|만|랑"
_WITH_CONSONANT = {"이": "이가", "가": "이가", "은": "이는", "는": "이는", "을": "이를", "를": "이를", "와": "이와", "과": "이와",
                   "랑": "이랑", "이랑": "이랑", "에게": "이에게", "한테": "이한테", "의": "이의", "도": "이도", "만": "이만"}
_WITHOUT_CONSONANT = {"이": "가", "가": "가", "은": "는", "는": "는", "을": "를", "를": "를", "과": "와", "이랑": "랑"}


def refer_by_name(text: str, child_id: str, name: str) -> str:
    """'이 아이가' / '아이가' / '<이름> 아이가' (or the name token) → the child's name with the particle that fits it."""
    name = unicodedata.normalize("NFC", name.strip())
    if not name:
        return text
    named = rf"(?:⟦C:{re.escape(child_id)}⟧|{re.escape(name)})\s*{_CHILD_NOUN}"
    generic = rf"(?<![가-힣])(?<!다른\s)(?<!다른)(?:(?:이|그|해당|저)\s*)?{_CHILD_NOUN}"
    pattern = re.compile(rf"(?:{named}|{generic})(?P<particle>{_CHILD_PARTICLE})?(?![가-힣])")

    def replace(match: re.Match) -> str:
        particle = match["particle"]
        if not particle:
            return name
        table = _WITH_CONSONANT if has_final_consonant(name) else _WITHOUT_CONSONANT
        return name + table.get(particle, particle)

    return pattern.sub(replace, unicodedata.normalize("NFC", text))


PEER_PARTICLES = {"을": "를", "은": "는", "과": "와"}
_RESTORED_NAME = re.compile(TRANSPORT + r"(이(?=[를은는가와랑의도만에께라\s.,!?]|$))?([을은과])?")


def mask_transport_peers(text: str, subject: str, replacement: str) -> str:
    return _RESTORED_NAME.sub(
        lambda match: match[0] if subject and match[0].startswith(subject)
        else replacement + PEER_PARTICLES.get(match[3], ""), text,
    )


def is_protected(session: dict) -> bool:
    return bool(json.loads(session["snapshot"] or "{}").get("protect_text"))


class TextPrivacy:
    def __init__(self, roster: list[tuple[str, str]], teacher_name: str, visible_child: str | None):
        ids = [child_id for child_id, _ in roster]
        secrets.SystemRandom().shuffle(ids)
        self.names = {child_id: f"C{index:02d}" for index, child_id in enumerate(ids, 1)}
        self.results = {
            alias: f"⟦C:{child_id}⟧"
            for child_id, alias in self.names.items()
            if visible_child is None or child_id == visible_child
        }
        self.peer_aliases = set(self.names.values()) - self.results.keys()
        self.result_names: dict[str, str] = {}
        people: dict[str, list[str]] = defaultdict(list)
        for child_id, name in roster:
            name = unicodedata.normalize("NFC", name.strip())
            if self.names[child_id] in self.results:
                self.result_names[self.names[child_id]] = name
            if name:
                people[name].append(child_id)
                if re.fullmatch(r"[가-힣]{3}", name):
                    people[name[1:]].append(child_id)
        self.replacements = {
            name: self.names[ids[0]] if len(ids) == 1 else "아동"
            for name, ids in people.items()
        }
        if teacher_name.strip():
            self.replacements[unicodedata.normalize("NFC", teacher_name.strip())] = "교사"
        names = "|".join(re.escape(name) for name in sorted(self.replacements, key=len, reverse=True))
        self.pattern = re.compile(f"{TRANSPORT}|(?P<id>{UUID})|(?P<contact>{CONTACT})" + (f"|{names}" if names else ""))
        self.ids: dict[str, str] = {}

    def encode(self, value):
        if isinstance(value, str):
            return self.pattern.sub(self._replace, unicodedata.normalize("NFC", value))
        if isinstance(value, list):
            return [self.encode(item) for item in value]
        if isinstance(value, dict):
            return {self.encode(key) if re.fullmatch(UUID, key) else key: self.encode(item) for key, item in value.items()}
        return value

    def _replace(self, match: re.Match) -> str:
        if match[1]:
            return self.names.get(match[1], "아동")
        if identifier := match["id"]:
            return self.ids.setdefault(identifier, f"I{len(self.ids) + 1:02d}")
        if match["contact"]:
            return "[연락처 생략]"
        return self.replacements[match[0]]

    def decode(self, value):
        return self._decode(value, {alias: original for original, alias in self.ids.items()})

    def _decode(self, value, identifiers: dict[str, str]):
        if isinstance(value, str):
            if value in identifiers:
                return identifiers[value]
            # A child's id alias inside a sentence becomes that child's name alias, so it is restored like one.
            value = ID_IN_TEXT.sub(lambda match: self.names.get(identifiers.get(match[1]), match[0]), value)
            return RESULT_NAME.sub(self._restore_name, value)
        if isinstance(value, list):
            return [self._decode(item, identifiers) for item in value]
        if isinstance(value, dict):
            return {self._decode(key, identifiers): self._decode(item, identifiers) for key, item in value.items()}
        return value

    def _restore_name(self, match: re.Match) -> str:
        alias, suffix, particle = match.groups()
        alias = alias.upper()
        if token := self.results.get(alias):
            return token + attach_particle(self.result_names.get(alias, ""), suffix, particle)
        word = "또래" if alias in self.peer_aliases else "아이"
        return word + attach_particle(word, suffix, particle)
