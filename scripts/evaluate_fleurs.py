"""Evaluate TinyASR on the local FLEURS test clips (Tamil + English): WER/CER + language ID accuracy."""

from __future__ import annotations

import argparse
import json
import secrets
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
    parser.add_argument("--lang", choices=["all", "en", "ta"], default="all")
    parser.add_argument("--beam", type=int, default=config.DEFAULT_BEAM)
    parser.add_argument("--threads", type=int, default=config.DEFAULT_THREADS)
    parser.add_argument("--limit", type=int, default=0, help="max clips per language (0 = all)")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()

    from app.core.audio import decode_audio  # noqa: PLC0415
    from app.core.engine import TinyAsrEngine  # noqa: PLC0415
    from app.core.metrics import score  # noqa: PLC0415

    manifest = json.loads((config.SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    samples = [s for s in manifest["samples"] if args.lang == "all" or s["language"] == args.lang]
    if args.limit:
        counts: dict[str, int] = {}
        limited = []
        for s in samples:
            counts[s["language"]] = counts.get(s["language"], 0) + 1
            if counts[s["language"]] <= args.limit:
                limited.append(s)
        samples = limited

    engine = TinyAsrEngine(threads=args.threads)
    t_load = time.perf_counter()
    engine.warmup()
    load_s = time.perf_counter() - t_load
    print(f"TinyASR FLEURS eval | API v10 | threads={engine.threads} beam={args.beam} | warmup={load_s:.2f}s")
    print(f"{'lang':4} {'file':32} {'dur_s':>6} {'dec_s':>6} {'rtf':>6} {'wer':>6} {'cer':>6} {'lid':>4}")
    rows = []
    agg: dict[str, dict[str, float]] = {}
    for s in samples:
        wav = config.SAMPLES / s["file"]
        audio = decode_audio(wav)
        detection = engine.detect_language(audio, candidates=config.AUTO_DETECT_CANDIDATES, with_top=False)
        result = engine.transcribe(audio, s["language"], beam=args.beam)
        m = score(s["reference"], result.text)
        lid_ok = detection.language == s["language"]
        row = {
            "language": s["language"],
            "file": s["file"],
            "reference": s["reference"],
            "hypothesis": result.text,
            "duration_s": round(result.duration_s, 3),
            "elapsed_s": round(result.elapsed_s, 4),
            "rtf": round(result.rtf, 5),
            "detected_language": detection.language,
            "detect_probability": round(detection.probability, 4),
            "lid_correct": lid_ok,
            "wer": round(float(m["wer"]), 4),
            "cer": round(float(m["cer"]), 4),
            "wer_errors": m["wer_errors"],
            "wer_ref_words": m["wer_ref_words"],
            "cer_errors": m["cer_errors"],
            "cer_ref_chars": m["cer_ref_chars"],
        }
        rows.append(row)
        a = agg.setdefault(
            s["language"],
            {"w_err": 0.0, "w_ref": 0, "c_err": 0.0, "c_ref": 0, "dur": 0.0, "dec": 0.0, "lid_ok": 0, "n": 0},
        )
        a["w_err"] += float(m["wer_errors"])
        a["w_ref"] += int(m["wer_ref_words"])
        a["c_err"] += float(m["cer_errors"])
        a["c_ref"] += int(m["cer_ref_chars"])
        a["dur"] += result.duration_s
        a["dec"] += result.elapsed_s
        a["lid_ok"] += int(lid_ok)
        a["n"] += 1
        print(
            f"{s['language']:4} {Path(s['file']).stem[:32]:32} {result.duration_s:6.2f} {result.elapsed_s:6.3f} "
            f"{result.rtf:6.4f} {float(m['wer']):6.3f} {float(m['cer']):6.3f} {'OK' if lid_ok else 'NO':>4}"
        )

    summary = {}
    print("-" * 84)
    for lang, a in sorted(agg.items()):
        w = a["w_err"] / a["w_ref"] if a["w_ref"] else 0.0
        c = a["c_err"] / a["c_ref"] if a["c_ref"] else 0.0
        rtf = a["dec"] / a["dur"] if a["dur"] else 0.0
        summary[lang] = {
            "clips": int(a["n"]),
            "wer": round(w, 4),
            "cer": round(c, 4),
            "wer_errors": int(a["w_err"]),
            "wer_ref_words": int(a["w_ref"]),
            "cer_errors": int(a["c_err"]),
            "cer_ref_chars": int(a["c_ref"]),
            "total_audio_s": round(a["dur"], 2),
            "total_decode_s": round(a["dec"], 3),
            "rtf": round(rtf, 5),
            "speedup": round(1 / rtf, 1) if rtf else None,
            "lid_accuracy": round(a["lid_ok"] / a["n"], 3) if a["n"] else None,
        }
        print(
            f"{lang}: clips={int(a['n'])} WER={w * 100:.2f}% CER={c * 100:.2f}% "
            f"RTF={rtf:.4f} ({1 / rtf:.0f}x realtime) LID acc={a['lid_ok']}/{int(a['n'])}"
        )
    all_dur = sum(a["dur"] for a in agg.values())
    all_dec = sum(a["dec"] for a in agg.values())
    overall_rtf = all_dec / all_dur if all_dur else 0.0
    speedup_txt = f"{1 / overall_rtf:.0f}x realtime" if overall_rtf else "n/a"
    print(f"overall: audio={all_dur:.1f}s decode={all_dec:.2f}s RTF={overall_rtf:.4f} ({speedup_txt})")
    engine.close()

    if not args.no_save:
        now = datetime.now()
        out_dir = config.OUTPUTS / "eval"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"fleurs_eval_{now.strftime('%Y%m%d-%H%M%S')}_{secrets.token_hex(2)}.json"
        path.write_text(
            json.dumps(
                {
                    "created_local": now.isoformat(timespec="seconds"),
                    "model_revision": config.HF_REVISION,
                    "beam": args.beam,
                    "threads": args.threads,
                    "warmup_s": round(load_s, 3),
                    "summary": summary,
                    "overall_rtf": round(overall_rtf, 5),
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
