"""What was said, however a speech recogniser writes it: the letters alone, and every
number as digits. It writes "um 7 Uhr" for "um sieben Uhr" and "am 3. Mai" for "am
dritten Mai", and a clip that was read rightly must not get lost over that."""

import re

_ONES = ("", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun",
         "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn",
         "achtzehn", "neunzehn")
_TENS = ("zwanzig", "dreissig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig",
         "neunzig")
_HUNDREDS = {"hundert": 1, "einhundert": 1, "tausend": 10, "eintausend": 10,
             "zweitausend": 20, "neunzehnhundert": 19,
             **{f"{_ONES[n]}hundert": n for n in range(2, 10)}}
_ORDINALS = {1: "erste", 3: "dritte", 7: "siebte", 8: "achte"}


def _word(n: int) -> str:
    """`n` from 0 to 99 as it ends a number: "" for 0, "ein" for 1."""
    if n < 20:
        return _ONES[n]
    one = _ONES[n % 10]
    return (f"{one}und" if one else "") + _TENS[n // 10 - 2]


_NUMBERS = {
    "null": 0, "eins": 1, **{_word(n): n for n in range(2, 100)},
    **{name + ("eins" if n == 1 else _word(n)): hundreds * 100 + n
       for name, hundreds in _HUNDREDS.items() for n in range(100)},
    # The days of a month, with every ending: "am dritten Mai".
    **{_ORDINALS.get(n, _word(n) + ("te" if n < 20 else "ste")) + ending: n
       for n in range(1, 32) for ending in ("", "n", "r", "s", "m")},
}
_WRITTEN = (
    (re.compile(r"(\d{1,2})[:.](\d\d) ?uhr\b"), lambda m: f"{m[1]} uhr {int(m[2]) or ''}"),
    (re.compile(r"(\d+),(\d\d) ?(?:€|euro\b)"), lambda m: f"{m[1]} euro {int(m[2]) or ''}"),
    (re.compile(r"€"), lambda _: "euro"),
    (re.compile(r"%"), lambda _: "prozent"),
    (re.compile(r"\bein(?= uhr\b)"), lambda _: "1"),
    (re.compile(r"[a-zäöü]+"), lambda m: str(_NUMBERS.get(m[0], m[0]))),
)


def letters(text: str) -> str:
    text = " ".join(text.lower().replace("ß", "ss").split())
    for pattern, plain in _WRITTEN:
        text = pattern.sub(plain, text)
    return re.sub(r"[\W_]+", "", text)
