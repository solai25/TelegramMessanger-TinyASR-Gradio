from __future__ import annotations

from app.core.engine import (
    CATALOG,
    LANG_TO_PACK,
    DetectResult,
    Word,
    _word_from_dict,
    words_to_text,
)


def test_words_to_text_plain_spacing() -> None:
    words = [Word("Hello", 0.0, 0.4), Word("world", 0.5, 0.9)]
    assert words_to_text(words) == "Hello world"


def test_words_to_text_join_and_newlines_match_upstream() -> None:
    # Same rule as vendor/tinyasr/web/index.html spans(): a space is added before every word
    # except the first, unless the word has join=True; "\n" / "\n\n" are emitted literally.
    words = [
        Word("Hello", 0.0, 0.5),
        Word(",", 0.5, 0.5, join=True),
        Word("world", 0.6, 0.9),
        Word("\n", 1.0, 1.0),
        Word("Next", 1.1, 1.5),
        Word("para", 1.6, 1.8, join=True),
    ]
    assert words_to_text(words) == "Hello, world\n Nextpara"


def test_words_to_text_empty_and_whitespace_only() -> None:
    assert words_to_text([]) == ""
    assert words_to_text([Word("  ", 0.0, 0.1)]) == ""


def test_word_roundtrip() -> None:
    w = Word("hi", 0.1, 0.25, join=True)
    d = w.to_dict()
    assert d == {"text": "hi", "start": 0.1, "end": 0.25, "join": True}
    assert _word_from_dict(d) == w
    plain = Word("hi", 0.12, 0.34)
    assert plain.to_dict() == {"text": "hi", "start": 0.12, "end": 0.34}
    assert _word_from_dict({"text": "x"}) == Word("x", 0.0, 0.0, False)


def test_catalog_matches_language_map() -> None:
    expected = {
        "en": "en-ru-uk",
        "ru": "en-ru-uk",
        "uk": "en-ru-uk",
        "ta": "ta-te-kn-ml",
        "te": "ta-te-kn-ml",
        "kn": "ta-te-kn-ml",
        "ml": "ta-te-kn-ml",
    }
    assert expected == LANG_TO_PACK
    for pack_id, info in CATALOG.items():
        assert info.pack_id == pack_id
        assert info.filename == f"{pack_id}.tzf"
        assert all(LANG_TO_PACK[lang] == pack_id for lang in info.languages)


def test_detect_result_to_dict() -> None:
    res = DetectResult("ta", 0.98765, "en,ta", [("ta", 0.98765), ("en", 0.01235)])
    data = res.to_dict()
    assert data["language"] == "ta"
    assert data["probability"] == 0.9877
    assert data["top"][0] == {"language": "ta", "probability": 0.9877}
    empty = DetectResult(None, 0.0, "en,ta")
    assert empty.to_dict()["top"] == []


def test_detect_result_top_default_is_none_but_to_dict_safe() -> None:
    res = DetectResult("en", 0.5, "en,ta")
    assert res.top is None
    assert res.to_dict()["top"] == []


def test_default_beam_constant() -> None:
    from app import config

    assert config.DEFAULT_BEAM == 4
