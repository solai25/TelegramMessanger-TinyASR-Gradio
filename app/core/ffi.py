"""ctypes binding for tools/native/tinyasr.dll (C API v10, include/tinyasr.h + tinylid.h).

Only this module knows about raw pointers. Callers use app.core.engine.
"""

from __future__ import annotations

import ctypes
from ctypes import (
    POINTER,
    c_char_p,
    c_float,
    c_int,
    c_int32,
    c_int64,
    c_size_t,
    c_uint8,
    c_uint32,
    c_void_p,
)
from pathlib import Path

from app import config

ERR_LEN = 512


class TinyAsrError(RuntimeError):
    """Any load / recognition failure reported by the native library."""


def _err_text(buf: ctypes.Array) -> str:
    raw = bytes(buf.value) if buf.value is not None else b""
    return raw.decode("utf-8", "replace").strip()


class NativeLib:
    def __init__(self, dll_path: Path = config.NATIVE_DLL):
        if not dll_path.exists():
            raise TinyAsrError(
                f"native library missing: {dll_path}. Run setup.bat (or scripts/build_native.py) to build it."
            )
        try:
            self.lib = ctypes.CDLL(str(dll_path))
        except OSError as exc:
            raise TinyAsrError(f"cannot load {dll_path}: {exc}") from exc
        self._bind()

    def _bind(self) -> None:
        lib = self.lib
        lib.tinyasr_version.argtypes = []
        lib.tinyasr_version.restype = c_uint32

        lib.tinyasr_load_file.argtypes = [c_char_p, c_char_p, c_char_p, c_size_t]
        lib.tinyasr_load_file.restype = c_void_p
        lib.tinyasr_set_para_file.argtypes = [c_void_p, c_char_p, c_char_p, c_size_t]
        lib.tinyasr_set_para_file.restype = c_int
        lib.tinyasr_free.argtypes = [c_void_p]
        lib.tinyasr_free.restype = None
        lib.tinyasr_chunk_ms.argtypes = [c_void_p]
        lib.tinyasr_chunk_ms.restype = c_uint32
        lib.tinyasr_lang_count.argtypes = [c_void_p]
        lib.tinyasr_lang_count.restype = c_uint32
        lib.tinyasr_lang.argtypes = [c_void_p, c_uint32]
        lib.tinyasr_lang.restype = c_char_p
        lib.tinyasr_set_threads.argtypes = [c_void_p, c_uint32]
        lib.tinyasr_set_threads.restype = None

        lib.tinyasr_file_new.argtypes = [c_void_p, c_char_p, c_uint32, c_char_p, c_size_t]
        lib.tinyasr_file_new.restype = c_void_p
        lib.tinyasr_file_push.argtypes = [c_void_p, POINTER(c_float), c_size_t]
        lib.tinyasr_file_push.restype = None
        lib.tinyasr_file_finish.argtypes = [c_void_p]
        lib.tinyasr_file_finish.restype = None
        lib.tinyasr_file_next.argtypes = [c_void_p]
        lib.tinyasr_file_next.restype = c_char_p
        lib.tinyasr_file_free.argtypes = [c_void_p]
        lib.tinyasr_file_free.restype = None
        lib.tinyasr_file_lang.argtypes = [c_void_p]
        lib.tinyasr_file_lang.restype = c_char_p
        lib.tinyasr_file_position.argtypes = [c_void_p]
        lib.tinyasr_file_position.restype = c_float
        lib.tinyasr_file_progress.argtypes = [c_void_p]
        lib.tinyasr_file_progress.restype = c_float
        lib.tinyasr_file_set_context.argtypes = [c_void_p, c_char_p, c_char_p, c_char_p, c_float]
        lib.tinyasr_file_set_context.restype = None

        lib.tinylid_load.argtypes = [c_void_p, c_size_t]
        lib.tinylid_load.restype = c_void_p
        lib.tinylid_free.argtypes = [c_void_p]
        lib.tinylid_free.restype = None
        lib.tinylid_num_languages.argtypes = [c_void_p]
        lib.tinylid_num_languages.restype = c_uint32
        lib.tinylid_language.argtypes = [c_void_p, c_uint32]
        lib.tinylid_language.restype = c_char_p
        lib.tinylid_set_threads.argtypes = [c_void_p, c_uint32]
        lib.tinylid_set_threads.restype = None
        lib.tinylid_set_vad.argtypes = [c_void_p, c_void_p, c_size_t]
        lib.tinylid_set_vad.restype = c_int32
        lib.tinylid_speech.argtypes = [c_void_p, POINTER(c_float), c_size_t, POINTER(c_float)]
        lib.tinylid_speech.restype = c_int64
        lib.tinylid_predict.argtypes = [c_void_p, POINTER(c_float), c_size_t, c_uint32, c_int32, POINTER(c_float)]
        lib.tinylid_predict.restype = c_int32
        lib.tinylid_detect.argtypes = [
            c_void_p,
            POINTER(c_float),
            c_size_t,
            c_char_p,
            c_char_p,
            c_size_t,
            POINTER(c_float),
        ]
        lib.tinylid_detect.restype = c_int32

    def version(self) -> int:
        return int(self.lib.tinyasr_version())


def _u8_ptr(data: bytes | bytearray | memoryview):
    """Pointer to a byte buffer that stays alive for the duration of the call."""
    buf = (c_uint8 * len(data)).from_buffer_copy(data)
    return buf


__all__ = ["ERR_LEN", "NativeLib", "TinyAsrError", "_err_text", "_u8_ptr"]
