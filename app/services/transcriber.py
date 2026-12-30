"""Transcription service: language catalog, auto language ID, transcription, saved outputs."""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from app import config
from app.core.audio import AudioError, decode_audio
from app.core.engine import CATALOG, LANG_TO_PACK, TinyAsrEngine, TinyAsrError

log = logging.getLogger(__name__)

AUTO_CODE = "auto"


class TranscriptionService:
    def __init__(self, engine: TinyAsrEngine | None = None):
        self._engine = engine
        self._engine_lock = threading.Lock()

    @property
    def engine(self) -> TinyAsrEngine:
        with self._engine_lock:
            if self._engine is None:
                self._engine = TinyAsrEngine()
            return self._engine

    # ------------------------------------------------------------------ metadata
    @staticmethod
    def available_language_codes() -> list[str]:
        order = ["en", "ta", "ru", "uk", "te", "kn", "ml"]
        return [code for code in order if code in LANG_TO_PACK]

    @classmethod
    def language_label(cls, code: str | None) -> str:
        if not code:
            return "unknown"
        return config.LANGUAGE_LABELS.get(code, code)

    def language_choices(self) -> list[tuple[str, str]]:
        """(label, code) pairs for a Gradio dropdown. Auto-detect first."""
        choices = [("Auto-detect (tinylid, en/ta)", AUTO_CODE)]
        choices += [(self.language_label(code), code) for code in self.available_language_codes()]
        return choices

    def status(self) -> dict:
        try:
            missing = self.engine.missing_runtime()
        except TinyAsrError as exc:
            return {"ready": False, "missing": [str(exc)]}
        return {"ready": not missing, "missing": missing}

    def warmup(self) -> None:
        self.engine.warmup()

    # ------------------------------------------------------------------ transcription
    def transcribe_file(
        self, audio_path: str | Path, language: str = AUTO_CODE, beam: int = config.DEFAULT_BEAM, save: bool = True
    ) -> dict:
        source = str(audio_path) if audio_path is not None else None
        try:
            audio = decode_audio(audio_path)
        except AudioError as exc:
            return {"ok": False, "error": str(exc), "audio": Path(source).name if source else None}
        return self.transcribe_audio(audio, language=language, beam=beam, source_path=source, save=save)

    def transcribe_audio(
        self,
        audio: np.ndarray,
        language: str = AUTO_CODE,
        beam: int = config.DEFAULT_BEAM,
        source_path: str | None = None,
        save: bool = True,
    ) -> dict:
        started = time.perf_counter()
        requested = (language or AUTO_CODE).strip()
        lid_info: dict | None = None
        try:
            eng = self.engine
            if requested == AUTO_CODE:
                det = eng.detect_language(audio)
                lid_info = det.to_dict()
                if det.language is None:
                    return {
                        "ok": False,
                        "error": "No speech detected (or the language is neither English nor Tamil).",
                        "lid": lid_info,
                        "language_requested": requested,
                        "audio": Path(source_path).name if source_path else None,
                    }
                code = det.language
            else:
                code = requested.lower()
            result = eng.transcribe(audio, code, beam=beam)
        except TinyAsrError as exc:
            log.warning("transcription failed: %s", exc)
            return {
                "ok": False,
                "error": str(exc),
                "lid": lid_info,
                "language_requested": requested,
                "audio": Path(source_path).name if source_path else None,
            }

        payload = {
            "ok": True,
            "error": None,
            "text": result.text,
            "language": result.language,
            "language_label": self.language_label(result.language),
            "language_requested": requested,
            "lid": lid_info,
            "words": [w.to_dict() for w in result.words],
            "duration_s": round(result.duration_s, 3),
            "elapsed_s": round(result.elapsed_s, 4),
            "wall_s": round(time.perf_counter() - started, 4),
            "rtf": round(result.rtf, 5),
            "speedup": round(1.0 / result.rtf, 1) if result.rtf > 0 else None,
            "beam": result.beam,
            "threads": result.threads,
            "pack_id": result.pack_id,
            "audio": Path(source_path).name if source_path else None,
            "model_revision": config.HF_REVISION,
            "library_api_version": 10,
        }
        if save:
            payload["saved"] = str(self.save_result(payload, source_path))
        return payload

    @staticmethod
    def save_result(payload: dict, source_path: str | None = None) -> Path:
        now = datetime.now()
        day_dir = config.OUTPUTS / "transcripts" / now.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        stamp = now.strftime("%Y%m%d-%H%M%S")
        seed = secrets.token_hex(3)
        base = f"{stamp}_{payload.get('language') or 'unknown'}_{seed}"
        record = {
            "created_local": now.isoformat(timespec="seconds"),
            "audio_source": source_path,
            "language": payload.get("language"),
            "language_requested": payload.get("language_requested"),
            "lid": payload.get("lid"),
            "text": payload.get("text"),
            "words": payload.get("words"),
            "stats": {
                "duration_s": payload.get("duration_s"),
                "elapsed_s": payload.get("elapsed_s"),
                "rtf": payload.get("rtf"),
                "speedup": payload.get("speedup"),
                "beam": payload.get("beam"),
                "threads": payload.get("threads"),
            },
            "pack_id": payload.get("pack_id"),
            "model_revision": payload.get("model_revision"),
            "library_api_version": payload.get("library_api_version"),
        }
        json_path = day_dir / f"{base}.json"
        txt_path = day_dir / f"{base}.txt"
        json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        txt_path.write_text((payload.get("text") or "") + "\n", encoding="utf-8")
        return json_path


__all__ = ["AUTO_CODE", "CATALOG", "TranscriptionService"]
