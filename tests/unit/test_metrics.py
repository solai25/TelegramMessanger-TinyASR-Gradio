from __future__ import annotations

from app.core.metrics import cer, edit_distance, normalize_text, score, tokenize_chars, tokenize_words, wer


def test_edit_distance_basic() -> None:
    assert edit_distance(list("kitten"), list("sitting")) == 3
    assert edit_distance([], ["a", "b"]) == 2
    assert edit_distance(["a", "b"], []) == 2
    assert edit_distance(["a", "b"], ["a", "b"]) == 0


def test_normalize_strips_punctuation_and_case() -> None:
    assert normalize_text("However, due to the slow channels!") == "however due to the slow channels"
    assert normalize_text("  multiple   spaces\tand\nnewlines ") == "multiple spaces and newlines"


def test_wer_english_punctuation_insensitive() -> None:
    ref = "However, due to the slow communication channels, styles in the west could lag behind by 25 to 30 year."
    hyp = "However, due to the slow communication channels. Styles in the West could lag behind by 25 to 30 years."
    # year -> years is 1 word error out of 19 reference words
    assert round(wer(ref, hyp), 4) == round(1 / 19, 4)


def test_tamil_vowel_signs_are_not_stripped() -> None:
    # Regression: an earlier ASCII-style \W regex deleted Tamil combining vowel signs (category M),
    # turning "இது" into "இத" and corrupting WER/CER. Marks must survive normalization.
    text = "இது வேதியியல் என அழைக்கப்படுகிறது"
    assert normalize_text(text) == text
    assert tokenize_words(text) == ["இது", "வேதியியல்", "என", "அழைக்கப்படுகிறது"]
    assert "ு" in tokenize_chars(text)
    assert normalize_text("இது, வேதியியல்!") == "இது வேதியியல்"
    assert normalize_text("உருவாக்கலாம்.'") == "உருவாக்கலாம்"


def test_tamil_word_and_char_error_rates() -> None:
    ref = "இது வேதியியல் என அழைக்கப்படுகிறது"
    hyp = "இது வேதியியல் என அழைக்கப்படுகிறது"
    assert wer(ref, hyp) == 0.0
    assert cer(ref, hyp) == 0.0
    hyp2 = "இது வேதியியல் என அழைக்கப்படுகிறது!"
    assert wer(ref, hyp2) == 0.0  # punctuation only
    hyp3 = "இது வேதியியல் என்று அழைக்கப்படுகிறது"
    result = score(ref, hyp3)
    assert 0 < result["wer"] <= 1.0
    assert 0 < result["cer"] < 0.5


def test_tokenizers() -> None:
    assert tokenize_words("Hello, world!") == ["hello", "world"]
    assert tokenize_chars("ab c!") == ["a", "b", "c"]
    assert wer("", "extra words") == 1.0
    assert cer("", "") == 0.0
