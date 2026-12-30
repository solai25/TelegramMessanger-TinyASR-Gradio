"""Integration tests against the real DLL and downloaded models (skipped when runtime is missing)."""

from __future__ import annotations

import numpy as np
import pytest

from app import config
from app.core.audio import decode_audio
from app.core.engine import TinyAsrEngine, TinyAsrError, words_to_text
from app.core.metrics import normalize_text

pytestmark = pytest.mark.integration


def _sample(manifest: dict, language: str, index: int = 0) -> dict:
    return [s for s in manifest["samples"] if s["language"] == language][index]


def test_api_version_and_pack_languages(engine: TinyAsrEngine) -> None:
    assert engine.native.version() == 10
    assert set(engine.pack_languages("en-ru-uk")) == {"en", "ru", "uk"}
    assert set(engine.pack_languages("ta-te-kn-ml")) == {"ta", "te", "kn", "ml"}
    assert engine.missing_runtime() == []
    assert set(engine.available_languages()) == {"en", "ru", "uk", "ta", "te", "kn", "ml"}


def test_unpacked_models_are_inside_project() -> None:
    for name in ("en-ru-uk.tzf", "ta-te-kn-ml.tzf", "silero_vad.onnx", "tinylid.bin", "tinypar.tpar"):
        path = config.UNPACKED / name
        assert path.exists() and path.stat().st_size > 0
        assert path.resolve().is_relative_to(config.ROOT)
        assert path.stat().st_size < 200_000_000  # int4 packs unpack to roughly 40-55 MB


def test_transcribe_english_clip(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "en")
    audio = decode_audio(config.SAMPLES / entry["file"])
    result = engine.transcribe(audio, "en", beam=4)
    norm = normalize_text(result.text)
    assert "communication channels" in norm
    assert "lag behind" in norm
    assert "25 to 30 year" in norm
    assert result.text[0].isupper()
    assert result.text.rstrip().endswith(".")
    assert result.language == "en"
    assert result.pack_id == "en-ru-uk"
    assert result.beam == 4
    assert result.threads == 4
    assert result.duration_s == pytest.approx(entry["duration_s"], abs=0.2)
    assert 0.0 < result.rtf < 0.5  # measured ~0.01 on the dev machine; generous bound for slow CI
    assert len(result.words) > 10
    assert all(w.end >= w.start for w in result.words)
    assert words_to_text(result.words) == result.text


def test_transcribe_tamil_clip(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "ta")
    audio = decode_audio(config.SAMPLES / entry["file"])
    result = engine.transcribe(audio, "ta", beam=4)
    norm = normalize_text(result.text)
    for token in ("அழைக்கப்படுகிறது", "சிவப்பு", "குறிகாட்டியை"):
        assert token in norm
    assert result.language == "ta"
    assert result.pack_id == "ta-te-kn-ml"
    assert result.duration_s == pytest.approx(entry["duration_s"], abs=0.2)
    assert 0.0 < result.rtf < 1.0  # measured ~0.025
    assert len(result.words) >= 8
    assert all(w.end >= w.start for w in result.words)
    assert words_to_text(result.words) == result.text


@pytest.mark.parametrize("language", ["en", "ta"])
def test_detect_language_matches_clip(engine: TinyAsrEngine, samples_manifest: dict, language: str) -> None:
    entry = _sample(samples_manifest, language)
    audio = decode_audio(config.SAMPLES / entry["file"])
    det = engine.detect_language(audio)
    assert det.language == language
    assert det.probability > 0.5
    assert det.candidates == "en,ta"
    assert det.top and det.top[0][0] == language
    probs = [p for _, p in det.top]
    assert probs == sorted(probs, reverse=True)


def test_predict_languages_full_distribution(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "ta")
    audio = decode_audio(config.SAMPLES / entry["file"])
    top = engine.predict_languages(audio, top_k=3)
    assert len(top) == 3
    assert top[0][0] == "ta"
    assert all(0.0 <= p <= 1.0 for _, p in top)
    # Without the VAD speech filter the prediction still runs.
    raw = engine.predict_languages(audio, top_k=2, speech_only=False)
    assert len(raw) == 2


def test_silence_has_no_language_and_empty_transcript(engine: TinyAsrEngine) -> None:
    silence = np.zeros(config.SAMPLE_RATE * 2, dtype=np.float32)
    det = engine.detect_language(silence)
    assert det.language is None
    assert det.probability == 0.0
    result = engine.transcribe(silence, "en", beam=1)
    assert result.text == ""
    assert result.words == []


def test_unsupported_language_and_bad_audio_rejected(engine: TinyAsrEngine) -> None:
    audio = np.zeros(config.SAMPLE_RATE, dtype=np.float32)
    with pytest.raises(TinyAsrError, match="unsupported or missing language"):
        engine.transcribe(audio, "xx")
    with pytest.raises(TinyAsrError, match="unsupported or missing language"):
        engine.transcribe(audio, "")
    with pytest.raises(TinyAsrError, match="mono"):
        engine.transcribe(np.zeros((2, 100), dtype=np.float32), "en")
    with pytest.raises(TinyAsrError, match="empty"):
        engine.transcribe(np.zeros(0, dtype=np.float32), "en")


def test_non_positive_beam_falls_back_to_default(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "en")
    audio = decode_audio(config.SAMPLES / entry["file"])
    result = engine.transcribe(audio, "en", beam=0)
    assert result.beam == config.DEFAULT_BEAM
    assert "communication channels" in normalize_text(result.text)


def test_beam_one_greedy_works(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "ta")
    audio = decode_audio(config.SAMPLES / entry["file"])
    result = engine.transcribe(audio, "ta", beam=1)
    assert result.beam == 1
    assert len(result.words) >= 8
    assert 0.0 < result.rtf < 1.0


def test_beam_is_clamped_and_garbage_beams_fall_back(engine: TinyAsrEngine, samples_manifest: dict) -> None:
    # Hardening for the Gradio API: an arbitrary caller must not be able to request a huge beam.
    entry = _sample(samples_manifest, "en")
    audio = decode_audio(config.SAMPLES / entry["file"])
    clamped = engine.transcribe(audio, "en", beam=10_000)
    assert clamped.beam == config.MAX_BEAM
    bad = engine.transcribe(audio, "en", beam="not-a-number")  # type: ignore[arg-type]
    assert bad.beam == config.DEFAULT_BEAM
    negative = engine.transcribe(audio, "en", beam=-3)
    assert negative.beam == config.DEFAULT_BEAM
