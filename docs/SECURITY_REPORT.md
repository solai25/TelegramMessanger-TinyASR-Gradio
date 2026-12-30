# SECURITY_REPORT - TinyASR Local

Date: 2026-12-30. Scope: `app/`, `scripts/`, `tests/`, batch files, runtime artifacts in `tools/`, `models/`.
Threat model: single user on their own Windows PC. Attackers of interest: (a) malicious audio files or
filenames fed to the UI, (b) malicious web pages in the user's browser trying to reach the local server,
(c) supply-chain risk from downloaded models/dependencies, (d) other LAN devices if the app were exposed.

## 1. Attack surface

| Surface | Exposure | Notes |
|---|---|---|
| Gradio UI + HTTP API | `127.0.0.1:7860` (env `TINYASR_PORT`), no auth | `/transcribe` is a public named endpoint; queue concurrency 1, max 16 |
| Audio upload / microphone | Gradio upload up to 500 MB, any container ffmpeg can decode | path passed to native ffmpeg as argv element |
| Language / beam parameters | UI controls and public API JSON | validated in service/engine |
| ffmpeg subprocess | `tools/ffmpeg/bin/ffmpeg.exe` (GPL full build) | native parser for untrusted files; not covered by Python socket guard |
| Model loading | `.gz` archives under `models/...` -> gunzip to `cache/unpacked/` -> ctypes DLL | no pickle/torch/hub loading |
| File serving | Gradio `/gradio_api/file=` | `allowed_paths` limited to `samples/`, `outputs/`, `cache/gradio` |
| Files written | `outputs/transcripts/YYYY-MM-DD/`, `cache/unpacked/`, `cache/gradio/`, `logs/` | unique names (timestamp + 6 hex chars), JSON/TXT sidecar |
| Setup/download scripts | network only while user runs them | allowlisted files, pinned revisions, SHA-256 verify |
| Secrets | none | no API keys/tokens anywhere; logs scanned |

## 2. Controls and verification

### 2.1 Network isolation (offline at runtime)
- `app/utils/offline_guard.py` patches `socket.socket.connect` and `connect_ex` once, allowing only
  `localhost`, `127.0.0.1`, `::1`, loopback addresses (`ipaddress.is_loopback`), empty host and AF_UNIX.
  Wildcard addresses (`0.0.0.0`, `::`) are explicitly **not** allowed. Installed at the top of
  `app/ui/gradio_app.py` (before Gradio is imported) and in the CLI entrypoints `scripts/smoke_asr.py`,
  `scripts/evaluate_fleurs.py`, `scripts/benchmark.py`.
- `app/config.py:apply_env()` forces all caches (`HF_HOME`, `HF_HUB_CACHE`, `GRADIO_TEMP_DIR`, `PIP_CACHE_DIR`,
  `PLAYWRIGHT_BROWSERS_PATH`, ...) inside the project and sets offline/telemetry-off env vars
  (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `GRADIO_ANALYTICS_ENABLED=False`, `HF_HUB_DISABLE_TELEMETRY=1`,
  `DO_NOT_TRACK=1`, `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`, ...).
- `scripts/check_offline.py` (part of `run_tests.bat`) statically scans `app/`:
  - bans imports: `requests, httpx, urllib, urllib3, http, aiohttp, socket (except offline_guard), ftplib,
    smtplib, websockets, websocket, openai, anthropic, huggingface_hub, transformers, torch, webbrowser,
    paramiko, boto3`;
  - `subprocess` only in `app/core/audio.py`; `gradio` only in `app/ui/gradio_app.py`;
  - bans text `https://`, `huggingface.co`, `from_pretrained`, `snapshot_download`, `share=True`, `0.0.0.0`,
    `hf_hub_download`, `local_files_only=False`;
  - requires `install_offline_guard()`, `server_name="127.0.0.1"`, `share=False` in the UI;
  - allowlists network-capable scripts: `download_model.py` (`huggingface_hub`), `download_samples.py`
    (`urllib`), `setup_rust.ps1`, `setup_ffmpeg.ps1`, `setup_e2e.ps1`, `setup.bat`.
  Current result: **PASS** (14 app files scanned; no violations).
- Browser proof: `tests/e2e/test_ui_e2e.py` intercepts every request in Chromium and aborts non-loopback URLs.
  The en and ta flows pass with `external_requests == []` and zero console errors.

### 2.2 Loopback binding and cross-origin access
- `demo.launch(server_name="127.0.0.1", server_port=port, share=False, ...)`. Runtime check with
  `Get-NetTCPConnection -State Listen`: only `127.0.0.1:<port>` listens.
- Gradio 6.34.0's `CustomCORSMiddleware` (`gradio/route_utils.py`) restricts localhost hosts. Probed with
  `Origin: http://evil.example` against the running app:
  - `GET /gradio_api/info` -> 200 but **no** `Access-Control-Allow-Origin` header (only
    `Access-Control-Allow-Credentials: true`), so a foreign page cannot read the response;
  - `OPTIONS /gradio_api/call/transcribe` (preflight, `Access-Control-Request-Method: POST`) -> 200 with
    allow-methods/headers but **no** `Access-Control-Allow-Origin`, so the browser blocks the JSON POST;
  - `GET /` -> 200 with no `Access-Control-Allow-Origin`.
- The API is unauthenticated by design (single-user loopback). Any **local process** can call it; a
  non-browser client can still POST directly. Do not expose the port or set `TINYASR_PORT` behind a proxy.

### 2.3 Upload limits, input validation, ffmpeg hardening
- Limits: `MAX_UPLOAD_BYTES = 500 MiB` (checked in `validate_audio_file` and Gradio `max_file_size="500mb"`),
  `MAX_AUDIO_SECONDS = 1800` (ffmpeg `-t 1800` and `TinyAsrEngine._check_audio` rejects longer arrays),
  ffmpeg timeout 900 s, `MAX_WORDS = 200_000` drain guard, `MAX_BEAM = 8` clamp, Gradio queue `max_size=16`.
- `app/core/audio.py` uses only the project-local `tools/ffmpeg/bin/ffmpeg.exe` (no PATH lookup, fails closed
  if missing), fixed argv list (no shell), `-nostdin`, `-vn -sn -dn`, stdout pipe for f32le PCM, 16 kHz mono.
- **Fix applied during review:** added `-protocol_whitelist file,pipe` before `-i`. Without a whitelist, a
  crafted playlist uploaded as audio (e.g. HLS `.m3u8` referencing `https://...`) makes the native ffmpeg
  process try to open remote URLs, bypassing the Python socket guard. Verified: the playlist probe fails with
  `Protocol 'https' not on whitelist 'file,pipe'` / decode error; concat demuxer rejects remote file names.
  Encoded mp3/ogg/m4a/flac/opus still decode. Regression tests:
  `tests/unit/test_audio.py::test_ffmpeg_invocation_is_hardened`,
  `::test_ffmpeg_missing_fails_closed`, `::test_playlist_input_fails_closed`,
  `::test_decode_common_compressed_formats`.
- Language codes are checked against the known catalog (`en, ta, ru, uk, te, kn, ml`) in the engine; unknown
  languages return a clean error. `beam` accepts int/numeric str; invalid/<=0 falls back to 4, >8 is clamped
  (`tests/integration/test_engine.py::test_beam_is_clamped_and_garbage_beams_fall_back`).
- `nan`/`inf` samples are sanitized to finite float32 before entering native code (`_check_audio`).

### 2.4 Model loading and supply chain
- Models come only from `models/TelegramMessenger__TinyASR/models/*.gz` at pinned revision
  `0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239`. `scripts/download_model.py` uses an allowlist of 5 model files +
  `LICENSE`/`README.md` (never `train/`, `checkpoints/`), with `local_dir` inside the project and `--verify`
  SHA-256 comparison against HF LFS digests (all 5 verified; recorded in `MODEL_MANIFEST.json`).
- No pickle/torch `.ckpt`/`.bin` deserialization; `tinylid.bin` is loaded by the Rust C API (`tinylid_load`),
  `.tzf`/`.tpar`/`.onnx` are read by the vendored Rust library / VAD implementation. No `trust_remote_code`.
- The Rust runtime is vendored at pinned commit `c2e03f26...`; the build has zero external crates, so
  `scripts/build_native.py` needs no network. Project-local Rust toolchain lives in `tools/rust`.
- Pinned top-level Python deps (`requirements.txt`, `requirements-dev.txt`, `requirements-download.txt`,
  full `requirements.lock.txt`); dev-only tools (`huggingface_hub`, `pytest`, `ruff`, `playwright`) are not
  imported by `app/`.
- Project isolation: downloads/caches/venv/toolchain/ffmpeg all live inside `D:\Ai_Apps\TinyASR`. Fixed during
  review: `scripts/setup_ffmpeg.ps1` fallback download used `%TEMP%`; it now uses `cache\ffmpeg_dl` and deletes
  the archive after copying. `scripts/download_samples.py` now queries the pinned commit tree instead of `main`.

### 2.5 Output handling / XSS
- Transcripts are plain text returned to a Gradio `Textbox` (React escapes text); word timings go to a
  structured `Dataframe`; run metadata goes to a `JSON` component.
- **Fix applied during review:** error strings can echo filenames/paths. They are now escaped with
  `_md_escape()` (`html.escape` + newline collapse) before being placed in Markdown, and Markdown components
  use `sanitize_html=True`. Tests: `tests/unit/test_ui_helpers.py::test_md_escape_neutralizes_html_and_newlines`,
  `::test_run_transcription_error_message_is_escaped`.
- File serving: `allowed_paths = [samples/, outputs/, cache/gradio]`. Probed `/gradio_api/file=`:
  `app/config.py` -> 403, `C:/Windows/win.ini` -> 403, `logs/app.log` -> 403, an allowed file under
  `outputs/eval/` -> 200.

### 2.6 Files, logs, secrets
- Saved transcripts use unique names (`YYYYMMDD-HHMMSS_<lang>_<6 hex>.json` + `.txt`) and never overwrite
  existing files. `outputs/`, `models/`, `samples/` are never deleted by app code.
- Logs (`logs/app.log`) contain paths, timings and error messages only; regex scan for token/password/secret
  patterns in `app/`, `scripts/`, `tests/` and `logs/app.log` found no secrets (only `secrets.token_hex`
  helper usage). `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` prevents accidental use of user tokens.
- No `.env`, no credentials in the repository. `.gitignore` excludes `.venv/`, `tools/`, `models/`,
  `samples/fleurs/`, `cache/`, `logs/`, `outputs/transcripts/` and the stale evaluation file. The upstream
  `vendor/tinyasr/.git` was moved out to untracked `cache/vendor_tinyasr.git` before the first commit so the
  pinned upstream source is committed as regular files.

### 2.7 Automated checks run

| Check | Result |
|---|---|
| `scripts/check_offline.py` | PASS - 14 app files, no violations |
| `ruff check app scripts tests` (select `E,F,I,B,UP,S,SIM,C4`, bandit `S` rules on) | PASS |
| `pytest` (unit + integration + e2e) | PASS - see `docs/PROGRESS.md` for count |
| `pip-audit` (82 installed packages, network advisory DB) | 1 finding: Pillow 13.0.0 - see below |
| `detect-secrets` / `gitleaks` | not installed; substituted regex scan (no hits) |
| `pip-licenses` | not installed; licenses collected from package metadata manually (see `docs/MODEL_NOTES.md`) |
| Gradio CORS + file-serving probes | as described above (no ACAO for foreign origins; 403 outside allowed paths) |
| Socket-blocked unit tests (`pytest --disable-socket`) | not run (plugin not installed); loopback guard is covered by `tests/unit/test_offline_guard.py` and static audit |

### 2.8 Dependency advisory (open, external)

`pip-audit` on 2026-12-30: **`pillow 13.0.0` - `CVE-2026-137940` / `GHSA-rr9w-vmjp-9cg9`**, no fixed version
listed at audit time. Description: `ImageMath` integer `DIV`/`MOD` guard against zero divisor but not
`INT32_MIN / -1`, which raises a hardware divide exception (crash) on a crafted mode-`I` image.
- Pillow is pulled in transitively by Gradio. This app has **no image input path**: uploads are audio files
  decoded through ffmpeg; the UI has no image component. A crafted file reaching Pillow `ImageMath` would
  require code paths the app never invokes, so practical exposure is low.
- `pillow==13.0.0` is pinned in `requirements.lock.txt`; re-run `pip-audit` and bump Pillow/Gradio when a fix
  ships. Audit JSON kept at `cache/pip_audit.json`.

## 3. Residual risks

1. **Unauthenticated loopback API.** Any program running as the same user (or any browser page that finds a
   CORS bypass in Gradio) could queue transcription jobs. Local-only single-user posture; never bind 0.0.0.0
   or expose via tunnel/proxy.
2. **Native parsers on untrusted input.** ffmpeg (large GPL C codebase) and the vendored Rust audio/model
   parsers process untrusted audio. The protocol whitelist blocks remote fetches, but memory-safety bugs in
   native decoders remain a theoretical risk; keep ffmpeg/DLL updated if the threat model changes.
3. **Resource use.** A local caller can upload 500 MB / 30 min files repeatedly; queue is capped (16) and jobs
   serialize, but each job holds decoded float32 audio (30 min ~= 115 MB) in RAM. Acceptable locally.
4. **Runtime re-verification.** Model hashes are verified at download (`download_model.bat --verify`), not
   re-hashed on every launch; an attacker who can modify `models/` already has local write access.
5. **Gradio/Gradio_client surface.** Large third-party dependency (`gradio 6.34.0` brings FastAPI, uvicorn,
   pandas, Pillow, etc.). Version is pinned; re-audit on every upgrade.
6. **FFmpeg license.** The project-local ffmpeg build is GPLv3 (`--enable-gpl --enable-version3`). It is
   invoked as a separate executable (not linked); redistribution of the binary carries GPL obligations.
