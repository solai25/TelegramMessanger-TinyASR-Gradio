# PLAN - TinyASR local setup (English + Tamil)

Status (2026-12-30): **complete** - built, downloaded, tested offline, documented. Live state and numbers:
`docs/PROGRESS.md`; model/eval details: `docs/MODEL_NOTES.md`; security: `docs/SECURITY_REPORT.md`.

## Goal
Set up TelegramMessenger/TinyASR (Rust/C library, INT4 Zipformer/Zapformer models) fully inside
`D:\Ai_Apps\TinyASR`, with every download (toolchain, DLL, models, test audio) kept in the project folder.
Run offline transcription for English and Tamil (plus spoken language ID), test on real FLEURS audio, and
provide a local-only Gradio UI.

## What TinyASR actually is
- Hugging Face repo `TelegramMessenger/TinyASR` ships **model files + training code**, not a Python package.
- Runtime library lives at `github.com/dkaraush/tinyasr` (Rust, C API in `include/tinyasr.h`, `tinylid.h`),
  vendored at commit `c2e03f26442ab2e4b9e14c3919a85eede2f86d84`.
- Runtime models are gzip-compressed int4 packs: `models/<pack>.tzf.gz` (33-39 MB each), plus
  `silero_vad.onnx.gz`, `tinylid.bin.gz` (language ID), `tinypar.tpar.gz` (paragraphing).
- CPU-only, SIMD-optimized, ~120 MiB RAM per resident pack; no CUDA needed. Input: mono float32, 16 kHz, [-1, 1].
- Recognition takes ONE language code per session/file; language auto-detect = tinylid before recognition.

## Architecture
```
vendor/tinyasr/            source snapshot of dkaraush/tinyasr (src, include, web) - pinned commit, Cargo.toml +cdylib
tools/rust/                rustup toolchain 1.101.0 (RUSTUP_HOME + CARGO_HOME) - project-local
tools/ffmpeg/bin/          ffmpeg.exe (gyan.dev 7.0.2 full build) copied from the machine, project-local
tools/native/              built tinyasr.dll (2.37 MB, API v10) + headers copy
models/TelegramMessenger__TinyASR/   HF snapshot (5 .gz model files + LICENSE/README) + MODEL_MANIFEST.json
cache/unpacked/            runtime-decompressed .tzf/.onnx/.tpar/.bin (created offline from models/)
samples/fleurs/            FLEURS test clips (6 ta_in, 6 en_us) + references + manifest.json
app/core/ffi.py            ctypes binding to tinyasr.dll
app/core/engine.py         TinyASR engine: model unpack/load, file transcription (5 s push chunks), tinylid
app/core/audio.py          project-local ffmpeg decode -> 16 kHz mono float32 (protocol whitelist), wav IO, limits
app/core/metrics.py        WER / CER, Unicode-aware normalization (keeps Tamil combining marks)
app/services/transcriber.py  catalog, auto LID -> transcribe, lazy per-pack cache, save JSON/TXT
app/ui/gradio_app.py       local-only Gradio UI (upload/record, language select or auto, timestamps, LID JSON)
app/utils/offline_guard.py loopback-only socket guard installed by UI + CLI entrypoints
scripts/                   setup/build/download/check/smoke/evaluate/benchmark (only scripts may use network)
tests/                     unit + integration (real DLL/models) + Playwright e2e
docs/                      PLAN, PROGRESS, MODEL_NOTES, SECURITY_REPORT
```

## Model choice
| Language | Pack | File | Languages in pack |
|---|---|---|---|
| English | en-ru-uk | `en-ru-uk.tzf.gz` (33.40 MB) | en, ru, uk |
| Tamil | ta-te-kn-ml | `ta-te-kn-ml.tzf.gz` (38.75 MB) | ta, te, kn, ml |
Shared: `silero_vad.onnx.gz` (1.94 MB), `tinylid.bin.gz` (3.88 MB), `tinypar.tpar.gz` (0.71 MB).
Note: `en-es-it-pt.tzf.gz` upstream is es/it/pt only; English lives in `en-ru-uk.tzf`.

## Steps (all done)
1. Scaffold project (`app/`, `scripts/`, `docs/`, `tests/`, bat files, requirements).
2. Local venv + pinned deps (numpy, gradio; dev: pytest, ruff, playwright, pytest-playwright, huggingface_hub;
   download-only requirements file for huggingface_hub).
3. Install Rust (rustup-init, GNU host, RUSTUP_HOME/CARGO_HOME under tools/rust). Build DLL with
   `cargo build --release --features c-api --manifest-path vendor/tinyasr/Cargo.toml`; copy to
   `tools/native/tinyasr.dll`; verify API v10 and exports.
4. Download HF snapshot (pinned revision) via scripts/download_model.py -> models/... + MODEL_MANIFEST.json.
5. Download FLEURS test samples via scripts/download_samples.py -> samples/fleurs + references.
6. Implement ctypes wrapper, engine, audio, metrics, service, UI; smoke test on real audio.
7. Tests + ruff + check_offline + e2e UI test + security review; docs (MODEL_NOTES, PROGRESS, README,
   SECURITY_REPORT).

## Resolved risks / notes
- Windows has no MSVC `cl` on PATH -> use `x86_64-pc-windows-gnu` Rust host (project-local toolchain).
- Upstream `Cargo.toml` lists only `rlib`/`staticlib`; `cargo rustc -- --crate-type cdylib` did not produce a
  usable DLL, so `vendor/tinyasr/Cargo.toml` is patched to `["cdylib", "rlib", "staticlib"]`
  (`scripts/build_native.py` re-applies the patch idempotently). Crate has zero external dependencies.
- HF `google/fleurs` raw repo stores ~11 GB of `train/`/`checkpoints/`/tar archives; never download those.
  Per-file WAVs come from `abishek-aiml/ada-tamil-asr-bench` (pinned commit; `ta_fleurs` / `en_fleurs`), whose
  filenames match FLEURS ids; references from `google/fleurs` `data/<lang>/test.tsv`.
  `download_model.py` allowlists only the 5 model files + LICENSE/README.
- Gradio assets are local (bundled fonts/wheels), telemetry off, binds 127.0.0.1 only, socket guard active;
  Gradio 6.34 restricts CORS for localhost hosts (verified). Queue serialized (concurrency 1, max 16).
- First Tamil evaluation used a buggy regex normalizer that stripped Tamil combining marks; `app/core/metrics.py`
  was rewritten to use Unicode categories and the evaluation re-run (see MODEL_NOTES; old JSON is stale).
- FFmpeg runs with `-protocol_whitelist file,pipe` and project-local binary only (blocks native remote fetches).
- License: tinyasr + models Apache-2.0; Silero VAD MIT; FLEURS CC-BY-4.0; ADA bench mixed-open (test only);
  ffmpeg build GPLv3 (external process, not linked).
- No streaming API: transcription is per file, pushed to the library in 5 s chunks; paragraphing loaded but
  long-form newline behaviour unverified.
