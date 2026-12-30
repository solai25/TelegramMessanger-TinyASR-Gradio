"""TinyASR engine: model unpacking, file transcription, spoken language ID.

One language per recognition (library rule). Spoken LID (tinylid) picks the language first.
Models are local files only; this module never touches the network.
"""

from __future__ import annotations

import ctypes
import gzip
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app import config
from app.core.ffi import ERR_LEN, NativeLib, TinyAsrError, _err_text, _u8_ptr

log = logging.getLogger(__name__)

PUSH_CHUNK_SAMPLES = 80_000  # 5 s at 16 kHz, same chunking the upstream web demo uses
MAX_WORDS = 200_000


@dataclass(frozen=True)
class PackInfo:
    pack_id: str
    filename: str
    languages: tuple[str, ...]
    title: str
    archive_mb: float


CATALOG: dict[str, PackInfo] = {
    "en-ru-uk": PackInfo("en-ru-uk", "en-ru-uk.tzf", ("en", "ru", "uk"), "English, Russian, Ukrainian", 33.4),
    "ta-te-kn-ml": PackInfo(
        "ta-te-kn-ml", "ta-te-kn-ml.tzf", ("ta", "te", "kn", "ml"), "Tamil, Telugu, Kannada, Malayalam", 38.75
    ),
}
LANG_TO_PACK: dict[str, str] = {lang: pid for pid, p in CATALOG.items() for lang in p.languages}


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    join: bool = False

    def to_dict(self) -> dict:
        d = {"text": self.text, "start": round(self.start, 2), "end": round(self.end, 2)}
        if self.join:
            d["join"] = True
        return d


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    words: list[Word]
    language: str
    duration_s: float
    elapsed_s: float
    rtf: float
    beam: int
    threads: int
    pack_id: str


@dataclass(frozen=True)
class DetectResult:
    language: str | None
    probability: float
    candidates: str
    top: list[tuple[str, float]] = None  # type: ignore[assignment]

    def to_dict(self) -> dict:
        return {
            "language": self.language,
            "probability": round(self.probability, 4),
            "candidates": self.candidates,
            "top": [{"language": lang, "probability": round(p, 4)} for lang, p in (self.top or [])],
        }


def words_to_text(words: list[Word]) -> str:
    """Join words the way the upstream web demo does: space unless ``join`` (or explicit newline)."""
    parts: list[str] = []
    for i, w in enumerate(words):
        if w.text in ("\n", "\n\n"):
            parts.append(w.text)
            continue
        if i and not w.join:
            parts.append(" ")
        parts.append(w.text)
    return "".join(parts).strip()


def _word_from_dict(d: dict) -> Word:
    return Word(
        text=str(d.get("text", "")),
        start=float(d.get("start", 0.0)),
        end=float(d.get("end", 0.0)),
        join=bool(d.get("join", False)),
    )


def _check_audio(audio: np.ndarray) -> np.ndarray:
    arr = np.asarray(audio)
    if arr.ndim != 1:
        raise TinyAsrError("audio must be a mono 1-D array")
    if arr.size == 0:
        raise TinyAsrError("audio is empty")
    if arr.size > config.MAX_AUDIO_SECONDS * config.SAMPLE_RATE:
        raise TinyAsrError(f"audio is longer than {config.MAX_AUDIO_SECONDS // 60} minutes")
    arr = np.ascontiguousarray(arr, dtype=np.float32)
    if not np.isfinite(arr).all():
        arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    return arr


class TinyAsrEngine:
    """Owns native model handles. Thread-safe for concurrent transcriptions of loaded packs."""

    def __init__(self, threads: int | None = None, use_para: bool = True):
        self.threads = int(threads or config.DEFAULT_THREADS)
        self.use_para = use_para
        self._native: NativeLib | None = None
        self._models: dict[str, int] = {}
        self._langs: dict[str, tuple[str, ...]] = {}
        self._lid: int | None = None
        self._lid_n = 0
        self._lid_langs: list[str] = []
        self._vad_bytes: bytes | None = None
        self._lock = threading.RLock()
        self._para_warned = False

    # ------------------------------------------------------------------ native / files
    @property
    def native(self) -> NativeLib:
        with self._lock:
            if self._native is None:
                self._native = NativeLib(config.NATIVE_DLL)
                ver = self._native.version()
                if ver != 10:
                    raise TinyAsrError(f"unexpected tinyasr API version {ver} (expected 10); rebuild the DLL")
                log.info("loaded native library %s (API v%d)", config.NATIVE_DLL, ver)
            return self._native

    @staticmethod
    def archive_path(filename: str) -> Path:
        return config.HF_REPO_DIR / "models" / f"{filename}.gz"

    def missing_runtime(self) -> list[str]:
        """Human-readable list of missing local artifacts (empty when ready)."""
        missing: list[str] = []
        if not config.NATIVE_DLL.exists():
            missing.append(f"native DLL {config.NATIVE_DLL} (run setup.bat)")
        names = [*config.PACK_FILES.values(), *config.MODEL_FILES.values()]
        for name in names:
            if not self.archive_path(name).exists():
                missing.append(f"{self.archive_path(name)} (run scripts/download_model.py)")
        return missing

    def model_file(self, filename: str) -> Path:
        """Return path to the uncompressed runtime file, unpacking from models/*.gz once into cache/unpacked."""
        dst = config.UNPACKED / filename
        if dst.exists() and dst.stat().st_size > 0:
            return dst
        gz = self.archive_path(filename)
        if not gz.exists():
            raise TinyAsrError(
                f"model file missing: {gz}. Run scripts/download_model.py (download_model.bat) once while online."
            )
        with self._lock:
            if dst.exists() and dst.stat().st_size > 0:
                return dst
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f"{dst.name}.{os.getpid()}.tmp")
            t0 = time.perf_counter()
            try:
                with gzip.open(gz, "rb") as src, tmp.open("wb") as out:
                    while chunk := src.read(4 << 20):
                        out.write(chunk)
                tmp.replace(dst)
            finally:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
            log.info(
                "unpacked %s -> %s (%.1f MB, %.2fs)",
                gz.name,
                dst.name,
                dst.stat().st_size / 1e6,
                time.perf_counter() - t0,
            )
        return dst

    # ------------------------------------------------------------------ packs
    def load_pack(self, pack_id: str, threads: int | None = None) -> int:
        """Load (and cache) one recognizer pack + shared Silero VAD. Returns the models handle."""
        if pack_id not in CATALOG:
            raise TinyAsrError(f"unknown model pack: {pack_id!r}")
        with self._lock:
            if pack_id in self._models:
                return self._models[pack_id]
            info = CATALOG[pack_id]
            tzf = self.model_file(info.filename)
            vad = self.model_file("silero_vad.onnx")
            native = self.native
            err = ctypes.create_string_buffer(ERR_LEN)
            handle = native.lib.tinyasr_load_file(str(tzf).encode("utf-8"), str(vad).encode("utf-8"), err, ERR_LEN)
            if not handle:
                raise TinyAsrError(f"tinyasr_load_file failed for {info.filename}: {_err_text(err)}")
            native.lib.tinyasr_set_threads(handle, int(threads or self.threads))
            if self.use_para:
                para = self.model_file("tinypar.tpar")
                perr = ctypes.create_string_buffer(ERR_LEN)
                ok = native.lib.tinyasr_set_para_file(handle, str(para).encode("utf-8"), perr, ERR_LEN)
                if not ok:
                    log.warning("tinypar not loaded (%s); continuing without paragraphing", _err_text(perr))
            count = int(native.lib.tinyasr_lang_count(handle))
            langs = tuple(native.lib.tinyasr_lang(handle, i).decode("utf-8") for i in range(count))
            if not langs:
                native.lib.tinyasr_free(handle)
                raise TinyAsrError(f"model {info.filename} reported no languages")
            missing = [lang for lang in info.languages if lang not in langs]
            if missing:
                log.warning("pack %s: expected languages %s, model reports %s", pack_id, missing, langs)
            self._models[pack_id] = int(handle)
            self._langs[pack_id] = langs
            log.info("loaded pack %s: languages=%s threads=%d", pack_id, langs, self.threads)
            return self._models[pack_id]

    def pack_languages(self, pack_id: str) -> tuple[str, ...]:
        self.load_pack(pack_id)
        return self._langs[pack_id]

    def available_languages(self) -> dict[str, str]:
        """Language code -> pack id for packs whose files exist locally."""
        result: dict[str, str] = {}
        for pid, info in CATALOG.items():
            if self.archive_path(info.filename).exists():
                for lang in info.languages:
                    result[lang] = pid
        return result

    def warmup(self) -> None:
        for pid, info in CATALOG.items():
            if all(self.archive_path(n).exists() for n in (info.filename, "silero_vad.onnx")):
                self.load_pack(pid)

    # ------------------------------------------------------------------ transcription
    def transcribe(self, audio: np.ndarray, language: str, beam: int = config.DEFAULT_BEAM) -> TranscriptionResult:
        """Transcribe 16 kHz mono float32 audio in exactly one language."""
        arr = _check_audio(audio)
        lang = (language or "").strip().lower()
        if lang not in LANG_TO_PACK:
            raise TinyAsrError(
                f"unsupported or missing language {language!r}; available: {', '.join(sorted(LANG_TO_PACK))}"
            )
        try:
            beam_int = int(beam)
        except (TypeError, ValueError):
            beam_int = config.DEFAULT_BEAM
        if beam_int <= 0:
            beam_int = config.DEFAULT_BEAM
        beam = min(beam_int, config.MAX_BEAM)
        pack_id = LANG_TO_PACK[lang]
        handle = self.load_pack(pack_id)
        native = self.native
        err = ctypes.create_string_buffer(ERR_LEN)
        session = native.lib.tinyasr_file_new(handle, lang.encode("utf-8"), beam, err, ERR_LEN)
        if not session:
            raise TinyAsrError(f"tinyasr_file_new failed: {_err_text(err)}")
        words: list[Word] = []
        try:
            started = time.perf_counter()
            model_lang_ptr = native.lib.tinyasr_file_lang(session)
            model_lang = model_lang_ptr.decode("utf-8") if model_lang_ptr else lang
            for off in range(0, arr.size, PUSH_CHUNK_SAMPLES):
                chunk = arr[off : off + PUSH_CHUNK_SAMPLES]
                native.lib.tinyasr_file_push(session, chunk.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), chunk.size)
                self._drain(session, native, words)
            native.lib.tinyasr_file_finish(session)
            self._drain(session, native, words)
            elapsed = time.perf_counter() - started
        finally:
            native.lib.tinyasr_file_free(session)
        duration = arr.size / config.SAMPLE_RATE
        return TranscriptionResult(
            text=words_to_text(words),
            words=words,
            language=model_lang,
            duration_s=duration,
            elapsed_s=elapsed,
            rtf=(elapsed / duration) if duration > 0 else 0.0,
            beam=beam,
            threads=self.threads,
            pack_id=pack_id,
        )

    @staticmethod
    def _drain(session: int, native: NativeLib, words: list[Word]) -> None:
        while True:
            raw = native.lib.tinyasr_file_next(session)
            if not raw:
                break
            for item in json.loads(raw.decode("utf-8")):
                words.append(_word_from_dict(item))
                if len(words) > MAX_WORDS:
                    raise TinyAsrError("transcript exceeded the word safety limit")

    # ------------------------------------------------------------------ spoken language ID
    def _ensure_lid(self) -> None:
        if self._lid is not None:
            return
        with self._lock:
            if self._lid is not None:
                return
            native = self.native
            data = self.model_file("tinylid.bin").read_bytes()
            buf = _u8_ptr(data)
            handle = native.lib.tinylid_load(ctypes.cast(buf, ctypes.c_void_p), len(data))
            if not handle:
                raise TinyAsrError("tinylid_load failed: invalid tinylid.bin")
            native.lib.tinylid_set_threads(handle, self.threads)
            if self._vad_bytes is None:
                self._vad_bytes = self.model_file("silero_vad.onnx").read_bytes()
            vad_buf = _u8_ptr(self._vad_bytes)
            if native.lib.tinylid_set_vad(handle, ctypes.cast(vad_buf, ctypes.c_void_p), len(self._vad_bytes)) != 0:
                log.warning("tinylid_set_vad failed; language ID will hear non-speech too")
            self._lid_n = int(native.lib.tinylid_num_languages(handle))
            self._lid_langs = [native.lib.tinylid_language(handle, i).decode("utf-8") for i in range(self._lid_n)]
            self._lid = int(handle)
            log.info("loaded tinylid (%d classes, %d threads)", self._lid_n, self.threads)

    def predict_languages(self, audio: np.ndarray, top_k: int = 5, speech_only: bool = True) -> list[tuple[str, float]]:
        """Full spoken-LID distribution (optionally over VAD-detected speech only), sorted desc."""
        arr = _check_audio(audio)
        self._ensure_lid()
        native = self.native
        lid = self._lid
        if lid is None:
            raise TinyAsrError("language ID model is not loaded")
        audio_ptr = arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        sample: np.ndarray = arr
        if speech_only:
            speech_buf = np.empty(arr.size, dtype=np.float32)
            n_speech = int(
                native.lib.tinylid_speech(
                    lid, audio_ptr, arr.size, speech_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
                )
            )
            if n_speech > 0:
                sample = np.ascontiguousarray(speech_buf[:n_speech])
            else:
                log.info("tinylid_speech found no speech; predicting on raw audio")
        probs = np.zeros(self._lid_n, dtype=np.float32)
        rc = native.lib.tinylid_predict(
            lid,
            sample.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            sample.size,
            config.SAMPLE_RATE,
            0,
            probs.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        )
        if rc != 0:
            raise TinyAsrError("tinylid_predict failed")
        pairs = sorted(zip(self._lid_langs, probs.tolist(), strict=True), key=lambda kv: -kv[1])
        return [(lang, float(p)) for lang, p in pairs[:top_k]]

    def detect_language(
        self, audio: np.ndarray, candidates: str = config.AUTO_DETECT_CANDIDATES, with_top: bool = True
    ) -> DetectResult:
        """Pick the spoken language among ``candidates`` (comma-separated) using tinylid + Silero VAD."""
        arr = _check_audio(audio)
        self._ensure_lid()
        native = self.native
        lid = self._lid
        if lid is None:
            raise TinyAsrError("language ID model is not loaded")
        lang_out = ctypes.create_string_buffer(32)
        prob = ctypes.c_float(0.0)
        rc = native.lib.tinylid_detect(
            lid,
            arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            arr.size,
            candidates.encode("utf-8"),
            lang_out,
            len(lang_out),
            ctypes.byref(prob),
        )
        top: list[tuple[str, float]] = []
        if with_top:
            try:
                top = self.predict_languages(arr, top_k=5)
            except TinyAsrError:
                log.warning("tinylid_predict failed while computing top languages", exc_info=True)
        if rc == 1:
            return DetectResult(lang_out.value.decode("utf-8"), float(prob.value), candidates, top)
        if rc == 0:
            return DetectResult(None, 0.0, candidates, top)
        raise TinyAsrError("tinylid_detect failed (invalid arguments)")

    def close(self) -> None:
        with self._lock:
            native = self._native
            if native is not None:
                for handle in self._models.values():
                    native.lib.tinyasr_free(handle)
                if self._lid is not None:
                    native.lib.tinylid_free(self._lid)
            self._models.clear()
            self._langs.clear()
            self._lid = None
            self._lid_n = 0
            self._lid_langs = []

    def __enter__(self) -> TinyAsrEngine:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
