# TinyASR Local (English + Tamil)

Self-contained, offline Windows app around [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR)
(Rust/C library `dkaraush/tinyasr`, INT4 model packs). Everything - Python venv, Rust toolchain, native DLL,
ffmpeg, models, test audio and caches - lives inside this folder. No GPU required (CPU only).

The app exposes a local Gradio UI on `http://127.0.0.1:7860` for transcription with spoken language ID
(`tinylid`), word timestamps, and automatic saving of JSON + TXT transcripts.

Repository (private): https://github.com/solai25/TelegramMessanger-TinyASR-Gradio

## Measured results (this machine, 6 FLEURS clips per language, beam 4, 4 threads)

| Language | WER | CER | RTF | Speed | LID accuracy |
|---|---|---|---|---|---|
| English (`en-ru-uk`) | 9.70% | 5.42% | 0.0093 | ~108x realtime | 6/6 |
| Tamil (`ta-te-kn-ml`) | 22.47% | 2.49% | 0.0216 | ~46x realtime | 6/6 |

Small sample (6 clips each, 61-62 s audio per language); not a replacement for the full FLEURS benchmark.
Tamil WER is inflated by word-segmentation differences (sandhi joining/splitting); see `docs/MODEL_NOTES.md`.
Source JSON: `outputs/eval/fleurs_eval_20261230-100210_5d82.json`.

## Quick start (Windows, PowerShell or cmd)

```bat
setup.bat            :: 1. venv + pinned deps + project-local Rust + build DLL + local ffmpeg
download_model.bat   :: 2. while online: models (hash-verified) + FLEURS test clips into the project
run.bat              :: 3. offline from here on: UI at http://127.0.0.1:7860
```

- Requires Python 3.12 (3.10-3.12 supported) on the machine, internet only for steps 1-2, and about 3 GB
  of disk for the full dev install (`.venv` ~440 MB, `tools/` ~1.1 GB incl. Rust toolchain + ffmpeg,
  `models/` + unpacked cache ~150 MB, Playwright Chromium ~0.8 GB optional).
- `run.bat` opens the browser automatically. Environment overrides: `TINYASR_PORT` (default `7860`),
  `TINYASR_INBROWSER=0` to suppress browser launch.
- Optional browser e2e browser install (network, setup time only):
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_e2e.ps1`

### UI usage

1. Upload an audio/video file (mp3, wav, m4a, flac, ogg, opus, ... anything ffmpeg decodes, max 30 min /
   500 MB), record with the microphone, or pick one of the bundled FLEURS examples.
2. Language: `Auto-detect (tinylid, en/ta)` or any language from the two packs
   (`en, ta, ru, uk, te, kn, ml`). TinyASR recognises one language per run.
3. Beam width: `4` (default, most accurate) or `1` (greedy, fastest).
4. Press **Transcribe**. Results show language + tinylid confidence, timings, transcript, word timestamps,
   and are saved to `outputs/transcripts/YYYY-MM-DD/<timestamp>_<lang>_<id>.json` + `.txt`.

## Offline guarantees

- **No network in app code.** `app/` never imports `requests`, `httpx`, `urllib`, `socket` (except the guard),
  `huggingface_hub`, `torch`, etc. At runtime `app.utils.offline_guard` replaces `socket.connect` /
  `connect_ex` and raises `OfflineViolation` for anything that is not loopback. Telemetry env vars
  (`GRADIO_ANALYTICS_ENABLED=False`, `HF_HUB_DISABLE_TELEMETRY=1`, `DO_NOT_TRACK=1`, ...) and offline flags
  are set in `app/config.py:apply_env()` before third-party imports.
- **Loopback only.** Gradio launches with `server_name="127.0.0.1"`, `share=False`; verified listening socket
  is `127.0.0.1` only.
- **Static audit.** `scripts/check_offline.py` fails if `app/` gains network imports, remote URLs, hub loading
  or non-local bind settings. Only the setup/download scripts (`setup.bat`, `setup_*.ps1`,
  `download_model.py`, `download_samples.py`) may use the network, and only while preparing the project.
- **Models are local files.** Loaded from `models/TelegramMessenger__TinyASR/models/*.gz` (pinned HF revision
  `0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239`, SHA-256 verified) and unpacked once to `cache/unpacked/`.
  No pickle/torch checkpoints, no `trust_remote_code`, no hub IDs at runtime.
- **Browser e2e proof.** `tests/e2e/test_ui_e2e.py` aborts any request to a non-loopback host and fails if one
  occurs or if the page logs a console error; the real UI passes with zero external requests.

## Project layout

```
app/                    runtime code (no network, no UI imports below app/ui)
  config.py             all paths/constants + apply_env()
  core/ffi.py           ctypes signatures for tools/native/tinyasr.dll (API v10)
  core/engine.py        model unpack/load, transcribe (5 s push chunks), tinylid LID
  core/audio.py         ffmpeg decode -> 16 kHz mono float32, WAV IO, size limits
  core/metrics.py       WER/CER with Unicode-aware normalization (Tamil-safe)
  services/transcriber.py  language catalog, auto LID -> transcribe, save JSON/TXT
  ui/gradio_app.py      Gradio UI (127.0.0.1 only)
  utils/offline_guard.py  loopback-only socket guard
scripts/                setup/build/download/checks/smoke/eval/benchmark (helpers, not app runtime)
tests/                  unit + integration (real DLL/models) + Playwright e2e
tools/                  project-local Rust toolchain, native DLL, ffmpeg.exe
vendor/tinyasr/         pinned Rust source (dkaraush/tinyasr), Cargo.toml patched for cdylib
models/                 TelegramMessenger__TinyASR snapshot + MODEL_MANIFEST.json (downloaded, ignored)
samples/fleurs/         12 FLEURS clips (6 en, 6 ta) + references + manifest.json (downloaded, ignored)
cache/                  unpacked models, HF/Gradio/pip caches, Playwright Chromium (ignored)
outputs/                saved transcripts (ignored), valid evaluation + benchmark JSON (tracked)
logs/                   app.log, e2e_ui_server.log (ignored)
docs/                   PLAN.md, PROGRESS.md, MODEL_NOTES.md, SECURITY_REPORT.md
```

### What is in the git repository

- **Tracked:** `app/`, `scripts/`, `tests/`, `docs/`, `vendor/tinyasr/` (source snapshot), batch files,
  requirements, and the valid evaluation/benchmark JSON under `outputs/`.
- **Ignored (recreated locally):** `.venv/`, `tools/` (Rust toolchain, built DLL, ffmpeg), `models/`,
  `samples/fleurs/`, `cache/`, `logs/`, `outputs/transcripts/`.
- Fresh clone (`git clone https://github.com/solai25/TelegramMessanger-TinyASR-Gradio.git`): run `setup.bat`,
  then `download_model.bat` while online, then `run.bat`.

## Scripts

| Script | Purpose | Network |
|---|---|---|
| `setup.bat` | venv, pinned deps, Rust toolchain, build DLL, copy ffmpeg | first run only |
| `download_model.bat` | run `download_model.py --verify` and `download_samples.py` | yes |
| `run.bat` | start the Gradio UI on 127.0.0.1 | no |
| `run_tests.bat` | check_offline, check_env, ruff, full pytest (unit + integration + e2e) | no |
| `scripts/download_model.py` | download the 5 model files (+ LICENSE/README) at the pinned revision; `--dry-run`, `--verify` | yes |
| `scripts/download_samples.py` | download 6+6 FLEURS test clips + references | yes |
| `scripts/build_native.py` | build `tinyasr.dll` with the project-local cargo, verify API v10 | no |
| `scripts/setup_rust.ps1` | install project-local Rust (x86_64-pc-windows-gnu) into `tools/rust` | first run only |
| `scripts/setup_ffmpeg.ps1` | copy system ffmpeg or download a build into `tools/ffmpeg/bin` | fallback only |
| `scripts/setup_e2e.ps1` | install Playwright Chromium into `cache/playwright` | yes |
| `scripts/smoke_asr.py` | CLI smoke test on a sample or given audio file (`--lang auto/en/ta/...`) | no |
| `scripts/evaluate_fleurs.py` | WER/CER/LID/RTF over `samples/fleurs` -> `outputs/eval/` | no |
| `scripts/benchmark.py` | threads/beam latency benchmark -> `outputs/benchmarks/` | no |
| `scripts/check_env.py` | verify DLL, models, ffmpeg, env vars | no |
| `scripts/check_offline.py` | static offline/network audit | no |

Example CLI:

```powershell
.\.venv\Scripts\python.exe scripts\smoke_asr.py samples\fleurs\en\1003119935936341070.wav --lang auto
.\.venv\Scripts\python.exe scripts\smoke_asr.py samples\fleurs\ta\10015420708072669120.wav --lang ta
.\.venv\Scripts\python.exe scripts\evaluate_fleurs.py
.\.venv\Scripts\python.exe scripts\benchmark.py
```

## Tests and quality gate

`run_tests.bat` runs the static offline audit, environment check, ruff, and `pytest` (unit, integration against
the real DLL/models, and Playwright e2e when Chromium is present). Manual gate:

```powershell
.\.venv\Scripts\python.exe scripts\check_offline.py
.\.venv\Scripts\python.exe scripts\check_env.py
.\.venv\Scripts\python.exe -m ruff check app scripts tests
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\smoke_asr.py samples\fleurs\ta\10015420708072669120.wav --lang ta
```

- Unit tests: `tests/unit/` (metrics incl. Tamil combining marks, offline guard, engine helpers, audio decode +
  ffmpeg hardening, service, UI helpers).
- Integration: `tests/integration/` (real engine, real FLEURS clips, auto LID, saving, error paths).
- E2E: `tests/e2e/test_ui_e2e.py` (real server + Chromium; en + ta uploads, LID, timestamps, zero external
  requests, zero console errors).
- Locked dependency snapshot: `requirements.lock.txt` (full `pip freeze` of the working venv).

## Known limitations

- **Batch, not streaming.** The whole file is decoded, then pushed in 5 s chunks; no live streaming API.
- **One language per run.** Mixed-language audio within one file is not supported by the model.
- **Tamil specifics.** Model output ends with ASCII `.'` (punctuation is stripped for WER/CER). Word spacing
  varies (joined/split compounds), so WER overstates errors; CER is the better guide. Tamil scripts render in
  the browser, but Windows consoles may need UTF-8 (`smoke_asr.py` reconfigures its stdout).
- **Only en/ta evaluated.** `ru/uk/te/kn/ml` are available in the same packs but untested here.
- **Real microphone capture** in the browser has not been exercised by automated tests (file upload path is).
- **Long-form paragraphing** (`tinypar.tpar`, newline insertion beyond ~300 chars) is loaded but not verified
  on long recordings; short-clip transcriptions are identical with/without it.
- **Gradio console warnings.** Headless Chromium may log two benign `warning: Method not implemented.` lines
  from the audio waveform component; no console errors are emitted.
- **Security posture is single-user local.** The loopback API has no authentication; do not bind/port-forward
  it. See `docs/SECURITY_REPORT.md`.
- **Upstream advisory.** `pip-audit` flags Pillow 13.0.0 (`CVE-2026-137940`, ImageMath divide overflow, no fix
  at audit time) pulled transitively by Gradio; this app has no image input path. Re-check on dependency bumps.

## Documentation

- `docs/PLAN.md` - goal, architecture, decisions, risks.
- `docs/PROGRESS.md` - done / next / known issues and gate results.
- `docs/MODEL_NOTES.md` - model files, hashes, licenses, evaluation and benchmark numbers.
- `docs/SECURITY_REPORT.md` - threat model, controls, probe evidence, residual risks.

## Licenses and attribution

- TinyASR runtime/models: Apache-2.0 (`TelegramMessenger/TinyASR`, `dkaraush/tinyasr`).
- Silero VAD: MIT. FLEURS: CC-BY-4.0. Test audio fixtures mirrored by `abishek-aiml/ada-tamil-asr-bench`
  (mixed-open; test fixtures only). Details in `docs/MODEL_NOTES.md`.
- Python deps: numpy BSD-3-Clause, gradio Apache-2.0, huggingface_hub Apache-2.0 (download only), pytest MIT,
  ruff MIT, playwright Apache-2.0, pytest-playwright Apache-2.0.
- `tools/ffmpeg/bin/ffmpeg.exe` is an external GPL build (gyan.dev full build, invoked as a separate process,
  not linked) copied from the machine's existing install; keep its license in mind if redistributing.
