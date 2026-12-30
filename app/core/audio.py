"""Audio helpers: decode any input file to 16 kHz mono float32 via project-local ffmpeg."""

from __future__ import annotations

import logging
import os
import subprocess
import wave
from pathlib import Path

import numpy as np

from app import config

log = logging.getLogger(__name__)


class AudioError(RuntimeError):
    """Raised when audio cannot be read or decoded."""


def ffmpeg_path() -> Path:
    # Only the project-local binary is used: no PATH lookup, so a hijacked system ffmpeg cannot run.
    if config.FFMPEG_EXE.exists():
        return config.FFMPEG_EXE
    raise AudioError("ffmpeg not found: expected tools/ffmpeg/bin/ffmpeg.exe (run setup.bat)")


def validate_audio_file(path: str | Path) -> Path:
    p = Path(path)
    if not p.is_file():
        raise AudioError(f"audio file not found: {p}")
    size = p.stat().st_size
    if size == 0:
        raise AudioError("audio file is empty")
    if size > config.MAX_UPLOAD_BYTES:
        raise AudioError(f"audio file too large ({size / 1e6:.1f} MB > {config.MAX_UPLOAD_BYTES / 1e6:.0f} MB)")
    return p


def decode_audio(path: str | Path, max_seconds: int = config.MAX_AUDIO_SECONDS) -> np.ndarray:
    """Decode any audio/video container to mono float32 at 16 kHz in [-1, 1]."""
    src = validate_audio_file(path)
    exe = ffmpeg_path()
    # "file,pipe" protocol whitelist: local files + stdout only. This stops playlist/streaming
    # formats (HLS, concat, ...) inside an uploaded file from making native ffmpeg open remote
    # URLs, which the Python socket guard cannot see.
    cmd = [
        str(exe),
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(src),
        "-vn",
        "-sn",
        "-dn",
        "-t",
        str(int(max_seconds)),
        "-ac",
        "1",
        "-ar",
        str(config.SAMPLE_RATE),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    kwargs: dict = {"capture_output": True, "timeout": 900, "check": False}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, **kwargs)  # noqa: S603 - fixed argv, no shell
    except subprocess.TimeoutExpired as exc:
        raise AudioError("ffmpeg timed out while decoding audio") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        msg = detail[-1] if detail else f"ffmpeg exit code {proc.returncode}"
        raise AudioError(f"could not decode audio: {msg[:300]}")
    audio = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32, copy=True)
    if audio.size == 0:
        raise AudioError("decoded audio is empty")
    np.nan_to_num(audio, copy=False, nan=0.0, posinf=1.0, neginf=-1.0)
    np.clip(audio, -1.0, 1.0, out=audio)
    log.info("decoded %s -> %.2fs (%d samples)", src.name, audio.size / config.SAMPLE_RATE, audio.size)
    return audio


def write_wav(path: str | Path, audio: np.ndarray, sample_rate: int = config.SAMPLE_RATE) -> Path:
    """Write mono 16-bit PCM WAV (utility for tests/outputs)."""
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype("<i2")
    with wave.open(str(dst), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16.tobytes())
    return dst
