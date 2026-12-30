"""Static offline audit.

Fails if code under app/ imports network libraries, references remote URLs / hub loading,
or starts the server in a non-local way. Also reports which scripts are network-capable
(only intake/setup scripts may be).
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
SCRIPTS = ROOT / "scripts"

BANNED_IMPORTS = {
    "requests",
    "httpx",
    "urllib",
    "urllib3",
    "http",
    "aiohttp",
    "socket",
    "ftplib",
    "smtplib",
    "websockets",
    "websocket",
    "openai",
    "anthropic",
    "huggingface_hub",
    "transformers",
    "torch",
    "webbrowser",
    "paramiko",
    "boto3",
}
ALLOWED_IMPORT_EXCEPTIONS = {
    ("app/utils/offline_guard.py", "socket"),
}
SUBPROCESS_ALLOWED = {"app/core/audio.py"}
BANNED_TEXT = [
    "https://",
    "huggingface.co",
    "from_pretrained",
    "snapshot_download",
    "share=True",
    "0.0.0.0",  # noqa: S104 - audit literal, not a bind address
    "hf_hub_download",
    "local_files_only=False",
]
NETWORK_SCRIPTS_EXPECTED = {
    "download_model.py": {"huggingface_hub"},
    "download_samples.py": {"urllib"},
    "setup_rust.ps1": {"network-text"},
    "setup_ffmpeg.ps1": {"network-text"},
    "setup_e2e.ps1": {"network-text"},
    "setup.bat": {"network-text"},
}
NETWORK_TEXT_TOKENS = (
    "curl",
    "invoke-webrequest",
    "http://",
    "https://",
    "pip install",
    "playwright install",
    "rustup-init",
)


def imported_modules(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def main() -> int:
    violations: list[str] = []
    app_files = sorted(APP.rglob("*.py"))
    for path in app_files:
        rel = path.relative_to(ROOT).as_posix()
        src = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            violations.append(f"{rel}: syntax error: {exc}")
            continue
        mods = imported_modules(tree)
        for mod in sorted(mods & BANNED_IMPORTS):
            if (rel, mod) not in ALLOWED_IMPORT_EXCEPTIONS:
                violations.append(f"{rel}: banned network/cloud import '{mod}'")
        if "subprocess" in mods and rel not in SUBPROCESS_ALLOWED:
            violations.append(f"{rel}: subprocess import only allowed in app/core/audio.py")
        for needle in BANNED_TEXT:
            if needle in src:
                violations.append(f"{rel}: forbidden text '{needle}'")
        if rel not in ("app/ui/gradio_app.py",) and "gradio" in mods:
            violations.append(f"{rel}: gradio import outside app/ui")
    # Gradio entrypoint hardening checks.
    ui = (APP / "ui" / "gradio_app.py").read_text(encoding="utf-8")
    for required in ("install_offline_guard()", 'server_name="127.0.0.1"', "share=False"):
        if required not in ui and required.replace('"', "'") not in ui:
            violations.append(f"app/ui/gradio_app.py: missing required guard '{required}'")
    if "share=False" not in ui:
        violations.append("app/ui/gradio_app.py: must pass share=False explicitly")

    network_scripts: dict[str, list[str]] = {}
    candidates = [
        *(p for p in sorted(SCRIPTS.iterdir()) if p.is_file() and p.suffix in (".py", ".ps1", ".bat")),
        *(p for p in sorted(ROOT.glob("*.bat")) if p.is_file()),
    ]
    for path in candidates:
        src = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".py":
            mods = imported_modules(ast.parse(src)) & BANNED_IMPORTS
        else:
            mods = {"network-text"} if any(tok in src.lower() for tok in NETWORK_TEXT_TOKENS) else set()
        if mods:
            network_scripts[path.name] = sorted(mods)
    unexpected = sorted(set(network_scripts) - set(NETWORK_SCRIPTS_EXPECTED))
    for name in unexpected:
        where = "scripts/" if (SCRIPTS / name).exists() else ""
        violations.append(f"{where}{name}: unexpected network usage {network_scripts[name]}")

    print(f"Scanned {len(app_files)} app files for network/cloud usage.")
    print("Network-capable scripts (allowed at setup/download time only):")
    for name in sorted(network_scripts):
        where = "scripts/" if (SCRIPTS / name).exists() else ""
        print(f"  - {where}{name}: {network_scripts[name]}")
    if violations:
        print("VIOLATIONS:")
        for v in violations:
            print(f"  - {v}")
        return 1
    print("Offline audit OK: app/ has no network/cloud imports or hub loading; servers bind 127.0.0.1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
