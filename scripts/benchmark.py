"""Benchmark TinyASR on local clips: thread counts x beam widths (CPU only, no GPU used)."""

from __future__ import annotations

import argparse
import json
import secrets
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

config.apply_env()

from app.utils.offline_guard import install as install_offline_guard  # noqa: E402

install_offline_guard()

from app.utils.logging_setup import setup_logging  # noqa: E402

setup_logging()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", default="1,2,4,8")
    parser.add_argument("--beams", default="1,4")
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args()

    from app.core.audio import decode_audio  # noqa: PLC0415
    from app.core.engine import TinyAsrEngine  # noqa: PLC0415

    manifest = json.loads((config.SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    clips = []
    for lang in ("en", "ta"):
        entry = next(s for s in manifest["samples"] if s["language"] == lang)
        clips.append((lang, config.SAMPLES / entry["file"], decode_audio(config.SAMPLES / entry["file"])))
    thread_list = [int(t) for t in args.threads.split(",") if t.strip()]
    beam_list = [int(b) for b in args.beams.split(",") if b.strip()]

    print(f"CPU benchmark: threads={thread_list} beams={beam_list} repeat={args.repeat}")
    print(f"{'threads':>7} {'beam':>4} {'lang':>4} {'dur_s':>6} {'median_s':>8} {'rtf':>7} {'speedup':>8}")
    rows = []
    for threads in thread_list:
        engine = TinyAsrEngine(threads=threads)
        t0 = time.perf_counter()
        engine.warmup()
        load_s = time.perf_counter() - t0
        for beam in beam_list:
            for lang, path, audio in clips:
                times = []
                for i in range(args.repeat + 1):
                    t1 = time.perf_counter()
                    engine.transcribe(audio, lang, beam=beam)
                    elapsed = time.perf_counter() - t1
                    if i > 0:
                        times.append(elapsed)
                med = statistics.median(times)
                dur = audio.size / config.SAMPLE_RATE
                rtf = med / dur
                rows.append(
                    {
                        "threads": threads,
                        "beam": beam,
                        "language": lang,
                        "file": path.name,
                        "duration_s": round(dur, 2),
                        "median_s": round(med, 4),
                        "rtf": round(rtf, 5),
                        "speedup": round(1 / rtf, 1),
                        "load_s": round(load_s, 3),
                    }
                )
                print(f"{threads:7d} {beam:4d} {lang:>4} {dur:6.2f} {med:8.3f} {rtf:7.4f} {1 / rtf:7.1f}x")
        engine.close()
    out_dir = config.OUTPUTS / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"bench_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{secrets.token_hex(2)}.json"
    path.write_text(
        json.dumps(
            {
                "created_local": datetime.now().isoformat(timespec="seconds"),
                "model_revision": config.HF_REVISION,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"saved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
