"""Build vendor/tinyasr (Rust, C API) into tools/native/tinyasr.dll.

Requires the project-local toolchain installed by scripts/setup_rust.ps1.
Offline-safe: tinyasr has zero crate dependencies, so cargo does not touch the network.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

RUST_DIR = config.TOOLS / "rust"
CARGO = RUST_DIR / "cargo" / "bin" / "cargo.exe"
CRATE = config.WORKER_DIR


def main() -> int:
    if not CARGO.exists():
        print(f"ERROR: cargo not found at {CARGO}. Run scripts/setup_rust.ps1 (or setup.bat) first.")
        return 1
    if not (CRATE / "Cargo.toml").exists():
        print(f"ERROR: tinyasr source missing at {CRATE}. Clone it first (see README: vendor/tinyasr).")
        return 1

    cargo_toml = CRATE / "Cargo.toml"
    text = cargo_toml.read_text(encoding="utf-8")
    if '"cdylib"' not in text:
        text = text.replace('crate-type = ["rlib", "staticlib"]', 'crate-type = ["cdylib", "rlib", "staticlib"]')
        cargo_toml.write_text(text, encoding="utf-8")
        print("Patched vendor/tinyasr/Cargo.toml: added cdylib crate type")

    env = os.environ.copy()
    env["RUSTUP_HOME"] = str(RUST_DIR / "rustup")
    env["CARGO_HOME"] = str(RUST_DIR / "cargo")
    env["PATH"] = f"{RUST_DIR / 'cargo' / 'bin'};{env.get('PATH', '')}"
    env.setdefault("CARGO_TARGET_DIR", str(CRATE / "target"))

    cmd = [str(CARGO), "build", "--release", "--features", "c-api", "--manifest-path", str(cargo_toml)]
    print("Building:", " ".join(cmd))
    proc = subprocess.run(cmd, env=env, cwd=str(CRATE))
    if proc.returncode != 0:
        print("ERROR: cargo build failed")
        return proc.returncode

    dll_src = CRATE / "target" / "release" / "tinyasr.dll"
    if not dll_src.exists():
        print(f"ERROR: {dll_src} not produced")
        return 1
    config.NATIVE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dll_src, config.NATIVE_DLL)
    for header in (CRATE / "include").glob("*.h"):
        shutil.copy2(header, config.NATIVE_DIR / header.name)
    print(f"Copied {dll_src} -> {config.NATIVE_DLL} ({config.NATIVE_DLL.stat().st_size / 1e6:.2f} MB)")

    lib = ctypes.CDLL(str(config.NATIVE_DLL))
    lib.tinyasr_version.restype = ctypes.c_uint32
    version = lib.tinyasr_version()
    print(f"tinyasr_version() = {version}")
    for symbol in ("tinyasr_load_file", "tinyasr_file_new", "tinylid_load", "tinylid_detect"):
        if not hasattr(lib, symbol):
            print(f"ERROR: missing export {symbol}")
            return 1
    if version != 10:
        print("WARNING: API version is not 10; app/core/engine.py expects 10.")
    print("Native library OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
