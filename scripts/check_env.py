"""Environment check: run after setup.bat. Prints an ASCII report; exits 1 on critical problems."""

from __future__ import annotations

import ctypes
import importlib.metadata as md
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

config.apply_env()


def _pkg(name: str) -> str:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return "NOT INSTALLED"


def main() -> int:
    problems: list[str] = []
    print(f"Python {platform.python_version()} | {platform.machine()} | {platform.platform()}")
    print(f"Interpreter: {sys.executable}")
    in_project = Path(sys.prefix).resolve().is_relative_to(config.ROOT)
    print(f"venv inside project: {in_project}")
    if not in_project:
        problems.append("Python is not running from the project .venv")

    for pkg in ("numpy", "gradio", "huggingface_hub", "pytest", "ruff", "playwright"):
        print(f"  {pkg}: {_pkg(pkg)}")

    print("Environment:")
    for key in ("HF_HOME", "HF_HUB_CACHE", "PIP_CACHE_DIR", "GRADIO_TEMP_DIR", "PLAYWRIGHT_BROWSERS_PATH"):
        value = os.environ.get(key, "")
        ok = Path(value).resolve().is_relative_to(config.ROOT) if value else False
        print(f"  {key}={value} ({'in project' if ok else 'OUTSIDE PROJECT'})")
        if value and not ok:
            problems.append(f"{key} points outside the project")

    print(f"Native DLL: {config.NATIVE_DLL} ({'exists' if config.NATIVE_DLL.exists() else 'MISSING'})")
    if config.NATIVE_DLL.exists():
        try:
            lib = ctypes.CDLL(str(config.NATIVE_DLL))
            lib.tinyasr_version.restype = ctypes.c_uint32
            print(f"  tinyasr API version: {lib.tinyasr_version()}")
        except OSError as exc:
            problems.append(f"DLL load failed: {exc}")
    else:
        problems.append("tinyasr.dll missing (run scripts/build_native.py)")

    cargo = config.TOOLS / "rust" / "cargo" / "bin" / "cargo.exe"
    if cargo.exists():
        rust_env = os.environ.copy()
        rust_env["RUSTUP_HOME"] = str(config.TOOLS / "rust" / "rustup")
        rust_env["CARGO_HOME"] = str(config.TOOLS / "rust" / "cargo")
        out = subprocess.run([str(cargo), "--version"], capture_output=True, text=True, timeout=30, env=rust_env)
        print(f"Rust (project-local): {(out.stdout or out.stderr).strip()}")
    else:
        print("Rust (project-local): not installed yet (setup_rust.ps1)")
        problems.append("project-local Rust toolchain missing")

    ffmpeg = config.FFMPEG_EXE
    print(f"ffmpeg (project-local): {'exists' if ffmpeg.exists() else 'MISSING'} {ffmpeg}")
    if not ffmpeg.exists():
        problems.append("tools/ffmpeg/bin/ffmpeg.exe missing (run scripts/setup_ffmpeg.ps1)")

    print("Model files:")
    for name in (*config.PACK_FILES.values(), "silero_vad.onnx", "tinylid.bin", "tinypar.tpar"):
        path = config.HF_REPO_DIR / "models" / f"{name}.gz"
        if path.exists():
            print(f"  OK      {path.name} ({path.stat().st_size / 1e6:.1f} MB)")
        else:
            print(f"  MISSING {path.name} -> run scripts/download_model.py")
    print(f"Unpacked cache ({config.UNPACKED}): {[p.name for p in sorted(config.UNPACKED.glob('*')) if p.is_file()]}")
    samples = sorted(config.SAMPLES.glob("*/*.wav"))
    print(f"FLEURS test samples: {len(samples)} wav files in {config.SAMPLES}")
    print(f"System ffmpeg on PATH: {shutil.which('ffmpeg') or 'none'}")

    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("Environment OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
