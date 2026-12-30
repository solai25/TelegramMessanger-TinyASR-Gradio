"""Transcribe one audio file with TinyASR (offline). Console output is UTF-8 (Windows code page 65001).

Usage:
    python scripts/smoke_asr.py samples/fleurs/ta/10015420708072669120.wav
    python scripts/smoke_asr.py audio.wav --lang en --beam 4
    python scripts/smoke_asr.py audio.wav --lang auto --json
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

config.apply_env()

from app.utils.offline_guard import install as install_offline_guard  # noqa: E402

install_offline_guard()

from app.utils.logging_setup import setup_logging  # noqa: E402

setup_logging()


def _utf8_console() -> None:
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    _utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", help="audio/video file (anything ffmpeg decodes)")
    parser.add_argument("--lang", default="auto", help="auto | en | ta | ru | uk | te | kn | ml")
    parser.add_argument("--beam", type=int, default=config.DEFAULT_BEAM)
    parser.add_argument("--threads", type=int, default=config.DEFAULT_THREADS)
    parser.add_argument("--json", action="store_true", help="print full result JSON")
    args = parser.parse_args()

    from app.core.engine import TinyAsrEngine  # noqa: PLC0415
    from app.services.transcriber import TranscriptionService  # noqa: PLC0415

    service = TranscriptionService(TinyAsrEngine(threads=args.threads))
    result = service.transcribe_file(args.audio, language=args.lang, beam=args.beam, save=True)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif not result.get("ok"):
        print(f"ERROR: {result.get('error')}")
    else:
        if result.get("lid"):
            print(f"[language ID] {result['lid']['language']} p={result['lid']['probability']:.3f}")
        print(
            f"[language] {result['language_label']} | audio {result['duration_s']:.2f}s | "
            f"decode {result['elapsed_s']:.2f}s | {result['rtf']:.4f} RTF | beam {result['beam']} | "
            f"threads {result['threads']}"
        )
        print(result["text"])
        print(f"[words] {len(result['words'])} | saved: {result.get('saved')}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
