"""Download a few real FLEURS test clips (Tamil + English) for smoke tests.

Sources (pinned):
- Transcripts: google/fleurs ``data/<lang>/test.tsv`` (CC-BY-4.0)
- Per-file WAVs: abishek-aiml/ada-tamil-asr-bench ``data/ta_fleurs`` / ``data/en_fleurs``
  (mixed-open benchmark mirror of FLEURS test audio; test fixtures only).

Usage: python scripts/download_samples.py [--per-lang 6]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

FLEURS_REV = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
ADA_REPO = "abishek-aiml/ada-tamil-asr-bench"
ADA_REV = "6384a9871554b30f65ba3091e86df2c2996cac19"
ADA_URL = f"https://huggingface.co/datasets/{ADA_REPO}"
FLEURS_URL = "https://huggingface.co/datasets/google/fleurs"
LANGS = {"ta": ("ta_in", "ta_fleurs"), "en": ("en_us", "en_fleurs")}
MIN_SAMPLES, MAX_SAMPLES = 4 * 16000, 16 * 16000


def fetch(url: str, timeout: int = 60) -> bytes:
    last: Exception | None = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tinyasr-local-setup/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"download failed: {url}: {last}")


def parse_tsv(raw: bytes) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    text = raw.decode("utf-8-sig")
    for line in text.splitlines():
        cols = line.split("\t")
        if len(cols) < 6 or not cols[0].isdigit():
            continue
        nums = [c for c in cols if c.isdigit()]
        samples = int(nums[-1]) if nums else 0
        # FLEURS TSV: id, filename, raw_transcription, transcription(normalized), phonemes..., num_samples, gender
        raw_text = cols[2].strip()
        norm_text = cols[3].strip() if not cols[3].strip().startswith(("|", "?", " ")) else raw_text
        if len(cols) == 7 and cols[4].count(" ") > 5:
            raw_text, norm_text = cols[2].strip(), cols[3].strip()
        rows[cols[1]] = {
            "raw": " ".join(raw_text.split()),
            "reference": " ".join(norm_text.split()),
            "num_samples": samples,
        }
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-lang", type=int, default=6)
    args = parser.parse_args()
    config.apply_env(offline=False)
    out_dir = config.SAMPLES
    manifest: dict = {
        "source": {
            "transcripts": f"{FLEURS_URL}@{FLEURS_REV}",
            "audio": f"{ADA_URL}@{ADA_REV}",
            "license_note": "FLEURS test audio (CC-BY-4.0) mirrored per-file by ADA Tamil ASR benchmark",
        },
        "samples": [],
    }
    for lang, (fleurs_cfg, ada_dir) in LANGS.items():
        tsv_url = f"{FLEURS_URL}/resolve/{FLEURS_REV}/data/{fleurs_cfg}/test.tsv"
        tsv = parse_tsv(fetch(tsv_url))
        tree_url = f"https://huggingface.co/api/datasets/{ADA_REPO}/tree/{ADA_REV}/data/{ada_dir}?recursive=true"
        tree = json.loads(fetch(tree_url))
        available = {
            Path(item["path"]).name for item in tree if item["type"] == "file" and item["path"].endswith(".wav")
        }
        candidates = [
            (name, meta)
            for name, meta in sorted(tsv.items())
            if name in available and MIN_SAMPLES <= meta["num_samples"] <= MAX_SAMPLES
        ]
        if len(candidates) < args.per_lang:
            raise RuntimeError(f"only {len(candidates)} usable clips for {lang}")
        step = len(candidates) // args.per_lang
        picked = [candidates[i * step] for i in range(args.per_lang)]
        lang_dir = out_dir / lang
        lang_dir.mkdir(parents=True, exist_ok=True)
        for name, meta in picked:
            dst = lang_dir / name
            if not dst.exists() or dst.stat().st_size < 1000:
                url = f"{ADA_URL}/resolve/{ADA_REV}/data/{ada_dir}/{name}"
                dst.write_bytes(fetch(url, timeout=120))
            manifest["samples"].append(
                {
                    "language": lang,
                    "file": f"{lang}/{name}",
                    "reference": meta["reference"],
                    "raw_reference": meta["raw"],
                    "num_samples_16k": meta["num_samples"],
                    "duration_s": round(meta["num_samples"] / 16000, 2),
                    "audio_url": f"{ADA_URL}/resolve/{ADA_REV}/data/{ada_dir}/{name}",
                    "transcript_url": tsv_url,
                    "bytes": dst.stat().st_size,
                }
            )
            print(
                f"{lang} {name} {dst.stat().st_size / 1e3:7.1f} kB  ref_chars={len(meta['reference'])} "
                f"dur={meta['num_samples'] / 16000:.1f}s"
            )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {len(manifest['samples'])} samples -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
