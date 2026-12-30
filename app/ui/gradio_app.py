"""Local-only Gradio UI for TinyASR: English + Tamil (plus the other languages in the packs).

Run:  .venv\\Scripts\\python.exe -m app.ui.gradio_app      (or run.bat)
Binds 127.0.0.1 only; share=False; outbound sockets blocked by offline_guard.
"""

from __future__ import annotations

from app import config

config.apply_env()

import html  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402

from app.utils.offline_guard import install as install_offline_guard  # noqa: E402

install_offline_guard()

from app.utils.logging_setup import setup_logging  # noqa: E402

setup_logging()

import gradio as gr  # noqa: E402

from app.services.transcriber import AUTO_CODE, TranscriptionService  # noqa: E402

log = logging.getLogger(__name__)
service = TranscriptionService()


def _examples(per_language: int = 2) -> list[list[str]]:
    manifest = config.SAMPLES / "manifest.json"
    if not manifest.exists():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out: list[list[str]] = []
    for lang in ("en", "ta"):
        count = 0
        for sample in data.get("samples", []):
            if sample.get("language") != lang:
                continue
            path = config.SAMPLES / sample["file"]
            if path.exists():
                out.append([str(path), lang])
                count += 1
                if count >= per_language:
                    break
    return out


def _md_escape(text: object) -> str:
    """Escape untrusted text (error messages may echo a filename) before putting it in Markdown."""
    return html.escape(str(text), quote=False).replace("\r", " ").replace("\n", " ")


def run_transcription(
    audio_path: str | None, language_code: str | None, beam: int | float | str = config.DEFAULT_BEAM
) -> tuple[str, str, list[list], dict]:
    if not audio_path:
        return (
            "**No audio yet.** Upload a file, record with the microphone, or pick an example.",
            "",
            [],
            {"ok": False, "error": "no audio"},
        )
    try:
        beam_int = int(beam)
    except (TypeError, ValueError):
        beam_int = config.DEFAULT_BEAM
    result = service.transcribe_file(audio_path, language=language_code or AUTO_CODE, beam=beam_int, save=True)
    if not result.get("ok"):
        return (
            f"**Error:** {_md_escape(result.get('error', 'unknown error'))}",
            "",
            [],
            result.get("lid") or {"ok": False, "error": result.get("error")},
        )
    lid = result.get("lid") or {}
    conf = f" · tinylid confidence {lid['probability'] * 100:.0f}%" if lid else ""
    speed = f" · {result['speedup']}x realtime" if result.get("speedup") else ""
    status = (
        f"**Language:** {result['language_label']}{conf}  \n"
        f"**Audio:** {result['duration_s']:.2f} s · **Decode:** {result['elapsed_s']:.2f} s{speed} · "
        f"**Beam:** {result['beam']} · **Threads:** {result['threads']}  \n"
        f"**Words:** {len(result['words'])} · **Saved:** `{result.get('saved')}`"
    )
    rows = [[w["start"], w["end"], w["text"]] for w in result["words"]]
    lid_payload = {
        "language": result["language"],
        "language_label": result["language_label"],
        "requested": result["language_requested"],
        "tinylid_probability": lid.get("probability"),
        "tinylid_top": lid.get("top", []),
        "pack_id": result["pack_id"],
        "beam": result["beam"],
        "threads": result["threads"],
    }
    return status, result["text"], rows, lid_payload


def build_app() -> gr.Blocks:
    status = service.status()
    if status["ready"]:
        banner = (
            "**Ready (offline).** Models: `en-ru-uk` (English, Russian, Ukrainian) and "
            "`ta-te-kn-ml` (Tamil, Telugu, Kannada, Malayalam). Audio is decoded with the project-local "
            "ffmpeg; nothing leaves this machine."
        )
    else:
        missing = "\n".join(f"- `{item}`" for item in status["missing"])
        banner = (
            f"**Setup incomplete.** Missing local files:\n{missing}\n\n"
            "Run `setup.bat` (builds the DLL, installs deps) and `download_model.bat` while online."
        )

    with gr.Blocks(title="TinyASR Local - English & Tamil") as demo:
        gr.Markdown(
            "# TinyASR Local\nOn-device INT4 speech recognition for **English** and **Tamil** "
            "(plus Russian, Ukrainian, Telugu, Kannada, Malayalam from the same two model packs). "
            "CPU-only, no network."
        )
        gr.Markdown(banner, elem_id="setup-banner", sanitize_html=True)
        with gr.Row():
            with gr.Column(scale=5):
                audio_in = gr.Audio(
                    sources=["upload", "microphone"],
                    type="filepath",
                    format="wav",
                    label="Audio file or microphone recording (any ffmpeg format, max 30 min)",
                    elem_id="audio-input",
                )
                lang_in = gr.Dropdown(
                    choices=service.language_choices(),
                    value=AUTO_CODE,
                    label="Language (one per recognition; Auto uses tinylid)",
                    elem_id="language",
                )
                beam_in = gr.Radio(
                    choices=[("Beam 4 (default, most accurate)", 4), ("Beam 1 (greedy, fastest)", 1)],
                    value=config.DEFAULT_BEAM,
                    label="Full-context beam width",
                    elem_id="beam",
                )
                btn = gr.Button("Transcribe", variant="primary", elem_id="transcribe-btn")
                examples = _examples()
                if examples:
                    gr.Examples(
                        examples=examples, inputs=[audio_in, lang_in], label="FLEURS test clips (English, Tamil)"
                    )
            with gr.Column(scale=6):
                status_out = gr.Markdown(
                    "Ready. Upload audio or pick an example, then press **Transcribe**.",
                    elem_id="status",
                    sanitize_html=True,
                )
                text_out = gr.Textbox(label="Transcript", lines=6, elem_id="transcript")
                words_out = gr.Dataframe(
                    headers=["Start (s)", "End (s)", "Word"],
                    datatype=["number", "number", "str"],
                    label="Word timestamps",
                    interactive=False,
                    wrap=True,
                    elem_id="words",
                )
                lid_out = gr.JSON(label="Language ID + run details", elem_id="lid")

        btn.click(
            run_transcription,
            inputs=[audio_in, lang_in, beam_in],
            outputs=[status_out, text_out, words_out, lid_out],
            api_name="transcribe",
        )
    return demo


def main() -> None:
    port = int(os.environ.get("TINYASR_PORT", "7860"))
    inbrowser = os.environ.get("TINYASR_INBROWSER", "1") == "1"
    demo = build_app()
    # One transcription at a time: each TinyASR run already uses the thread pool, and serializing
    # keeps native calls on one code path (queue entries wait, max_size caps memory).
    demo.queue(default_concurrency_limit=1, max_size=16)
    theme = gr.themes.Base(
        font=["system-ui", "Segoe UI", "Arial", "sans-serif"],
        font_mono=["Consolas", "Courier New", "monospace"],
    )
    log.info("starting Gradio UI on http://127.0.0.1:%d (inbrowser=%s)", port, inbrowser)
    demo.launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        inbrowser=inbrowser,
        show_error=True,
        allowed_paths=[str(config.SAMPLES), str(config.OUTPUTS), str(config.CACHE / "gradio")],
        max_file_size="500mb",
        theme=theme,
        footer_links=[],
        quiet=False,
    )


if __name__ == "__main__":
    main()
