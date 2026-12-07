"""Use the system image decoder for JPEGs pasted into the Tk editor."""

import ctypes
import os
import sys
from functools import lru_cache
from uuid import UUID


_START_OF_FRAME = frozenset((0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9,
                             0xCA, 0xCB, 0xCD, 0xCE, 0xCF))
_PNG_ENCODER = UUID("557cf406-1a04-11d3-9a73-0000f81ef32e").bytes_le


def _jpeg_size(data):
    if data[:2] != b"\xff\xd8":
        raise ValueError("Invalid JPEG header")
    offset = 2
    while offset + 3 < len(data) and data[offset] == 0xFF:
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset + 2 >= len(data) or data[offset] in (0xDA, 0xD9):
            break
        marker = data[offset]
        offset += 1
        length = int.from_bytes(data[offset:offset + 2], "big")
        if length < 2 or offset + length > len(data):
            break
        if marker in _START_OF_FRAME and length >= 8:
            height = int.from_bytes(data[offset + 3:offset + 5], "big")
            width = int.from_bytes(data[offset + 5:offset + 7], "big")
            return width, height
        offset += length
    raise ValueError("JPEG size is missing")


def _check_size(width, height, max_pixels):
    if not width or not height or width * height > max_pixels:
        raise ValueError("JPEG dimensions exceed the image limit")


def jpeg_to_png(data: bytes, max_pixels: int) -> bytes:
    """Convert a size-checked JPEG without a Python image-library dependency."""
    _check_size(*_jpeg_size(data), max_pixels)
    if os.name == "nt":
        return _windows_jpeg(data, max_pixels)
    if sys.platform.startswith("linux"):
        return _linux_jpeg(data, max_pixels)
    raise OSError("A system JPEG decoder is unavailable")


class _GdiStartupInput(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("debug_event_callback", ctypes.c_void_p),
        ("suppress_background_thread", ctypes.c_int),
        ("suppress_external_codecs", ctypes.c_int),
    ]


def _function(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


@lru_cache(maxsize=1)
def _windows_codecs():
    gdi = ctypes.WinDLL("gdiplus")
    shell = ctypes.WinDLL("shlwapi")
    pointer = ctypes.c_void_p
    out_pointer = ctypes.POINTER(pointer)
    uint = ctypes.c_uint
    _function(gdi, "GdiplusStartup", ctypes.c_int, ctypes.POINTER(ctypes.c_size_t),
              ctypes.POINTER(_GdiStartupInput), pointer)
    _function(gdi, "GdiplusShutdown", None, ctypes.c_size_t)
    _function(gdi, "GdipLoadImageFromStream", ctypes.c_int, pointer, out_pointer)
    _function(gdi, "GdipDisposeImage", ctypes.c_int, pointer)
    _function(gdi, "GdipGetImageWidth", ctypes.c_int, pointer, ctypes.POINTER(uint))
    _function(gdi, "GdipGetImageHeight", ctypes.c_int, pointer, ctypes.POINTER(uint))
    _function(gdi, "GdipSaveImageToStream", ctypes.c_int, pointer, pointer, pointer, pointer)
    stream = _function(shell, "SHCreateMemStream", pointer, ctypes.c_char_p, uint)
    return gdi, stream


def _stream_method(stream, slot, result, *arguments):
    vtable = ctypes.cast(stream, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *arguments)(vtable[slot])


def _read_stream(stream, limit):
    # IStream inherits IUnknown (3 slots) and ISequentialStream (Read and Write).
    seek = _stream_method(stream, 5, ctypes.c_long, ctypes.c_int64, ctypes.c_uint,
                          ctypes.POINTER(ctypes.c_uint64))
    length = ctypes.c_uint64()
    if seek(stream, 0, 2, ctypes.byref(length)) < 0 or seek(stream, 0, 0, None) < 0:
        raise OSError("Could not read the PNG memory stream")
    if not 0 < length.value <= limit:
        raise ValueError("Converted PNG exceeds the image limit")
    read = _stream_method(stream, 3, ctypes.c_long, ctypes.c_void_p, ctypes.c_uint,
                          ctypes.POINTER(ctypes.c_uint))
    buffer = ctypes.create_string_buffer(length.value)
    count = ctypes.c_uint()
    if read(stream, buffer, length.value, ctypes.byref(count)) != 0 or count.value != length.value:
        raise OSError("Could not read the PNG memory stream")
    return buffer.raw


def _windows_jpeg(data, max_pixels):
    gdi, make_stream = _windows_codecs()
    token = ctypes.c_size_t()
    if gdi.GdiplusStartup(ctypes.byref(token), ctypes.byref(_GdiStartupInput(1)), None):
        raise OSError("Could not start the Windows image decoder")
    image = ctypes.c_void_p()
    source = target = None
    try:
        source = make_stream(data, len(data))
        target = make_stream(None, 0)
        if not source or not target:
            raise OSError("Could not create an image memory stream")
        if gdi.GdipLoadImageFromStream(source, ctypes.byref(image)):
            raise ValueError("Could not decode JPEG")
        width, height = ctypes.c_uint(), ctypes.c_uint()
        if gdi.GdipGetImageWidth(image, ctypes.byref(width)) or gdi.GdipGetImageHeight(image, ctypes.byref(height)):
            raise ValueError("Could not read JPEG dimensions")
        _check_size(width.value, height.value, max_pixels)
        encoder = ctypes.create_string_buffer(_PNG_ENCODER, len(_PNG_ENCODER))
        if gdi.GdipSaveImageToStream(image, target, encoder, None):
            raise ValueError("Could not encode JPEG as PNG")
        return _read_stream(target, width.value * height.value * 5 + (1 << 20))
    finally:
        if image.value:
            gdi.GdipDisposeImage(image)
        for stream in (source, target):
            if stream:
                # IUnknown::Release.
                _stream_method(stream, 2, ctypes.c_ulong)(stream)
        gdi.GdiplusShutdown(token)


@lru_cache(maxsize=1)
def _linux_codecs():
    # gdk-pixbuf is present on many Linux desktop systems. Its absence is
    # handled at paste time so it is never required to start the Runbook.
    lib = ctypes.CDLL("libgdk_pixbuf-2.0.so.0")
    pointer = ctypes.c_void_p
    string = ctypes.c_char_p
    size = ctypes.c_size_t
    integer = ctypes.c_int
    _function(lib, "gdk_pixbuf_loader_new_with_type", pointer, string, pointer)
    _function(lib, "gdk_pixbuf_loader_write", integer, pointer, string, size, pointer)
    _function(lib, "gdk_pixbuf_loader_close", integer, pointer, pointer)
    _function(lib, "gdk_pixbuf_loader_get_pixbuf", pointer, pointer)
    _function(lib, "gdk_pixbuf_get_width", integer, pointer)
    _function(lib, "gdk_pixbuf_get_height", integer, pointer)
    _function(lib, "gdk_pixbuf_save_to_bufferv", integer, pointer, ctypes.POINTER(pointer),
              ctypes.POINTER(size), string, pointer, pointer, pointer)
    _function(lib, "g_free", None, pointer)
    _function(lib, "g_object_unref", None, pointer)
    return lib


def _linux_jpeg(data, max_pixels):
    lib = _linux_codecs()
    loader = lib.gdk_pixbuf_loader_new_with_type(b"jpeg", None)
    if not loader:
        raise OSError("A system JPEG decoder is unavailable")
    result = ctypes.c_void_p()
    try:
        written = lib.gdk_pixbuf_loader_write(loader, data, len(data), None)
        closed = lib.gdk_pixbuf_loader_close(loader, None)
        if not written or not closed:
            raise ValueError("Could not decode JPEG")
        image = lib.gdk_pixbuf_loader_get_pixbuf(loader)
        if not image:
            raise ValueError("Could not decode JPEG")
        _check_size(lib.gdk_pixbuf_get_width(image), lib.gdk_pixbuf_get_height(image), max_pixels)
        length = ctypes.c_size_t()
        if not lib.gdk_pixbuf_save_to_bufferv(image, ctypes.byref(result), ctypes.byref(length),
                                              b"png", None, None, None):
            raise ValueError("Could not encode JPEG as PNG")
        return ctypes.string_at(result, length.value)
    finally:
        if result.value:
            lib.g_free(result)
        lib.g_object_unref(loader)
