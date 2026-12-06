from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from .normalize import CONFUSABLES

# Verhoeff dihedral D5 multiplication and permutation tables (for Aadhaar checksums).
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)", re.ASCII)
_AADHAAR_RE = re.compile(r"(?<!\d)[2-9](?:[ -]?\d){11}(?!\d)", re.ASCII)
_PAN_RE = re.compile(r"(?<![a-z0-9])[a-z]{3}[pchfatbljg][a-z]\d{4}[a-z](?![a-z0-9])", re.ASCII)
_MOBILE_RE = re.compile(r"(?<![a-z0-9+])(?:\+?91[ -]?|0)?[6-9](?:[ -]?\d){9}(?![a-z0-9])", re.ASCII)
_ANY_DIGIT_RE = re.compile(r"\d", re.ASCII)
_SAFE_FIELD_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}", re.ASCII)
_LONG_DIGIT_RUN_RE = re.compile(r"(?<!\d)(?:\d[ .-]?){8,}\d(?!\d)", re.ASCII)


@dataclass(frozen=True)
class PIIMatch:
    kind: str
    start: int
    end: int
    raw: str


def _to_ascii_decimal_digits(value: str) -> str | None:
    """Convert Unicode decimal digits to ASCII '0'..'9', returning None on non-decimal chars."""
    if not value:
        return None
    out: list[str] = []
    for ch in value:
        if "0" <= ch <= "9":
            out.append(ch)
        else:
            dec = unicodedata.decimal(ch, None)
            if dec is None:
                return None
            out.append(chr(48 + dec))
    return "".join(out)


def is_valid_luhn(digits: str) -> bool:
    ascii_digits = _to_ascii_decimal_digits(digits)
    if not ascii_digits:
        return False
    total = 0
    parity = len(ascii_digits) % 2
    for idx, ch in enumerate(ascii_digits):
        d = ord(ch) - 48
        if idx % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def is_valid_verhoeff(digits: str) -> bool:
    ascii_digits = _to_ascii_decimal_digits(digits)
    if not ascii_digits:
        return False
    c = 0
    for idx, ch in enumerate(reversed(ascii_digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[idx % 8][ord(ch) - 48]]
    return c == 0


def _digits_only(value: str) -> str:
    out: list[str] = []
    for ch in value:
        if "0" <= ch <= "9":
            out.append(ch)
        else:
            dec = unicodedata.decimal(ch, None)
            if dec is not None:
                out.append(chr(48 + dec))
    return "".join(out)


def is_valid_pan(value: str) -> bool:
    return bool(_PAN_RE.fullmatch(value.casefold()))


def mask(value: str) -> str:
    """Keep only the last 4 characters, replacing earlier non-separator chars with '*'."""
    if len(value) <= 4:
        return "*" * len(value)
    prefix = "".join(ch if ch in (" ", "-", ".") else "*" for ch in value[:-4])
    return prefix + value[-4:]


def _normalize_with_spans(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Normalize text while mapping each normalized character to its [start, end) in original text."""
    norm_chars: list[str] = []
    spans: list[tuple[int, int]] = []
    in_space = True

    for orig_idx, ch in enumerate(text):
        if not ch.isascii():
            dec = unicodedata.decimal(ch, None)
            if dec is not None:
                norm_chars.append(chr(48 + dec))
                spans.append((orig_idx, orig_idx + 1))
                in_space = False
                continue
            if unicodedata.numeric(ch, None) is not None:
                # Non-decimal numeric characters (e.g. superscripts, fractions, Roman numerals)
                # must not be NFKC-expanded into ASCII decimal digits for PII validation.
                norm_chars.append(ch)
                spans.append((orig_idx, orig_idx + 1))
                in_space = False
                continue

        nfkc = unicodedata.normalize("NFKC", ch)
        for sub in nfkc:
            if unicodedata.category(sub) == "Cf":
                continue
            dec = unicodedata.decimal(sub, None)
            if dec is not None:
                norm_chars.append(chr(48 + dec))
                spans.append((orig_idx, orig_idx + 1))
                in_space = False
                continue
            mapped = CONFUSABLES.get(sub, sub).casefold()
            for out_ch in mapped:
                if out_ch.isspace():
                    if not in_space and norm_chars:
                        norm_chars.append(" ")
                        spans.append((orig_idx, orig_idx + 1))
                        in_space = True
                    elif in_space and spans and norm_chars[-1] == " ":
                        prev_start, _ = spans[-1]
                        spans[-1] = (prev_start, orig_idx + 1)
                else:
                    norm_chars.append(out_ch)
                    spans.append((orig_idx, orig_idx + 1))
                    in_space = False

    if norm_chars and norm_chars[-1] == " ":
        norm_chars.pop()
        spans.pop()

    return "".join(norm_chars), spans


def _overlaps(a_start: int, a_end: int, occupied: list[tuple[int, int]]) -> bool:
    return any(a_start < b_end and a_end > b_start for b_start, b_end in occupied)


def detect_pii(text: str) -> list[PIIMatch]:
    """Detect validated PII spans (Card, Aadhaar, PAN, Indian mobile) via normalized text."""
    if not text:
        return []
    if text.isascii():
        if not _ANY_DIGIT_RE.search(text):
            return []
        if "  " not in text and "\t" not in text and "\n" not in text and "\r" not in text:
            norm_text = text.lower()
            spans = None
        else:
            norm_text, spans = _normalize_with_spans(text)
    else:
        norm_text, spans = _normalize_with_spans(text)
        if not _ANY_DIGIT_RE.search(norm_text):
            return []

    matches: list[PIIMatch] = []
    occupied_norm: list[tuple[int, int]] = []

    def add_match(kind: str, n_start: int, n_end: int) -> None:
        if _overlaps(n_start, n_end, occupied_norm):
            return
        occupied_norm.append((n_start, n_end))
        if spans is None:
            o_start, o_end = n_start, n_end
        else:
            o_start = spans[n_start][0]
            o_end = spans[n_end - 1][1]
        matches.append(PIIMatch(kind=kind, start=o_start, end=o_end, raw=text[o_start:o_end]))

    for m in _CARD_RE.finditer(norm_text):
        digits = _digits_only(m.group(0))
        if 13 <= len(digits) <= 19 and is_valid_luhn(digits):
            add_match("card", m.start(), m.end())

    for m in _AADHAAR_RE.finditer(norm_text):
        digits = _digits_only(m.group(0))
        if len(digits) == 12 and digits[0] in "23456789" and is_valid_verhoeff(digits):
            add_match("aadhaar", m.start(), m.end())

    for m in _PAN_RE.finditer(norm_text):
        add_match("pan", m.start(), m.end())

    for m in _MOBILE_RE.finditer(norm_text):
        add_match("indian_mobile", m.start(), m.end())

    matches.sort(key=lambda item: item.start)
    return matches


def redact_text(text: str) -> str:
    """Replace every detected PII span in text with its masked representation."""
    matches = detect_pii(text)
    if not matches:
        return text
    out: list[str] = []
    cursor = 0
    for m in matches:
        if m.start < cursor:
            continue
        out.append(text[cursor:m.start])
        out.append(mask(text[m.start:m.end]))
        cursor = m.end
    out.append(text[cursor:])
    return "".join(out)


def sanitize_error_loc(loc: tuple | list) -> list[str]:
    """Sanitize validation error location paths, masking all components below 'metadata'."""
    out: list[str] = []
    below_metadata = False
    for part in loc:
        if below_metadata:
            out.append("<key>")
            continue
        text = str(part)
        if text == "metadata":
            out.append(text)
            below_metadata = True
        else:
            out.append(redact_text(text))
    return out


def safe_field_name(name: str) -> str:
    """Return redacted name for safe identifier-like field names, else '<field>'."""
    if _SAFE_FIELD_NAME_RE.fullmatch(name):
        return redact_text(name)
    return "<field>"


def safe_id(call_id: str | None) -> str | None:
    """Redact PII and 9+ digit runs from a call identifier at output/logging boundaries."""
    if call_id is None:
        return None
    redacted = redact_text(call_id)
    return _LONG_DIGIT_RUN_RE.sub(lambda m: mask(m.group(0)), redacted)


def call_id_ref(call_id: str | None) -> str | None:
    """Return a stable 12-hex-char SHA-256 reference for a raw call_id."""
    if call_id is None:
        return None
    return hashlib.sha256(call_id.encode("utf-8")).hexdigest()[:12]
