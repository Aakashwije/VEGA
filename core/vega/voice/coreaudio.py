"""Which audio devices macOS is using right now, read straight from Core Audio.

PortAudio reads the device list once, when it starts, and never notices
Bluetooth headphones coming or going. The audio helpers use this to spot a
change of default device and restart on the new one.

Only plain property reads: no callbacks into Python from Core Audio's threads.
"""

import ctypes
import ctypes.util
import struct
import sys


def _fourcc(code: str) -> int:
    return struct.unpack(">I", code.encode("ascii"))[0]


SYSTEM_OBJECT = 1
DEFAULT_OUTPUT = _fourcc("dOut")
DEFAULT_INPUT = _fourcc("dIn ")
DEVICE_NAME = _fourcc("lnam")
RUN_LOOP = _fourcc("rnlp")
SCOPE_GLOBAL = _fourcc("glob")
ELEMENT_MAIN = 0


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_lib = None


def _ca():
    global _lib
    if _lib is None:
        _lib = ctypes.CDLL(ctypes.util.find_library("CoreAudio"))
        _lib.AudioObjectGetPropertyData.argtypes = [
            ctypes.c_uint32, ctypes.POINTER(_Address), ctypes.c_uint32, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
        _lib.AudioObjectGetPropertyData.restype = ctypes.c_int32
        _lib.AudioObjectSetPropertyData.argtypes = [
            ctypes.c_uint32, ctypes.POINTER(_Address), ctypes.c_uint32, ctypes.c_void_p,
            ctypes.c_uint32, ctypes.c_void_p]
        _lib.AudioObjectSetPropertyData.restype = ctypes.c_int32
    return _lib


def available() -> bool:
    return sys.platform == "darwin"


def own_notification_thread() -> None:
    """Have Core Audio keep its device list current on its own thread.

    By default it relies on the main thread's run loop, which a plain Python
    process never runs, so a change of default device could go unseen.
    """
    if not available():
        return
    null = ctypes.c_void_p(None)
    addr = _Address(RUN_LOOP, SCOPE_GLOBAL, ELEMENT_MAIN)
    _ca().AudioObjectSetPropertyData(SYSTEM_OBJECT, ctypes.byref(addr), 0, None,
                                     ctypes.sizeof(null), ctypes.byref(null))


def default_device(output: bool = True) -> int:
    """Core Audio's id for the default output (or input) device; 0 if unknown."""
    if not available():
        return 0
    value = ctypes.c_uint32(0)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    addr = _Address(DEFAULT_OUTPUT if output else DEFAULT_INPUT, SCOPE_GLOBAL, ELEMENT_MAIN)
    status = _ca().AudioObjectGetPropertyData(SYSTEM_OBJECT, ctypes.byref(addr), 0, None,
                                              ctypes.byref(size), ctypes.byref(value))
    return value.value if status == 0 else 0


def set_default_device(device_id: int, output: bool = True) -> bool:
    """Switch the system default device (used by tests to simulate a change)."""
    value = ctypes.c_uint32(device_id)
    addr = _Address(DEFAULT_OUTPUT if output else DEFAULT_INPUT, SCOPE_GLOBAL, ELEMENT_MAIN)
    return _ca().AudioObjectSetPropertyData(SYSTEM_OBJECT, ctypes.byref(addr), 0, None,
                                            ctypes.sizeof(value), ctypes.byref(value)) == 0


def device_name(device_id: int) -> str:
    if not available() or not device_id:
        return ""
    cf = ctypes.c_void_p()
    size = ctypes.c_uint32(ctypes.sizeof(cf))
    addr = _Address(DEVICE_NAME, SCOPE_GLOBAL, ELEMENT_MAIN)
    if _ca().AudioObjectGetPropertyData(device_id, ctypes.byref(addr), 0, None,
                                        ctypes.byref(size), ctypes.byref(cf)) != 0 or not cf.value:
        return ""
    cfl = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    cfl.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    cfl.CFRelease.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(256)
    ok = cfl.CFStringGetCString(cf, buf, len(buf), 0x08000100)  # kCFStringEncodingUTF8
    cfl.CFRelease(cf)
    return buf.value.decode("utf-8", "replace") if ok else ""
