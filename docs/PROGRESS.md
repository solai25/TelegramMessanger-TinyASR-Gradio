# PROGRESS - TinyASR local (English + Tamil)

Updated: 2026-12-30. Status: **complete and usable offline**. Cold-start instructions are in `README.md`.

## Done

- Scaffolded `D:\Ai_Apps\TinyASR`: `app/`, `scripts/`, `tests/`, `docs/`, `tools/`, `models/`, `samples/`,
  `cache/`, `outputs/`, `logs/`, batch files, pinned requirements, `requirements.lock.txt`, `pyproject.toml`.
- Project-local `.venv` (Python 3.12.4): numpy 2.6.0, gradio 6.34.0; dev: pytest 9.2.0, ruff 0.17.8,
  playwright 1.66.1, pytest-playwright 0.10.0, huggingface_hub 2.8.0 (download script only).
- Project-local Rust 1.101.0 (`tools/rust`, GNU host); vendored `dkaraush/tinyasr` at `c2e03f26...`
  (`vendor/tinyasr`, sparse); `Cargo.toml` patched for `cdylib`; built `tools/native/tinyasr.dll`
  (2,365,816 B, C API v10, exports verified) via `scripts/build_native.py`.
- Project-local ffmpeg 7.0.2 full build in `tools/ffmpeg/bin/ffmpeg.exe` (copied from the machine's install;
  `scripts/setup_ffmpeg.ps1` fallback downloads into `cache/ffmpeg_dl` and cleans up).
- Models at pinned HF revision `0b8ad96c...` in `models/TelegramMessenger__TinyASR/`:
  `en-ru-uk.tzf.gz`, `ta-te-kn-ml.tzf.gz`, `silero_vad.onnx.gz`, `tinylid.bin.gz`, `tinypar.tpar.gz`
  (78.68 MB verified SHA-256, `MODEL_MANIFEST.json`), plus LICENSE/README. Unpacked once to `cache/unpacked/`.
- 12 FLEURS test clips (6 en, 6 ta, 123.2 s) + references in `samples/fleurs/manifest.json`.
- App implemented: `config.py`, `core/ffi.py`, `core/engine.py`, `core/audio.py`, `core/metrics.py`,
  `services/transcriber.py`, `ui/gradio_app.py`, `utils/offline_guard.py`, `utils/logging_setup.py`.
- Security review fixes: ffmpeg `-protocol_whitelist file,pipe` + project-local binary only; Markdown
  error escaping (`_md_escape`) + `sanitize_html=True`; beam clamp (`MAX_BEAM = 8`); pinned sample tree
  listing; project-local ffmpeg fallback download dir.
- Batch files: `setup.bat`, `download_model.bat`, `run.bat`, `run_tests.bat` (all executed successfully).
- Tests: 60 total - unit 41 (`tests/unit/`), integration 16 (`tests/integration/`), e2e 3
  (`tests/e2e/test_ui_e2e.py` with Playwright Chromium in `cache/playwright/`).
- Docs: `README.md`, `docs/PLAN.md`, `docs/MODEL_NOTES.md`, `docs/SECURITY_REPORT.md`, this file.

## Final quality gate (2026-12-30)

| Check | Result |
|---|---|
| `run_tests.bat` | exit 0: offline audit OK (14 app files), environment OK, ruff OK, pytest **60 passed** in ~13 s |
| `ruff check app scripts tests` (`E,F,I,B,UP,S,SIM,C4`) | All checks passed |
| `ruff format --check app scripts tests` | 32 files already formatted |
| `scripts/check_offline.py` | OK; allowlisted network scripts: `download_model.py`, `download_samples.py`, `setup.bat`, `setup_*.ps1` |
| `scripts/smoke_asr.py` English `--lang auto` | `en p=0.933`, transcript matches expected text; saved JSON under `outputs/transcripts/2026-12-30/` |
| `scripts/smoke_asr.py` Tamil `--lang ta` | RTF 0.0217, 12 words, Tamil text correct (UTF-8 stdout), saved |
| `scripts/evaluate_fleurs.py` | en WER 9.70% / CER 5.42% / RTF 0.0093; ta WER 22.47% / CER 2.49% / RTF 0.0216; LID 12/12 |
| `scripts/benchmark.py` | 16 configs (threads 1/2/4/8 x beam 1/4) saved to `outputs/benchmarks/` |
| `run.bat` (port 7877, `TINYASR_INBROWSER=0`) | HTTP 200 on `http://127.0.0.1:7877/`; process cleanly stopped afterwards |
| Loopback listen probe | only `127.0.0.1` bound (`Get-NetTCPConnection`) |
| CORS probe (`Origin: http://evil.example`) | no `Access-Control-Allow-Origin` on `/`, `/gradio_api/info`, preflight `/gradio_api/call/transcribe` |
| File-serving probe `/gradio_api/file=` | `app/config.py`, `logs/app.log`, `C:\Windows\win.ini` -> 403; allowed `outputs/eval/...json` -> 200 |
| Secret scan (app, scripts, tests, logs; token/password regexes) | 0 hits |
| `pip-audit` (82 packages) | 1 open finding: Pillow 13.0.0 `CVE-2026-137940` (no fix at audit time; not reachable, no image path) |

## Measured results summary

| | English | Tamil |
|---|---|---|
| Clips / audio | 6 / 62.34 s | 6 / 60.90 s |
| WER / CER | 9.70% / 5.42% | 22.47% / 2.49% |
| RTF / speed (threads 4, beam 4) | 0.0093 / 108x | 0.0216 / 46x |
| tinylid accuracy | 6/6 | 6/6 |

Valid evaluation JSON: `outputs/eval/fleurs_eval_20261230-100210_5d82.json`.
**Do not use** `outputs/eval/fleurs_eval_20261230-095215_0349.json` (pre-fix metrics stripped Tamil combining
marks; see `docs/MODEL_NOTES.md`).

## Next (optional)

- Test a real microphone recording in a desktop browser (automated e2e covers file upload only).
- Verify long-form paragraphing (`tinypar.tpar`) on recordings > 300 characters / multi-paragraph audio.
- Evaluate `ru`, `uk`, `te`, `kn`, `ml` on native speech if those languages are needed.
- Bump Pillow/Gradio when a fix for `CVE-2026-137940` is released; re-run `pip-audit`.
- Install with `setup.bat` on a second machine / Python 3.10-3.11 if portability matters (only 3.12.4 tested);
  `setup_ffmpeg.ps1`'s download fallback was not exercised here (system ffmpeg was copied instead).
- Optional: Tamil spacing normalization for word-level matching, if downstream matching needs lower WER than
  the raw segmentation gives.

## Known issues / limitations

- Tamil model output ends with ASCII `.'` (model behaviour; stripped for scoring).
- Tamil word boundaries vary (joined/split compounds): raw WER ~22% while CER ~2.5%.
- Headless Chromium logs two benign `warning: Method not implemented.` console warnings (no errors).
- Single language per run; batch per-file transcription (no streaming API); Gradio queue concurrency 1.
- Gradio/Audio component: microphone and long-form paragraphing untested automatically.
- `scripts/check_env.py` prints "System ffmpeg on PATH" even though it resolves to the project-local copy
  (because `apply_env()` prepends `tools\ffmpeg\bin` to PATH) - wording only.
- `MODEL_MANIFEST.json` shows `verified: false` for `LICENSE`/`README.md` because they are not LFS files (no
  upstream SHA-256 to compare); their local SHA-256 is recorded.
- Pillow advisory as above; ffmpeg build is GPLv3 (external process, not linked).
- Git repo at project root (branch `main`, private GitHub `solai25/TelegramMessanger-TinyASR-Gradio`, formerly `TinyASR`). Tracked: source, docs, tests, batch files,
  `vendor/tinyasr/` snapshot (patched `Cargo.toml`; nested `.git` moved to untracked `cache/vendor_tinyasr.git`).
  Ignored: `.venv/`, `tools/`, `models/`, `samples/fleurs/`, `cache/`, `logs/`, `outputs/transcripts/`.

## Session notes

- No network is needed for `run.bat`, `run_tests.bat`, or any `app/` code path.
- `cache/playwright/chromium-1260` is required for the e2e test (`scripts/setup_e2e.ps1` reinstalls it).
- `scripts/download_model.py --verify` can be re-run online to re-check hashes; `cache/pip_audit.json` holds
  the security audit output.
- Console output is ASCII except `scripts/smoke_asr.py`, which switches its own stdout to UTF-8 for Tamil.
