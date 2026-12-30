"""WER / CER with light Unicode-aware normalization (English + Tamil friendly).

Normalization keeps letters, digits and combining marks (essential for Tamil and other Indic
scripts, where vowel signs are separate code points), lowercases text, and treats punctuation /
symbols as separators. Doing it by Unicode category avoids the classic bug where ``\\w`` or
``\\W`` silently deletes Tamil vowel signs and breaks every word.
"""

from __future__ import annotations

import re
import unicodedata

_SPACE_RE = re.compile(r"\s+", flags=re.UNICODE)


def normalize_text(text: str, *, keep_spaces: bool = True) -> str:
    """Lowercase, drop punctuation/symbols, and collapse whitespace.

    ``keep_spaces=False`` is used for CER (character error rate ignores word gaps).
    Combining marks (Unicode category M*) are preserved in both modes.
    """
    text = unicodedata.normalize("NFC", text or "").lower()
    out: list[str] = []
    for ch in text:
        category = unicodedata.category(ch)
        if category[0] in ("L", "M", "N"):
            out.append(ch)
        elif keep_spaces and (category[0] == "Z" or ch.isspace() or category[0] in ("P", "S", "C")):
            out.append(" ")
    joined = "".join(out)
    if keep_spaces:
        return _SPACE_RE.sub(" ", joined).strip()
    return _SPACE_RE.sub("", joined)


def tokenize_words(text: str) -> list[str]:
    norm = normalize_text(text, keep_spaces=True)
    return norm.split() if norm else []


def tokenize_chars(text: str) -> list[str]:
    return list(normalize_text(text, keep_spaces=False))


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    """Levenshtein distance with O(min(n, m)) memory."""
    if len(ref) < len(hyp):
        ref, hyp = hyp, ref
    if not hyp:
        return len(ref)
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        current = [i]
        for j, h in enumerate(hyp, start=1):
            cost = 0 if r == h else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1]


def _rate(ref: list[str], hyp: list[str]) -> dict[str, float | int]:
    n_ref = len(ref)
    errors = edit_distance(ref, hyp)
    if n_ref == 0:
        return {"errors": errors, "ref_units": 0, "rate": 0.0 if errors == 0 else 1.0}
    return {"errors": errors, "ref_units": n_ref, "rate": errors / n_ref}


def wer(reference: str, hypothesis: str) -> float:
    return float(_rate(tokenize_words(reference), tokenize_words(hypothesis))["rate"])


def cer(reference: str, hypothesis: str) -> float:
    return float(_rate(tokenize_chars(reference), tokenize_chars(hypothesis))["rate"])


def score(reference: str, hypothesis: str) -> dict[str, float | int]:
    w = _rate(tokenize_words(reference), tokenize_words(hypothesis))
    c = _rate(tokenize_chars(reference), tokenize_chars(hypothesis))
    return {
        "wer": w["rate"],
        "wer_errors": w["errors"],
        "wer_ref_words": w["ref_units"],
        "cer": c["rate"],
        "cer_errors": c["errors"],
        "cer_ref_chars": c["ref_units"],
    }
