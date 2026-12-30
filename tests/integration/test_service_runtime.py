"""Service-level integration tests with the real engine (outputs redirected into tmp_path)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import config
from app.core.audio import decode_audio
from app.core.engine import TinyAsrEngine
from app.services.transcriber import AUTO_CODE, TranscriptionService

pytestmark = pytest.mark.integration


def _sample(manifest: dict, language: str) -> dict:
    return next(s for s in manifest["samples"] if s["language"] == language)


def test_transcribe_file_auto_saves_sidecar(
    engine: TinyAsrEngine, samples_manifest: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "OUTPUTS", tmp_path)
    service = TranscriptionService(engine)
    entry = _sample(samples_manifest, "en")
    result = service.transcribe_file(config.SAMPLES / entry["file"], language=AUTO_CODE)
    assert result["ok"] is True
    assert result["language"] == "en"
    assert result["language_requested"] == AUTO_CODE
    assert result["lid"]["language"] == "en"
    assert result["lid"]["probability"] > 0.5
    assert "communication channels" in result["text"]
    assert result["speedup"] and result["speedup"] > 1
    saved = Path(result["saved"])
    assert saved.is_relative_to(tmp_path)
    assert saved.exists() and saved.with_suffix(".txt").exists()
    record = json.loads(saved.read_text(encoding="utf-8"))
    assert record["text"] == result["text"]
    assert record["language"] == "en"
    assert Path(record["audio_source"]).name == Path(entry["file"]).name
    assert record["stats"]["rtf"] == result["rtf"]
    assert record["stats"]["beam"] == config.DEFAULT_BEAM
    assert record["model_revision"] == config.HF_REVISION
    assert saved.with_suffix(".txt").read_text(encoding="utf-8") == result["text"] + "\n"


def test_transcribe_file_forced_language_and_beam_one(
    engine: TinyAsrEngine, samples_manifest: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "OUTPUTS", tmp_path)
    service = TranscriptionService(engine)
    entry = _sample(samples_manifest, "ta")
    result = service.transcribe_file(config.SAMPLES / entry["file"], language="ta", beam=1)
    assert result["ok"] is True
    assert result["language"] == "ta"
    assert result["language_label"] == "Tamil (ta)"
    assert result["lid"] is None
    assert result["beam"] == 1
    assert len(result["words"]) >= 8
    for token in ("அழைக்கப்படுகிறது", "சிவப்பு", "குறிகாட்டியை"):
        assert token in result["text"]


def test_corrupt_and_missing_audio_return_friendly_errors(engine: TinyAsrEngine, tmp_path: Path) -> None:
    service = TranscriptionService(engine)
    bad = tmp_path / "not_audio.wav"
    bad.write_bytes(b"definitely not a wav file" * 30)
    result = service.transcribe_file(bad, language="en")
    assert result["ok"] is False
    assert "could not decode audio" in result["error"]
    missing = service.transcribe_file(tmp_path / "nope.wav", language="en")
    assert missing["ok"] is False
    assert "not found" in missing["error"]


def test_engine_close_and_reopen_is_safe(samples_manifest: dict) -> None:
    entry = _sample(samples_manifest, "en")
    audio = decode_audio(config.SAMPLES / entry["file"])
    with TinyAsrEngine(threads=2) as local:
        res = local.transcribe(audio, "en", beam=1)
        assert res.words
    # Using a fresh engine after closing is the normal path; also verify a new instance loads cleanly.
    with TinyAsrEngine(threads=2) as local2:
        res2 = local2.transcribe(audio, "en", beam=1)
        assert "communication channels" in res2.text.lower()
