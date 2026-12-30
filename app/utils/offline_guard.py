"""Runtime network guard: allow loopback addresses only; block everything else.

Installed by every app entrypoint. Any library (Gradio, Hugging Face Hub, telemetry, ...)
that tries to open an outbound connection fails loudly with OfflineViolation instead of
silently reaching the internet.
"""

from __future__ import annotations

import ipaddress
import socket


class OfflineViolation(RuntimeError):
    """Raised when code running inside the app tries to reach a non-local network endpoint."""


_INSTALLED = False
_ORIG_CONNECT = socket.socket.connect
_ORIG_CONNECT_EX = socket.socket.connect_ex
_ALLOWED_HOSTS = {"", "localhost", "127.0.0.1", "::1"}


def _host_of(address: object) -> str | None:
    if isinstance(address, tuple) and address:
        host = address[0]
        if isinstance(host, bytes):
            host = host.decode("ascii", "ignore")
        return str(host)
    if isinstance(address, (str, bytes)):
        # AF_UNIX path (bytes on Linux; not used on Windows) -> local.
        return None
    return None


def is_local_host(host: str | None) -> bool:
    if host is None:
        return True
    if host.lower() in _ALLOWED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback


def _check(address: object) -> None:
    host = _host_of(address)
    if not is_local_host(host):
        raise OfflineViolation(
            f"Blocked outbound network connection to {host!r}. This app is offline-only; "
            "use scripts/download_model.py or scripts/download_samples.py while online to fetch data."
        )


def _guarded_connect(self, address):  # type: ignore[no-untyped-def]
    _check(address)
    return _ORIG_CONNECT(self, address)


def _guarded_connect_ex(self, address):  # type: ignore[no-untyped-def]
    _check(address)
    return _ORIG_CONNECT_EX(self, address)


def install() -> None:
    """Patch socket connect methods once. Safe to call from every entrypoint."""
    global _INSTALLED
    if _INSTALLED:
        return
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
    _INSTALLED = True
