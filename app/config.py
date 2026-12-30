"""Single source of truth for paths, constants and offline environment.

Import this and call ``apply_env()`` first in every entrypoint, before importing
gradio or any other third-party package.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
HF_REPO_DIR = MODELS / "TelegramMessenger__TinyASR"
UNPACKED = ROOT / "cache" / "unpacked"
SAMPLES = ROOT / "samples" / "fleurs"
OUTPUTS = ROOT / "outputs"
CACHE = ROOT / "cache"
LOGS = ROOT / "logs"
TOOLS = ROOT / "tools"
WORKER_DIR = ROOT / "vendor" / "tinyasr"

NATIVE_DIR = TOOLS / "native"
NATIVE_DLL = NATIVE_DIR / "tinyasr.dll"
FFMPEG_BIN = TOOLS / "ffmpeg" / "bin"
FFMPEG_EXE = FFMPEG_BIN / "ffmpeg.exe"

MODEL_FILES = {
    "vad": "silero_vad.onnx",
    "lid": "tinylid.bin",
    "para": "tinypar.tpar",
}
PACK_FILES = {
    "en-ru-uk": "en-ru-uk.tzf",
    "ta-te-kn-ml": "ta-te-kn-ml.tzf",
}

HF_REPO_ID = "TelegramMessenger/TinyASR"
HF_REVISION = "0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239"

SAMPLE_RATE = 16_000
MAX_AUDIO_SECONDS = 30 * 60
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
DEFAULT_BEAM = 4
MAX_BEAM = 8  # upper clamp so an API caller cannot request pathological beam widths
DEFAULT_THREADS = min(4, os.cpu_count() or 1)

# Language packs shipped in the two downloaded model files. Order = UI order.
LANGUAGE_LABELS: dict[str, str] = {
    "en": "English (en)",
    "ta": "Tamil (ta)",
    "ru": "Russian (ru)",
    "uk": "Ukrainian (uk)",
    "te": "Telugu (te)",
    "kn": "Kannada (kn)",
    "ml": "Malayalam (ml)",
}
PRIMARY_LANGUAGES = ("en", "ta")
AUTO_DETECT_CANDIDATES = "en,ta"

for _p in (MODELS, UNPACKED, OUTPUTS, CACHE, LOGS, TOOLS):
    _p.mkdir(parents=True, exist_ok=True)


def apply_env(offline: bool = True) -> None:
    """Point every library cache inside the project and enable offline mode."""
    dirs = {
        "HF_HOME": CACHE / "hf",
        "HF_HUB_CACHE": CACHE / "hf" / "hub",
        "HF_XET_CACHE": CACHE / "hf" / "xet",
        "TORCH_HOME": CACHE / "torch",
        "GRADIO_TEMP_DIR": CACHE / "gradio",
        "GRADIO_CACHE_DIR": CACHE / "gradio",
        "PIP_CACHE_DIR": CACHE / "pip",
        "PLAYWRIGHT_BROWSERS_PATH": CACHE / "playwright",
        "XDG_CACHE_HOME": CACHE,
    }
    for key, value in dirs.items():
        value.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(value)
    os.environ.update(
        HF_HUB_DISABLE_TELEMETRY="1",
        GRADIO_ANALYTICS_ENABLED="False",
        GRADIO_WASM_PROXY="False",
        DO_NOT_TRACK="1",
        HF_HUB_DISABLE_SYMLINKS_WARNING="1",
        HF_HUB_DISABLE_IMPLICIT_TOKEN="1",  # noqa: S106 - env flag name, not a secret
        PYTHONUTF8="1",
        ANONYMIZED_TELEMETRY="False",
        NO_ALBUMENTATIONS_UPDATE="1",
    )
    if FFMPEG_BIN.exists():
        path = os.environ.get("PATH", "")
        if str(FFMPEG_BIN) not in path:
            os.environ["PATH"] = f"{FFMPEG_BIN}{os.pathsep}{path}"
    if offline:
        os.environ.update(
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            HF_DATASETS_OFFLINE="1",
        )
