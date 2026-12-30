"""Browser end-to-end test of the local Gradio UI (Playwright + Chromium, headless).

Starts the real app on a free loopback port, uploads a FLEURS WAV through the browser, runs
transcription, and checks the rendered transcript/timestamps/language details. Any request to a
non-loopback host is aborted and fails the test, proving the UI loads fully offline.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config

ROOT = Path(__file__).resolve().parents[2]
EN_WAV = config.SAMPLES / "en" / "1003119935936341070.wav"
TA_WAV = config.SAMPLES / "ta" / "10015420708072669120.wav"


def _runtime_ready() -> bool:
    names = [*config.PACK_FILES.values(), *config.MODEL_FILES.values()]
    return config.NATIVE_DLL.exists() and all((config.HF_REPO_DIR / "models" / f"{n}.gz").exists() for n in names)


pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not _runtime_ready(), reason="native DLL or model files missing"),
    pytest.mark.skipif(not (EN_WAV.exists() and TA_WAV.exists()), reason="FLEURS sample clips missing"),
    pytest.mark.skipif(
        not (config.CACHE / "playwright").exists(),
        reason="Playwright browsers not installed in cache/playwright (run scripts/setup_e2e.ps1)",
    ),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def ui_url() -> Iterator[str]:
    port = _free_port()
    env = os.environ.copy()
    env.update(TINYASR_PORT=str(port), TINYASR_INBROWSER="0", PYTHONUNBUFFERED="1", PYTHONUTF8="1")
    log_path = config.LOGS / "e2e_ui_server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("wb") as log_file:
        proc = subprocess.Popen(
            [sys.executable, "-m", "app.ui.gradio_app"],
            cwd=str(ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{port}/"
    deadline = time.time() + 150
    ready = False
    try:
        while time.time() < deadline:
            if proc.poll() is not None:
                tail = log_path.read_text("utf-8", "replace")[-2000:]
                pytest.fail(f"UI server exited early ({proc.returncode}):\n{tail}")
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310 - fixed loopback URL
                    if resp.status == 200:
                        ready = True
                        break
            except OSError:
                time.sleep(0.5)
        if not ready:
            tail = log_path.read_text("utf-8", "replace")[-2000:]
            pytest.fail(f"UI server did not become ready on {url}:\n{tail}")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser() -> Iterator[object]:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(config.CACHE / "playwright")
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        yield br
        br.close()


class _Session:
    """One browser page with offline routing + console/page error capture."""

    def __init__(self, browser: object) -> None:
        self.context = browser.new_context()  # type: ignore[attr-defined]
        self.external_requests: list[str] = []
        self.console_errors: list[str] = []

        def _route(route) -> None:  # type: ignore[no-untyped-def]
            req_url = route.request.url
            if req_url.startswith(("http://127.0.0.1", "http://localhost", "data:", "blob:")):
                route.continue_()
            else:
                self.external_requests.append(req_url)
                route.abort()

        self.context.route("**/*", _route)
        self.page = self.context.new_page()
        self.page.on(
            "console",
            lambda msg: self.console_errors.append(msg.text) if msg.type == "error" else None,
        )
        self.page.on("pageerror", lambda err: self.console_errors.append(str(err)))

    def open(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self.page.wait_for_selector("#transcribe-btn", timeout=90000)

    def transcribe(self, wav: Path) -> None:
        page = self.page
        page.locator("#audio-input input[type=file]").first.set_input_files(str(wav))
        page.wait_for_timeout(1500)
        page.locator("#transcribe-btn").click()
        page.wait_for_function(
            """() => {
                const st = document.querySelector('#status');
                const tx = document.querySelector('#transcript textarea, #transcript input');
                return !!(st && tx && st.innerText.includes('Language:') && tx.value && tx.value.length > 5);
            }""",
            timeout=120000,
        )

    def close(self) -> None:
        self.context.close()


def test_ui_loads_offline_and_shows_ready_banner(browser: object, ui_url: str) -> None:
    s = _Session(browser)
    try:
        s.open(ui_url)
        assert "TinyASR Local" in s.page.title()
        banner = s.page.locator("#setup-banner").inner_text()
        assert "Ready (offline)" in banner
        assert "en-ru-uk" in banner and "ta-te-kn-ml" in banner
        assert "Auto-detect" in s.page.locator("#language input").first.input_value()
        assert s.external_requests == []
        assert s.console_errors == []
    finally:
        s.close()


def test_ui_transcribes_english_with_language_id(browser: object, ui_url: str) -> None:
    s = _Session(browser)
    try:
        s.open(ui_url)
        assert "Auto-detect" in s.page.locator("#language input").first.input_value()
        s.transcribe(EN_WAV)
        status = s.page.locator("#status").inner_text()
        assert "English (en)" in status
        assert "tinylid confidence" in status
        assert "Beam: 4" in status
        transcript = s.page.locator("#transcript textarea, #transcript input").first.input_value()
        assert "However, due to the slow communication channels" in transcript
        assert "lag behind by 25 to 30 years." in transcript
        lid_text = s.page.locator("#lid").inner_text()
        assert '"language"' in lid_text and '"en"' in lid_text
        assert "en-ru-uk" in lid_text
        assert s.page.locator("#words [role=row]").count() >= 10
        assert "However" in s.page.locator("#words").inner_text()
        assert s.external_requests == []
        assert s.console_errors == []
    finally:
        s.close()


def test_ui_transcribes_tamil_with_language_id(browser: object, ui_url: str) -> None:
    s = _Session(browser)
    try:
        s.open(ui_url)
        s.transcribe(TA_WAV)
        status = s.page.locator("#status").inner_text()
        assert "Tamil (ta)" in status
        assert "tinylid confidence" in status
        transcript = s.page.locator("#transcript textarea, #transcript input").first.input_value()
        assert "அழைக்கப்படுகிறது" in transcript
        assert "சிவப்பு" in transcript
        lid_text = s.page.locator("#lid").inner_text()
        assert '"language"' in lid_text and '"ta"' in lid_text
        assert "ta-te-kn-ml" in lid_text
        assert s.page.locator("#words [role=row]").count() >= 10
        assert s.external_requests == []
        assert s.console_errors == []
    finally:
        s.close()
