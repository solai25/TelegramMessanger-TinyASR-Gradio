# MODEL_NOTES - TinyASR runtime models, evaluation, benchmarks

## Source and provenance

| Item | Value |
|---|---|
| Model repo | `TelegramMessenger/TinyASR` (Hugging Face, pipeline `automatic-speech-recognition`) |
| Pinned revision | `0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239` |
| Model license | Apache-2.0 (`LICENSE` downloaded alongside) |
| Runtime library | `github.com/dkaraush/tinyasr` (Rust, Apache-2.0), vendored at commit `c2e03f26442ab2e4b9e14c3919a85eede2f86d84` |
| Vendored tree | `vendor/tinyasr/` (source snapshot: `src/`, `include/`, `web/`, `Cargo.toml`, `Cargo.lock`, `LICENSE`, `README.md`; upstream `.git` removed for publishing, copy kept locally in untracked `cache/vendor_tinyasr.git`) |
| Build change | `vendor/tinyasr/Cargo.toml` patched `crate-type = ["rlib", "staticlib"]` -> `["cdylib", "rlib", "staticlib"]` (`scripts/build_native.py` re-applies it idempotently; `cargo rustc -- --crate-type cdylib` did not yield a DLL) |
| Native artifact | `tools/native/tinyasr.dll` (2,365,816 bytes), C API `tinyasr_version() == 10`, exports checked (`tinyasr_load_file`, `tinyasr_file_new`, `tinylid_load`, `tinylid_detect`, ...) |
| Toolchain | Rust 1.101.0, host `x86_64-pc-windows-gnu`, project-local in `tools/rust/{rustup,cargo}`; crate has zero external dependencies (build is offline) |
| Download script | `scripts/download_model.py` (allowlisted files only, `--verify` checks LFS SHA-256, writes `MODEL_MANIFEST.json`) |

HF `google/fleurs` contains ~11 GB of `train/` and `checkpoints/` blobs; the downloader never touches them.

## Runtime files (all verified against HF LFS SHA-256)

Location: `models/TelegramMessenger__TinyASR/models/`. Full hashes are in `MODEL_MANIFEST.json`.

| File | Compressed size | SHA-256 | Languages / role |
|---|---|---|---|
| `en-ru-uk.tzf.gz` | 33,400,935 B (33.40 MB) | `5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53` | en, ru, uk recognizer (INT4 pack) |
| `ta-te-kn-ml.tzf.gz` | 38,749,394 B (38.75 MB) | `650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853` | ta, te, kn, ml recognizer (INT4 pack) |
| `silero_vad.onnx.gz` | 1,936,861 B (1.94 MB) | `4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13` | Silero VAD for speech trimming / LID gating |
| `tinylid.bin.gz` | 3,877,996 B (3.88 MB) | `40237963d6012b31ac8a62a3efe887f0a1a1a07ed6dd99bf0b3e48b739029876` | spoken language ID, 79 classes |
| `tinypar.tpar.gz` | 714,826 B (0.71 MB) | `cc84c450dd4e4fd84932e09f1e4154cced22ce2026a2e949d26ceeca072a4d50` | paragraphing model |

Total verified model payload: 78.68 MB (78.72 MB including `LICENSE` and `README.md`; those two are not LFS
files, so the manifest records their local SHA-256 with `verified: false` = "no upstream LFS digest to compare").

Notes:
- `en-es-it-pt.tzf.gz` exists upstream but is es/it/pt only; English lives in `en-ru-uk.tzf.gz`.
- At first use the app gunzips each archive once into `cache/unpacked/` (temp file + atomic replace):
  `en-ru-uk.tzf` 38,257,705 B, `ta-te-kn-ml.tzf`, `silero_vad.onnx`, `tinylid.bin`, `tinypar.tpar`.
- Loading needs no network and no decompression library beyond Python's `gzip`.

## Test data (evaluation and UI examples)

- 12 real FLEURS test clips: 6 Tamil (`ta_in`) + 6 English (`en_us`), total 123.2 s (60.9 s ta, 62.3 s en),
  stored under `samples/fleurs/{ta,en}/` with `manifest.json` (references + source URLs).
- Transcripts: `google/fleurs` revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`, `data/<lang>/test.tsv`
  (normalized `transcription` column used as reference).
- Per-file WAVs: `abishek-aiml/ada-tamil-asr-bench` revision `6384a9871554b30f65ba3091e86df2c2996cac19`,
  directories `data/ta_fleurs` and `data/en_fleurs` (filenames match FLEURS ids). That repo mirrors FLEURS
  audio; used as pinned test fixtures only, never by the app at runtime.
- FLEURS is CC-BY-4.0 (Google / FLEURS authors). Check the ADA benchmark repo's own terms before
  redistributing the mirrored WAVs.

## Evaluation (FLEURS, beam 4, threads 4, CPU, 2026-12-30)

Source: `outputs/eval/fleurs_eval_20261230-100210_5d82.json` (`scripts/evaluate_fleurs.py`).
Scoring: `app/core/metrics.py` - NFC, lowercase, keep Unicode letters/marks/digits (Tamil vowel signs are
combining marks category `M*` and must be preserved), punctuation/symbols become spaces, collapse whitespace;
CER drops spaces. Levenshtein error rate = errors / reference units, aggregated over all clips per language.

| Language | Clips | Audio | Word errors | WER | Char errors | CER | RTF | Speed | LID (tinylid) |
|---|---|---|---|---|---|---|---|---|---|
| English (`en`) | 6 | 62.34 s | 13 / 134 | **9.70%** | 37 / 683 | **5.42%** | 0.0093 | 108x realtime | 6 / 6 |
| Tamil (`ta`) | 6 | 60.90 s | 20 / 89 | **22.47%** | 17 / 682 | **2.49%** | 0.0216 | 46x realtime | 6 / 6 |
| Both | 12 | 123.24 s | - | - | - | - | 0.0154 | 65x realtime | 12 / 12 |

### Per-clip results (same run)

| Lang | Clip | Duration | WER | CER |
|---|---|---|---|---|
| ta | `10015420708072669120` | 7.80 s | 30.8% | 7.69% |
| ta | `12654875785692597125` | 15.54 s | 0.0% | 0.0% |
| ta | `15246360601390463779` | 9.90 s | 31.2% | 3.03% |
| ta | `18238487740525218230` | 9.72 s | 14.3% | 0.0% |
| ta | `5027652697684824507` | 12.48 s | 42.9% | 4.08% |
| ta | `7863529300360644766` | 5.46 s | 0.0% | 0.0% |
| en | `1003119935936341070` | 10.56 s | 5.3% | 1.23% |
| en | `12570605547501325774` | 6.48 s | 29.4% | 16.87% |
| en | `15824575839049156888` | 7.44 s | 0.0% | 0.0% |
| en | `1963592535181342965` | 12.60 s | 0.0% | 0.0% |
| en | `4780196329895653733` | 12.72 s | 0.0% | 0.0% |
| en | `7489324500816890474` | 12.54 s | 25.0% | 15.07% |

### Comparison with upstream (same dataset family, very different sample size)

Upstream README benchmark table (FLEURS WER / CER): English **7.8 / 3.4**, Tamil **25.0 / 8.2**.

- Our 6-clip English WER (9.70%) is in the same range; CER is higher (5.42% vs 3.4%) because two clips carry
  most errors (halving the 6-clip sample would be misleading).
- Our Tamil WER (22.47%) is slightly better than upstream's 25.0% and CER (2.49%) much better than 8.2% -
  expected from a 6-clip subset plus our normalization (punctuation stripped, combining marks kept intact).
  These numbers are indicative only, not statistically comparable to the full FLEURS test sets.

### Tamil error analysis (why WER >> CER)

Almost all Tamil "word errors" in this sample are word-boundary differences, not misrecognitions:

- joined where the reference splits: `முட்டைக்கோஸ் சாற்றைப்` -> `முட்டைக்கோசாற்றைப்`,
  `இரு மொழி` -> `இருமொழி`, `தலை நகரம்` -> `தலைநகரம்`, `கலை அரங்குகள்` -> `கலையரங்குகள்`,
  `அணி இருப்பது` -> `அணியிருப்பது`, `தனித்துவக் கூறு` -> `தனித்துவக்கூறு`
- split where the reference joins: `புள்ளிவிவரத்தை` -> `புள்ளி விவரத்தை`
- phonetic/loanword spelling: `வேதியியல் ph` -> `வேதியியில் பிகச்`; one real substitution on clip
  `5027652697684824507` (`அருங்காட்சியகங்களின் வரிசையைக்` -> `அருங்காட்சியங்கங்களின் வரி செய்யக்`).

So the model's Tamil character accuracy is high; if word-level WER matters for downstream matching, consider
normalizing Tamil compound spacing or evaluating on CER.

### Model output quirks (verified)

- **Trailing `.'` on Tamil output.** Tamil transcripts genuinely end with ASCII `.'` (e.g.
  `... உருவாக்கலாம்.'`), identical with `use_para=True` and `use_para=False`. It is emitted by the model and
  ignored for WER/CER because punctuation is stripped.
- **Silence / non-speech.** `tinylid_detect` returns no language; transcription of silence returns empty text
  and no words. Auto mode reports "No speech detected (or the language is neither English nor Tamil)".
- **Automatic language ID** runs `tinylid_detect` restricted to candidates `en,ta` (plus VAD speech trimming);
  `probs` for the full 79-class head are exposed in the UI JSON (`lid` component) via `tinylid_predict`.
- **Paragraphing (`tinypar.tpar`)** is attached with `tinyasr_set_para_file`; on short clips it produced no
  visible difference. Newline insertion for >300-character transcripts was not verified (known issue).

### Important: stale first evaluation file

`outputs/eval/fleurs_eval_20261230-095215_0349.json` was produced before the metrics rewrite. The old regex
normalizer stripped Tamil combining vowel signs from both reference and hypothesis (ref words 295 vs the real
89; ref chars 403 vs 682), reporting a meaningless Tamil WER of 3.73%. It is kept for history only - do not cite
it. The regression test `tests/unit/test_metrics.py::test_tamil_vowel_signs_are_not_stripped` locks the fix.

## Latency benchmark (2026-12-30)

Source: `outputs/benchmarks/bench_20261230-095239_9cec.json` (`scripts/benchmark.py`: 3 timed runs medians,
separate short cold-load time). One clip per language: en `1003119935936341070` (10.56 s),
ta `10015420708072669120` (7.80 s). Beam 4, threads 4 is the app default.

| Threads | Beam | en median s | en RTF | en speed | ta median s | ta RTF | ta speed |
|---|---|---|---|---|---|---|---|
| 1 | 1 | 0.2468 | 0.0234 | 43x | 0.3773 | 0.0484 | 21x |
| 1 | 4 | 0.2933 | 0.0278 | 36x | 0.4412 | 0.0566 | 18x |
| 2 | 1 | 0.1015 | 0.0096 | 104x | 0.2536 | 0.0325 | 31x |
| 2 | 4 | 0.1378 | 0.0131 | 77x | 0.3282 | 0.0421 | 24x |
| 4 | 1 | 0.1099 | 0.0104 | 96x | 0.2073 | 0.0266 | 38x |
| 4 | 4 | 0.1149 | 0.0109 | 92x | 0.2719 | 0.0349 | 29x |
| 8 | 1 | 0.0863 | 0.0082 | 122x | 0.1157 | 0.0148 | 67x |
| 8 | 4 | 0.1058 | 0.0100 | 100x | 0.2833 | 0.0363 | 28x |

- Single-run single-clip numbers are noisy on a 32-logical-CPU machine; the 12-clip evaluation above is the
  more reliable figure (en RTF 0.0093, ta RTF 0.0216 at threads 4, beam 4).
- Cold load per pack: ~0.24-0.36 s (unpacked files, warm disk).
- Scaling beyond 4 threads is marginal / noisy for Tamil; the app keeps `threads = min(4, cpu_count)`.

## Memory, hardware, runtime

- CPU-only; no CUDA needed. Windows 10/11 x64.
- Roughly 120 MiB RAM per resident pack; both packs remain loaded after first use (cheap enough on 16-32 GB
  machines), plus tinylid (~4 MB file) and VAD (~2 MB). Peak process memory during the UI tests stayed in the
  low hundreds of MB.
- Default runtime: beam 4, threads = min(4, logical CPUs), chunk size 80,000 samples (5 s) pushed to the
  incremental file API, words drained as JSON after each chunk.
- Gradio queue: `default_concurrency_limit=1`, `max_size=16` (serializes native runs, caps queued work).

## Licenses

| Component | License | Notes |
|---|---|---|
| TelegramMessenger/TinyASR models (`*.tzf`, `tinylid.bin`, `tinypar.tpar`) | Apache-2.0 | repo `LICENSE` downloaded; repo README says models trained partly on YODAS v3 (CC BY 3.0) |
| dkaraush/tinyasr Rust library | Apache-2.0 | vendored `LICENSE` |
| Silero VAD (`silero_vad.onnx`) | MIT | redistributed inside the TinyASR repo |
| FLEURS test data | CC-BY-4.0 | references + audio; attribution required if redistributed |
| ADA Tamil ASR bench WAV mirror | mixed-open per upstream repo | test fixtures only |
| Rust toolchain (rustup/cargo) | MIT or Apache-2.0 | dev tool in `tools/rust` |
| ffmpeg 7.0.2 full build (gyan.dev) | GPL (build has `--enable-gpl --enable-version3`) | external executable in `tools/ffmpeg/bin`, run as separate process, not linked; check obligations before redistribution |
| Python packages | numpy BSD-3-Clause; gradio Apache-2.0; huggingface_hub Apache-2.0; pytest MIT; ruff MIT; playwright Apache-2.0; pytest-playwright Apache-2.0 | full transitive list in `requirements.lock.txt` |
