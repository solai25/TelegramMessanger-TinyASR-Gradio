from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from app import config
from app.core import audio as audio_module
from app.core.audio import AudioError, decode_audio, ffmpeg_path, validate_audio_file, write_wav

pytestmark = pytest.mark.skipif(not config.FFMPEG_EXE.exists(), reason="project-local ffmpeg missing")


def _sine(freq: float, seconds: float, sample_rate: int, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * sample_rate), dtype=np.float64) / sample_rate
    return (amp * np.sin(2 * math.pi * freq * t)).astype(np.float32)


def _raw_wav(path: Path, samples: np.ndarray, sample_rate: int) -> None:
    pcm = np.clip(samples, -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16.tobytes())


def test_ffmpeg_path_is_project_local() -> None:
    assert ffmpeg_path() == config.FFMPEG_EXE
    assert config.FFMPEG_EXE.resolve().is_relative_to(config.ROOT)


def test_write_wav_then_decode_roundtrip(tmp_path: Path) -> None:
    src = _sine(440.0, 0.5, config.SAMPLE_RATE)
    wav = write_wav(tmp_path / "tone.wav", src)
    out = decode_audio(wav)
    assert out.dtype == np.float32
    assert out.ndim == 1
    assert abs(out.size - src.size) <= 32
    assert np.max(np.abs(out)) == pytest.approx(0.5, abs=0.02)
    assert np.isfinite(out).all()


def test_decode_resamples_to_16k(tmp_path: Path) -> None:
    path = tmp_path / "tone44k.wav"
    _raw_wav(path, _sine(1000.0, 1.0, 44_100), 44_100)
    out = decode_audio(path)
    assert out.dtype == np.float32
    assert abs(out.size - 16_000) < 200
    assert float(out.min()) >= -1.0 and float(out.max()) <= 1.0


def test_decode_downmixes_stereo(tmp_path: Path) -> None:
    path = tmp_path / "stereo.wav"
    mono = _sine(300.0, 0.4, 32_000)
    stereo = np.repeat((mono * 32767).astype("<i2")[:, None], 2, axis=1).reshape(-1)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(32_000)
        wav.writeframes(stereo.tobytes())
    out = decode_audio(path)
    assert out.ndim == 1
    assert abs(out.size - 6400) < 200


def test_decode_rejects_missing_empty_and_garbage(tmp_path: Path) -> None:
    with pytest.raises(AudioError, match="not found"):
        decode_audio(tmp_path / "missing.wav")
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    with pytest.raises(AudioError, match="empty"):
        decode_audio(empty)
    garbage = tmp_path / "garbage.wav"
    garbage.write_bytes(b"this is definitely not audio" * 20)
    with pytest.raises(AudioError, match="could not decode"):
        decode_audio(garbage)


def test_validate_audio_file_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "tiny.wav"
    path.write_bytes(b"RIFF" + b"\x00" * 100)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 12)
    with pytest.raises(AudioError, match="too large"):
        validate_audio_file(path)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 4096)
    assert validate_audio_file(path) == path


def test_decode_respects_max_seconds(tmp_path: Path) -> None:
    path = write_wav(tmp_path / "long.wav", _sine(220.0, 3.0, config.SAMPLE_RATE))
    out = decode_audio(path, max_seconds=1)
    assert 15_000 <= out.size <= 16_500


def test_decode_common_compressed_formats(tmp_path: Path) -> None:
    src = write_wav(tmp_path / "tone.wav", _sine(440.0, 1.0, config.SAMPLE_RATE))
    codecs = (
        ("mp3", ["-b:a", "64k"]),
        ("ogg", ["-c:a", "libvorbis", "-q:a", "2"]),
        ("m4a", ["-c:a", "aac", "-b:a", "64k"]),
        ("flac", []),
        ("opus", ["-c:a", "libopus"]),
    )
    for ext, args in codecs:
        dst = tmp_path / f"tone.{ext}"
        proc = subprocess.run(
            [str(ffmpeg_path()), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *args, str(dst)],
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, f"encode {ext} failed: {proc.stderr[-200:]!r}"
        out = decode_audio(dst)
        assert out.dtype == np.float32
        assert abs(out.size - 16_000) < 1500, ext
        assert float(np.abs(out).max()) > 0.1, ext


def test_ffmpeg_invocation_is_hardened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = write_wav(tmp_path / "tone.wav", _sine(440.0, 0.2, config.SAMPLE_RATE))
    captured: dict = {}
    real_run = subprocess.run

    def spy(cmd, **kwargs):  # type: ignore[no-untyped-def]
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(audio_module.subprocess, "run", spy)
    decode_audio(src)
    cmd = captured["cmd"]
    assert cmd[0] == str(config.FFMPEG_EXE)  # project-local binary, never a PATH lookup
    assert "-nostdin" in cmd
    whitelist = cmd.index("-protocol_whitelist")
    assert cmd[whitelist + 1] == "file,pipe"
    assert cmd[cmd.index("-i") + 1] == str(src)
    assert "-t" in cmd and cmd[cmd.index("-t") + 1] == str(config.MAX_AUDIO_SECONDS)
    assert captured["kwargs"]["timeout"] == 900
    assert "shell" not in captured["kwargs"]
    assert isinstance(cmd, list)


def test_ffmpeg_missing_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "FFMPEG_EXE", tmp_path / "no_ffmpeg.exe")
    with pytest.raises(AudioError, match="ffmpeg not found"):
        ffmpeg_path()
    path = write_wav(tmp_path / "tone.wav", _sine(440.0, 0.2, config.SAMPLE_RATE))
    with pytest.raises(AudioError, match="ffmpeg not found"):
        decode_audio(path)


def test_playlist_input_fails_closed(tmp_path: Path) -> None:
    # A playlist referencing a remote segment must never be fetched; decoding fails instead.
    pl = tmp_path / "playlist.m3u8"
    pl.write_text(
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n#EXT-X-MEDIA-SEQUENCE:0\n"
        "#EXTINF:10.0,\nhttps://example.com/seg0.ts\n#EXT-X-ENDLIST\n",
        encoding="utf-8",
    )
    with pytest.raises(AudioError, match="could not decode audio"):
        decode_audio(pl)
