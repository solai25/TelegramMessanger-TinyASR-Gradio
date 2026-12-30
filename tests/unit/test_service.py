from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app import config
from app.core.engine import DetectResult, TinyAsrError, TranscriptionResult, Word
from app.services.transcriber import AUTO_CODE, TranscriptionService


class NoSpeechEngine:
    def missing_runtime(self) -> list[str]:
        return []

    def detect_language(self, audio: np.ndarray, candidates: str = "en,ta", with_top: bool = True) -> DetectResult:
        return DetectResult(None, 0.0, candidates, [("uz", 0.15)])

    def transcribe(self, *args: object, **kwargs: object) -> TranscriptionResult:
        raise AssertionError("transcribe must not be called when no language was detected")


class TamilEngine(NoSpeechEngine):
    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def detect_language(self, audio: np.ndarray, candidates: str = "en,ta", with_top: bool = True) -> DetectResult:
        return DetectResult("ta", 0.9123, candidates, [("ta", 0.9123), ("en", 0.0877)])

    def transcribe(self, audio: np.ndarray, language: str, beam: int = 4) -> TranscriptionResult:
        self.calls.append((language, beam))
        return TranscriptionResult(
            text="வணக்கம் உலகம்",
            words=[Word("வணக்கம்", 0.0, 0.4), Word("உலகம்", 0.5, 0.9)],
            language=language,
            duration_s=1.0,
            elapsed_s=0.05,
            rtf=0.05,
            beam=beam,
            threads=4,
            pack_id="ta-te-kn-ml",
        )


class FailingEngine(NoSpeechEngine):
    def __init__(self, missing: list[str] | None = None) -> None:
        self._missing = missing or []

    def missing_runtime(self) -> list[str]:
        return self._missing

    def transcribe(self, audio: np.ndarray, language: str, beam: int = 4) -> TranscriptionResult:
        raise TinyAsrError(f"unsupported or missing language {language!r}")


def test_language_choices_order_and_auto_first() -> None:
    service = TranscriptionService(NoSpeechEngine())  # type: ignore[arg-type]
    choices = service.language_choices()
    assert choices[0][1] == AUTO_CODE
    codes = [code for _, code in choices[1:]]
    assert codes == ["en", "ta", "ru", "uk", "te", "kn", "ml"]
    labels = {code: label for label, code in choices}
    assert labels["en"] == "English (en)"
    assert labels["ta"] == "Tamil (ta)"
    assert service.language_label(None) == "unknown"
    assert service.language_label("xyz") == "xyz"


def test_status_uses_missing_runtime() -> None:
    assert TranscriptionService(NoSpeechEngine()).status() == {"ready": True, "missing": []}  # type: ignore[arg-type]
    ready = TranscriptionService(FailingEngine(["models/x (missing)"]))  # type: ignore[arg-type]
    assert ready.status() == {"ready": False, "missing": ["models/x (missing)"]}


def test_auto_detect_no_speech_returns_error() -> None:
    service = TranscriptionService(NoSpeechEngine())  # type: ignore[arg-type]
    out = service.transcribe_audio(np.zeros(1600, dtype=np.float32), language=AUTO_CODE, save=False)
    assert out["ok"] is False
    assert "No speech detected" in out["error"]
    assert out["lid"]["language"] is None


def test_transcribe_auto_saves_unique_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "OUTPUTS", tmp_path)
    engine = TamilEngine()
    service = TranscriptionService(engine)  # type: ignore[arg-type]
    first = service.transcribe_audio(np.zeros(1600, dtype=np.float32), language=AUTO_CODE, beam=2)
    second = service.transcribe_audio(np.zeros(1600, dtype=np.float32), language=AUTO_CODE, beam=2)
    assert first["ok"] is True and second["ok"] is True
    assert first["language"] == "ta"
    assert first["language_requested"] == AUTO_CODE
    assert first["lid"]["probability"] == 0.9123
    assert engine.calls == [("ta", 2), ("ta", 2)]
    p1, p2 = Path(first["saved"]), Path(second["saved"])
    assert p1 != p2
    assert p1.is_relative_to(tmp_path) and p2.is_relative_to(tmp_path)
    assert p1.exists() and p1.with_suffix(".txt").exists()
    record = json.loads(p1.read_text(encoding="utf-8"))
    assert record["text"] == "வணக்கம் உலகம்"
    assert record["language"] == "ta"
    assert record["lid"]["language"] == "ta"
    assert record["stats"]["beam"] == 2
    assert record["model_revision"] == config.HF_REVISION
    assert record["library_api_version"] == 10
    assert record["words"][0]["text"] == "வணக்கம்"
    assert p1.with_suffix(".txt").read_text(encoding="utf-8") == "வணக்கம் உலகம்\n"


def test_forced_language_skips_lid() -> None:
    engine = TamilEngine()
    service = TranscriptionService(engine)  # type: ignore[arg-type]
    out = service.transcribe_audio(np.zeros(1600, dtype=np.float32), language="TA", beam=4, save=False)
    assert out["ok"] is True
    assert out["language_requested"] == "TA"
    assert out["lid"] is None
    assert engine.calls == [("ta", 4)]
    assert out["speedup"] == 20.0


def test_engine_error_is_returned_not_raised() -> None:
    service = TranscriptionService(FailingEngine())  # type: ignore[arg-type]
    out = service.transcribe_audio(np.zeros(1600, dtype=np.float32), language="xx", save=False)
    assert out["ok"] is False
    assert "unsupported" in out["error"]
    assert out["lid"] is None


def test_missing_file_returns_error() -> None:
    service = TranscriptionService(NoSpeechEngine())  # type: ignore[arg-type]
    out = service.transcribe_file("does/not/exist.wav", language="en")
    assert out["ok"] is False
    assert "not found" in out["error"]
    assert out["audio"] == "exist.wav"


def test_service_reuses_engine_instance() -> None:
    engine = NoSpeechEngine()
    service = TranscriptionService(engine)  # type: ignore[arg-type]
    assert service.engine is engine
    assert service.engine is engine
