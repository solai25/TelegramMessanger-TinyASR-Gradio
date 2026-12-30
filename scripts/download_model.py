"""Download the TinyASR runtime models (pinned revision) into models/.

This is one of the very few sanctioned network entrypoints. It uses
huggingface_hub only here; app code never imports it.

Usage:
    python scripts/download_model.py --dry-run
    python scripts/download_model.py
    python scripts/download_model.py --verify
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def wanted(rel: str) -> bool:
    if rel in ("LICENSE", "README.md"):
        return True
    name = rel.removeprefix("models/")
    if rel.startswith("models/") and rel.endswith(".gz"):
        stem = name.removesuffix(".gz")
        return stem in set(config.MODEL_FILES.values()) | set(config.PACK_FILES.values())
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="list files and sizes only")
    parser.add_argument("--verify", action="store_true", help="verify sha256 of LFS files")
    parser.add_argument("--revision", default=config.HF_REVISION)
    args = parser.parse_args()

    config.apply_env(offline=False)
    from huggingface_hub import HfApi, snapshot_download  # noqa: PLC0415

    api = HfApi()
    info = api.model_info(config.HF_REPO_ID, revision=args.revision, files_metadata=True)
    files = [f for f in (info.siblings or []) if wanted(f.rfilename)]
    total = sum(f.size or 0 for f in files)
    print(f"{config.HF_REPO_ID} @ {info.sha}")
    print(f"gated={info.gated} license={next((t[8:] for t in info.tags if t.startswith('license:')), '?')}")
    for f in files:
        print(f"  {(f.size or 0) / 1e6:8.2f} MB  {f.rfilename}")
    print(f"  total: {total / 1e6:.2f} MB -> {config.HF_REPO_DIR}")
    if args.dry_run:
        return 0

    dest = config.HF_REPO_DIR
    dest.mkdir(parents=True, exist_ok=True)
    names = (*config.MODEL_FILES.values(), *config.PACK_FILES.values())
    allow = sorted({f"models/{name}.gz" for name in names} | {"LICENSE", "README.md"})
    snapshot_download(
        config.HF_REPO_ID,
        revision=info.sha,
        local_dir=dest,
        allow_patterns=allow,
        ignore_patterns=["*.tmp", "*.incomplete"],
        max_workers=4,
    )

    manifest = {
        "repo_id": config.HF_REPO_ID,
        "revision": info.sha,
        "pipeline_tag": info.pipeline_tag,
        "license": next((t[8:] for t in info.tags if t.startswith("license:")), None),
        "source_url": f"https://huggingface.co/{config.HF_REPO_ID}",
        "downloaded_files": [],
    }
    for f in files:
        path = dest / f.rfilename
        if not path.exists():
            continue
        expected = getattr(getattr(f, "lfs", None), "sha256", None)
        actual = sha256(path)
        if args.verify and expected and actual != expected:
            print(f"HASH MISMATCH: {f.rfilename}", file=sys.stderr)
            return 2
        manifest["downloaded_files"].append(
            {
                "path": f.rfilename,
                "size": path.stat().st_size,
                "sha256": actual,
                "lfs_sha256": expected,
                "verified": bool(expected) and actual == expected,
            }
        )
    (dest / "MODEL_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"OK -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
