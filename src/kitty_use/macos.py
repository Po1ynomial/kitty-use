import ctypes
import platform

from kitty_use.errors import CliError


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


def checked_int(value: float, label: str) -> int:
    try:
        return int(value)
    except (OverflowError, ValueError) as exc:
        raise CliError(f"Invalid display {label}: {value!r}") from exc


def main_display_bounds() -> tuple[int, int, int, int]:
    if platform.system() != "Darwin":
        return (0, 0, 2560, 1440)
    try:
        core_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        core_graphics.CGMainDisplayID.restype = ctypes.c_uint32
        core_graphics.CGDisplayBounds.argtypes = [ctypes.c_uint32]
        core_graphics.CGDisplayBounds.restype = CGRect
        display_id = core_graphics.CGMainDisplayID()
        bounds = core_graphics.CGDisplayBounds(display_id)
    except OSError as exc:
        raise CliError(f"Cannot load CoreGraphics for display bounds: {exc}") from exc
    return (
        checked_int(bounds.origin.x, "x"),
        checked_int(bounds.origin.y, "y"),
        checked_int(bounds.size.width, "width"),
        checked_int(bounds.size.height, "height"),
    )


def cf_number_to_int(core_foundation: ctypes.CDLL, number: int) -> int | None:
    value = ctypes.c_longlong()
    for number_type in (4, 9, 11):
        if core_foundation.CFNumberGetValue(number, number_type, ctypes.byref(value)):
            return value.value
    return None


def window_bounds(window_id: int) -> tuple[int, int, int, int]:
    if platform.system() != "Darwin":
        raise CliError("Window bounds lookup currently supports macOS only")
    try:
        core_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        core_foundation = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        key_window_number = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowNumber")
        key_window_bounds = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowBounds")
    except OSError as exc:
        raise CliError(f"Cannot load CoreGraphics/CoreFoundation for window bounds: {exc}") from exc

    core_graphics.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    core_graphics.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
    core_graphics.CGRectMakeWithDictionaryRepresentation.argtypes = [ctypes.c_void_p, ctypes.POINTER(CGRect)]
    core_graphics.CGRectMakeWithDictionaryRepresentation.restype = ctypes.c_bool
    core_foundation.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    core_foundation.CFArrayGetCount.restype = ctypes.c_long
    core_foundation.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    core_foundation.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    core_foundation.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    core_foundation.CFDictionaryGetValue.restype = ctypes.c_void_p
    core_foundation.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p]
    core_foundation.CFNumberGetValue.restype = ctypes.c_bool
    core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
    core_foundation.CFRelease.restype = None

    window_info = core_graphics.CGWindowListCopyWindowInfo(0, 0)
    if not window_info:
        raise CliError("Cannot read macOS window list")
    try:
        count = core_foundation.CFArrayGetCount(window_info)
        for index in range(count):
            item = core_foundation.CFArrayGetValueAtIndex(window_info, index)
            if not item:
                continue
            number_ref = core_foundation.CFDictionaryGetValue(item, key_window_number)
            if not number_ref:
                continue
            found_id = cf_number_to_int(core_foundation, number_ref)
            if found_id != window_id:
                continue
            bounds_ref = core_foundation.CFDictionaryGetValue(item, key_window_bounds)
            if not bounds_ref:
                break
            rect = CGRect()
            if not core_graphics.CGRectMakeWithDictionaryRepresentation(bounds_ref, ctypes.byref(rect)):
                break
            return (
                checked_int(rect.origin.x, "window x"),
                checked_int(rect.origin.y, "window y"),
                checked_int(rect.size.width, "window width"),
                checked_int(rect.size.height, "window height"),
            )
    finally:
        core_foundation.CFRelease(window_info)
    raise CliError(f"Cannot find macOS bounds for window id {window_id}")
