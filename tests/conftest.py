"""Shared pytest fixtures. Ensures project env is applied before any app import."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

config.apply_env()


def runtime_ready() -> bool:
    names = [*config.PACK_FILES.values(), "silero_vad.onnx", "tinylid.bin", "tinypar.tpar"]
    return config.NATIVE_DLL.exists() and all((config.HF_REPO_DIR / "models" / f"{n}.gz").exists() for n in names)


requires_runtime = pytest.mark.skipif(not runtime_ready(), reason="native DLL or model files missing")


@pytest.fixture(scope="session")
def samples_manifest() -> dict:
    import json

    path = config.SAMPLES / "manifest.json"
    if not path.exists():
        pytest.skip("FLEURS samples not downloaded")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def engine():
    from app.core.engine import TinyAsrEngine

    if not runtime_ready():
        pytest.skip("native DLL or model files missing")
    eng = TinyAsrEngine(threads=4)
    eng.warmup()
    yield eng
    eng.close()
