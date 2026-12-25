"""DE/EN detection without a dependency: counts common words that exist in only one language."""

import re


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Left out on purpose because both languages use them: was, die, war, in, an, am, so, will, man, also.
_DE_WORDS = _words(
    "der das den dem des und oder aber nicht kein keine ist sind wird werden wurde wurden hat haben "
    "ein eine einen einem einer mit von vom für auf aus bei beim zu zum zur nach über unter vor im ins "
    "ich wir ihr sie es unser unsere sich wie wer wo wann warum welche welcher welches welchen soll "
    "sollen muss müssen kann können möchte möchten auch nur noch schon sehr oft mehr zwischen durch "
    "gegen ohne wenn dass weil als bis pro alle diese dieser dieses heute gibt fehlen fehlt"
)
_EN_WORDS = _words(
    "the and or but not is are were be been has have had a of to for with from by on at into "
    "we you they our your their its it this that these those which who what when where why how should "
    "must can could would may only very often more between through without if because as than per "
    "all there does do no any each"
)


def detect_language(text: str) -> str:
    """Return "de" or "en". Umlauts are a hint, not a proof: English texts contain names like Müller."""
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de = sum(w in _DE_WORDS or any(ch in "äöüß" for ch in w) for w in words)
    en = sum(w in _EN_WORDS for w in words)
    if de == en:  # e.g. bare key words: German endings and compounds decide
        return "de" if any(re.search(r"(ung|ungen|keit|heit|lich|ieren|iert)$", w) for w in words) else "en"
    return "de" if de > en else "en"
