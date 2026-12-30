from __future__ import annotations

from pathlib import Path

import pytest

from app.ui import gradio_app


def test_md_escape_neutralizes_html_and_newlines() -> None:
    assert gradio_app._md_escape("<img src=x onerror=alert(1)>") == "&lt;img src=x onerror=alert(1)&gt;"
    assert gradio_app._md_escape("R&D <b>") == "R&amp;D &lt;b&gt;"
    escaped = gradio_app._md_escape("line1\nline2\r\nline3")
    assert "\n" not in escaped and "\r" not in escaped
    assert escaped.startswith("line1 line2")


def test_run_transcription_without_audio() -> None:
    status, text, rows, payload = gradio_app.run_transcription(None, "auto", 4)
    assert "No audio yet" in status
    assert text == ""
    assert rows == []
    assert payload == {"ok": False, "error": "no audio"}


def test_run_transcription_error_message_is_escaped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    wav = tmp_path / "whatever.wav"
    wav.write_bytes(b"RIFF")

    def fake_transcribe(*args: object, **kwargs: object) -> dict:
        return {"ok": False, "error": "<b>boom</b>\nnext", "lid": None}

    monkeypatch.setattr(gradio_app.service, "transcribe_file", fake_transcribe)
    status, text, rows, payload = gradio_app.run_transcription(str(wav), "auto", 4)
    assert status == "**Error:** &lt;b&gt;boom&lt;/b&gt; next"
    assert text == ""
    assert rows == []
    assert payload["ok"] is False


def test_build_app_ready_and_incomplete_banners(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gradio_app.service, "status", lambda: {"ready": True, "missing": []})
    demo = gradio_app.build_app()
    config = demo.get_config_file()
    assert config["title"] == "TinyASR Local - English & Tamil"
    comps = {c["props"].get("elem_id"): c for c in config["components"] if c["props"].get("elem_id")}
    assert {
        "setup-banner",
        "audio-input",
        "language",
        "beam",
        "transcribe-btn",
        "status",
        "transcript",
        "words",
        "lid",
    } <= set(comps)
    assert "Ready (offline)" in comps["setup-banner"]["props"]["value"]
    assert comps["language"]["props"]["value"] == "auto"

    monkeypatch.setattr(
        gradio_app.service, "status", lambda: {"ready": False, "missing": ["native DLL D:/x (run setup.bat)"]}
    )
    incomplete = gradio_app.build_app().get_config_file()
    banner = next(c for c in incomplete["components"] if c["props"].get("elem_id") == "setup-banner")
    assert "Setup incomplete" in banner["props"]["value"]
    assert "download_model.bat" in banner["props"]["value"]
