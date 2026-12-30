from __future__ import annotations

import socket

import pytest

from app.utils import offline_guard
from app.utils.offline_guard import OfflineViolation, install, is_local_host


def test_is_local_host() -> None:
    assert is_local_host("127.0.0.1")
    assert is_local_host("localhost")
    assert is_local_host("::1")
    assert not is_local_host("8.8.8.8")
    assert not is_local_host("example.com")
    assert not is_local_host("0.0.0.0")  # noqa: S104 - testing that the wildcard is rejected


def test_install_blocks_external_connect() -> None:
    install()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        with pytest.raises(OfflineViolation):
            sock.connect(("8.8.8.8", 53))
        with pytest.raises(OfflineViolation):
            sock.connect_ex(("example.com", 80))


def test_install_allows_loopback() -> None:
    install()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    try:
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.settimeout(2)
        client.connect(("127.0.0.1", port))
        conn, _ = server.accept()
        conn.close()
        client.close()
    finally:
        server.close()


def test_guard_installed_once() -> None:
    install()
    patched = socket.socket.connect
    install()
    assert socket.socket.connect is patched
    assert offline_guard._INSTALLED is True
