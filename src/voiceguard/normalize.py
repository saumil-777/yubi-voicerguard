from __future__ import annotations

import unicodedata

# Explicit homoglyph/confusable mapping for Cyrillic and Greek lookalikes of Latin letters.
# Source: curated subset of Unicode UTS #39 confusables focusing on common Cyrillic/Greek
# script-spoofing characters in English/Hinglish text. Does not cover every Unicode script
# (e.g., Mathematical Alphanumeric Symbols outside NFKC or Cherokee/Armenian lookalikes).
CONFUSABLES: dict[str, str] = {
    # Cyrillic lowercase
    "\u0430": "a",  # а
    "\u0435": "e",  # е
    "\u043e": "o",  # о
    "\u0440": "p",  # р
    "\u0441": "c",  # с
    "\u0443": "y",  # у
    "\u0445": "x",  # х
    "\u0456": "i",  # і
    "\u0458": "j",  # ј
    "\u0455": "s",  # ѕ
    "\u0501": "d",  # ԁ
    "\u04cf": "l",  # ӏ
    "\u04bb": "h",  # һ
    "\u051b": "q",  # ԛ
    "\u051d": "w",  # ԝ
    # Cyrillic uppercase
    "\u0410": "A",  # А
    "\u0412": "B",  # В
    "\u0415": "E",  # Е
    "\u041a": "K",  # К
    "\u041c": "M",  # М
    "\u041d": "H",  # Н
    "\u041e": "O",  # О
    "\u0420": "P",  # Р
    "\u0421": "C",  # С
    "\u0422": "T",  # Т
    "\u0423": "Y",  # У
    "\u0425": "X",  # Х
    "\u0406": "I",  # І
    "\u0408": "J",  # Ј
    "\u0405": "S",  # Ѕ
    "\u04c0": "I",  # Ӏ
    # Greek uppercase
    "\u0391": "A",  # Α
    "\u0392": "B",  # Β
    "\u0395": "E",  # Ε
    "\u0396": "Z",  # Ζ
    "\u0397": "H",  # Η
    "\u0399": "I",  # Ι
    "\u039a": "K",  # Κ
    "\u039c": "M",  # Μ
    "\u039d": "N",  # Ν
    "\u039f": "O",  # Ο
    "\u03a1": "P",  # Ρ
    "\u03a4": "T",  # Τ
    "\u03a5": "Y",  # Υ
    "\u03a7": "X",  # Χ
    # Greek lowercase
    "\u03b1": "a",  # α
    "\u03b5": "e",  # ε
    "\u03b9": "i",  # ι
    "\u03ba": "k",  # κ
    "\u03bd": "v",  # ν
    "\u03bf": "o",  # ο
    "\u03c1": "p",  # ρ
    "\u03c5": "y",  # υ
    "\u03c7": "x",  # χ
    # Curly / fullwidth / modifier apostrophes -> ASCII apostrophe
    "\u2019": "'",  # ’
    "\u2018": "'",  # ‘
    "\u02bc": "'",  # ʼ
    "\uff07": "'",  # ＇
}

_CONFUSABLES_TABLE = str.maketrans(CONFUSABLES)


def normalize(text: str) -> str:
    """Canonicalize text for deterministic, obfuscation-resistant policy matching.

    Pipeline: NFKC -> strip Unicode Cf format chars -> fold explicit confusables ->
    casefold -> collapse whitespace. Idempotent and never mutates the input.
    """
    if text.isascii():
        return " ".join(text.lower().split())

    normalized = unicodedata.normalize("NFKC", text)
    if any(unicodedata.category(ch) == "Cf" for ch in normalized):
        normalized = "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")
    normalized = normalized.translate(_CONFUSABLES_TABLE)
    normalized = normalized.casefold()
    return " ".join(normalized.split())
