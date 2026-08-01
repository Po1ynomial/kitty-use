import ctypes
import subprocess
import platform

from kitty_use.errors import CliError
from kitty_use.process import require_tool

Rect = tuple[int, int, int, int]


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


def cf_number_to_float(core_foundation: ctypes.CDLL, number: int) -> float | None:
    value = ctypes.c_double()
    for number_type in (6, 13, 16):
        if core_foundation.CFNumberGetValue(number, number_type, ctypes.byref(value)):
            return value.value
    int_value = cf_number_to_int(core_foundation, number)
    if int_value is None:
        return None
    try:
        return float(int_value)
    except (OverflowError, ValueError):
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


def rect_intersects(a: Rect, b: Rect) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def subtract_rect(area: Rect, cover: Rect) -> list[Rect]:
    if not rect_intersects(area, cover):
        return [area]
    ax, ay, aw, ah = area
    bx, by, bw, bh = cover
    left = ax
    right = ax + aw
    top = ay
    bottom = ay + ah
    cover_left = max(left, bx)
    cover_right = min(right, bx + bw)
    cover_top = max(top, by)
    cover_bottom = min(bottom, by + bh)

    pieces: list[Rect] = []
    if cover_top > top:
        pieces.append((left, top, aw, cover_top - top))
    if cover_bottom < bottom:
        pieces.append((left, cover_bottom, aw, bottom - cover_bottom))
    if cover_left > left:
        pieces.append((left, cover_top, cover_left - left, cover_bottom - cover_top))
    if cover_right < right:
        pieces.append((cover_right, cover_top, right - cover_right, cover_bottom - cover_top))
    return [piece for piece in pieces if piece[2] > 0 and piece[3] > 0]


def is_rect_fully_covered(target: Rect, covers: list[Rect]) -> bool:
    visible = [target]
    for cover in covers:
        next_visible: list[Rect] = []
        for area in visible:
            next_visible.extend(subtract_rect(area, cover))
        visible = next_visible
        if not visible:
            return True
    return False


def window_partly_visible(window_id: int) -> bool:
    if platform.system() != "Darwin":
        return True
    try:
        core_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        core_foundation = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        key_window_number = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowNumber")
        key_window_bounds = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowBounds")
        key_window_alpha = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowAlpha")
        key_window_onscreen = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowIsOnscreen")
    except OSError as exc:
        raise CliError(f"Cannot load CoreGraphics/CoreFoundation for window visibility: {exc}") from exc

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
    core_foundation.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
    core_foundation.CFBooleanGetValue.restype = ctypes.c_bool
    core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
    core_foundation.CFRelease.restype = None

    option_on_screen_only = 1
    option_exclude_desktop = 16
    window_info = core_graphics.CGWindowListCopyWindowInfo(option_on_screen_only | option_exclude_desktop, 0)
    if not window_info:
        raise CliError("Cannot read macOS onscreen window list")
    covers: list[Rect] = []
    target: Rect | None = None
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
            bounds_ref = core_foundation.CFDictionaryGetValue(item, key_window_bounds)
            if found_id is None or not bounds_ref:
                continue
            rect = CGRect()
            if not core_graphics.CGRectMakeWithDictionaryRepresentation(bounds_ref, ctypes.byref(rect)):
                continue
            bounds = (
                checked_int(rect.origin.x, "window x"),
                checked_int(rect.origin.y, "window y"),
                checked_int(rect.size.width, "window width"),
                checked_int(rect.size.height, "window height"),
            )
            if bounds[2] <= 0 or bounds[3] <= 0:
                continue
            if found_id == window_id:
                onscreen_ref = core_foundation.CFDictionaryGetValue(item, key_window_onscreen)
                if onscreen_ref and not core_foundation.CFBooleanGetValue(onscreen_ref):
                    return False
                target = bounds
                break
            alpha_ref = core_foundation.CFDictionaryGetValue(item, key_window_alpha)
            alpha = cf_number_to_float(core_foundation, alpha_ref) if alpha_ref else 1.0
            if alpha is None or alpha >= 0.95:
                covers.append(bounds)
    finally:
        core_foundation.CFRelease(window_info)
    if target is None:
        return False
    return not is_rect_fully_covered(target, covers)


def run_osascript(script: str, args: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    require_tool("osascript")
    return subprocess.run(
        ["osascript", "-", *(args or [])],
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def accessibility_probe() -> subprocess.CompletedProcess[str]:
    script = r'''
tell application "System Events"
  count of application processes
end tell
'''
    return run_osascript(script)


def axraise_window(title: str) -> None:
    script = r'''
on run argv
  set targetTitle to item 1 of argv
  tell application "System Events"
    set matches to {}
    repeat with p in application processes whose name is "kitty"
      repeat with w in windows of p
        try
          if (name of w) is targetTitle then
            set end of matches to w
          end if
        end try
      end repeat
    end repeat
    if (count of matches) is 0 then error "No Kitty accessibility window named " & targetTitle
    perform action "AXRaise" of item 1 of matches
  end tell
end run
'''
    result = run_osascript(script, [title])
    if result.returncode != 0:
        details = result.stderr.strip() or result.stdout.strip() or "unknown AppleScript failure"
        raise CliError(
            "Cannot raise the visible Kitty window without focusing it. "
            "Grant Accessibility permission to the terminal/app running kitty-use, "
            "or uncover the visible Kitty window and retry.\n"
            f"osascript: {details}"
        )
