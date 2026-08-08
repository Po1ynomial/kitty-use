import os
import shlex
import signal
import struct
import subprocess
import tempfile
from subprocess import TimeoutExpired
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from kitty_use.capture import capture_framebuffer
from kitty_use.constants import DEFAULT_START_TIMEOUT, DEFAULT_WAIT_SECONDS
from kitty_use.errors import CliError
from kitty_use.kitty import kitty_to, normalize_socket, wait_for_current_context, wait_for_kitty

CAPTURE_COLUMNS = 40
CAPTURE_LINES = 12
COLOR_TOLERANCE = 12
PROBE_COLORS = (
    (237, 45, 67),
    (32, 201, 151),
    (66, 99, 235),
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class CaptureCheckResult:
    width: int
    height: int
    signal_counts: tuple[int, int, int]


def probe_pattern() -> str:
    pieces = ["\x1b[?25l", "\x1b[2J"]
    rows_per_color = CAPTURE_LINES // len(PROBE_COLORS)
    for row in range(1, CAPTURE_LINES + 1):
        color_index = min((row - 1) // rows_per_color, len(PROBE_COLORS) - 1)
        red, green, blue = PROBE_COLORS[color_index]
        pieces.append(
            f"\x1b[{row};1H\x1b[48;2;{red};{green};{blue}m" + (" " * (CAPTURE_COLUMNS - 1))
        )
    pieces.append("\x1b[0m\x1b[1;1H")
    return "".join(pieces)


def probe_shell_script() -> str:
    return f"printf %s {shlex.quote(probe_pattern())}; exec /bin/sleep 30"


def terminate_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=2)
    except TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        process.wait(timeout=2)


def run_capture_check(kitten_executable: str) -> CaptureCheckResult:
    with tempfile.TemporaryDirectory(prefix="kitty-use-doctor-", dir="/tmp") as temporary_directory:
        temporary = Path(temporary_directory)
        socket = normalize_socket(str(temporary / "kitty.sock"))
        output = temporary / "capture.png"
        capture_log = temporary / "kitty.log"
        command = [
            kitten_executable,
            "panel",
            "--edge=none",
            "--layer=overlay",
            "--focus-policy=not-allowed",
            "--start-as-hidden=yes",
            f"--lines={CAPTURE_LINES}",
            f"--columns={CAPTURE_COLUMNS}",
            f"--listen-on={socket}",
            "-o",
            "allow_remote_control=socket-only",
            "--config",
            "NONE",
            "/bin/sh",
            "-c",
            probe_shell_script(),
        ]
        try:
            with capture_log.open("wb") as log_file:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as exc:
            raise CliError(f"Cannot launch isolated Kitty capture check: {exc}") from exc

        try:
            wait_for_kitty(socket)
            time.sleep(DEFAULT_WAIT_SECONDS)
            context = wait_for_current_context(socket, timeout=DEFAULT_START_TIMEOUT)
            if context is None:
                raise CliError("Isolated Kitty capture check has no current window")
            window = context[2]
            columns = window.get("columns")
            lines = window.get("lines")
            if columns != CAPTURE_COLUMNS or lines != CAPTURE_LINES:
                raise CliError(
                    "Isolated Kitty capture check reported an unexpected terminal size: "
                    f"{columns}x{lines}, expected {CAPTURE_COLUMNS}x{CAPTURE_LINES}"
                )
            window_id = window.get("id")
            if not isinstance(window_id, int) or isinstance(window_id, bool):
                raise CliError("Isolated Kitty capture check window has no integer id")
            capture_framebuffer(socket, window_id, output)
            return inspect_capture(output)
        except CliError as exc:
            try:
                details = capture_log.read_text(errors="replace").strip()[-2000:]
            except OSError:
                details = ""
            suffix = f"\nIsolated Kitty log:\n{details}" if details else ""
            raise CliError(f"{exc}{suffix}") from exc
        finally:
            try:
                kitty_to(socket, ["close-window", "--match", "all", "--ignore-no-match"], check=False)
            finally:
                terminate_process(process)


def inspect_capture(path: Path) -> CaptureCheckResult:
    rgba, width, height = decode_rgba_png(path)
    pixel_count = width * height
    if pixel_count <= 0:
        raise CliError("Framebuffer capture check produced an empty PNG")

    alpha_values = rgba[3::4]
    if not alpha_values or min(alpha_values) != 255 or max(alpha_values) != 255:
        raise CliError("Framebuffer capture check PNG is not fully opaque")

    counts: list[int] = []
    left_counts: list[int] = []
    right_counts: list[int] = []
    for color in PROBE_COLORS:
        count = 0
        left = 0
        right = 0
        for pixel_index in range(pixel_count):
            offset = pixel_index * 4
            if color_matches(rgba[offset : offset + 3], color):
                count += 1
                if pixel_index % width < width // 2:
                    left += 1
                else:
                    right += 1
        counts.append(count)
        left_counts.append(left)
        right_counts.append(right)

    minimum_total = max(100, pixel_count // 50)
    minimum_half = max(50, pixel_count // 200)
    for index, color in enumerate(PROBE_COLORS):
        if counts[index] < minimum_total or left_counts[index] < minimum_half or right_counts[index] < minimum_half:
            raise CliError(
                "Framebuffer capture check did not find enough rendered probe color "
                f"rgb{color}: total={counts[index]}, left={left_counts[index]}, right={right_counts[index]}"
            )

    return CaptureCheckResult(width=width, height=height, signal_counts=(counts[0], counts[1], counts[2]))


def color_matches(pixel: bytes, expected: tuple[int, int, int]) -> bool:
    return all(abs(actual - target) <= COLOR_TOLERANCE for actual, target in zip(pixel, expected, strict=True))


def decode_rgba_png(path: Path) -> tuple[bytes, int, int]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CliError(f"Cannot read framebuffer capture check PNG: {exc}") from exc
    if not data.startswith(PNG_SIGNATURE):
        raise CliError("Framebuffer capture check did not produce a PNG")

    position = len(PNG_SIGNATURE)
    width = height = 0
    idat: list[bytes] = []
    while position + 12 <= len(data):
        length = struct.unpack(">I", data[position : position + 4])[0]
        position += 4
        kind = data[position : position + 4]
        position += 4
        end = position + length
        if end + 4 > len(data):
            raise CliError("Framebuffer capture check PNG contains a truncated chunk")
        chunk = data[position:end]
        position = end + 4
        if kind == b"IHDR":
            if len(chunk) != 13:
                raise CliError("Framebuffer capture check PNG has an invalid IHDR")
            width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunk)
            if (bit_depth, color_type, compression, filtering, interlace) != (8, 6, 0, 0, 0):
                raise CliError("Framebuffer capture check PNG is not non-interlaced 8-bit RGBA")
        elif kind == b"IDAT":
            idat.append(chunk)
        elif kind == b"IEND":
            break

    if width <= 0 or height <= 0 or not idat:
        raise CliError("Framebuffer capture check PNG is missing image data")
    try:
        filtered = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise CliError(f"Cannot decompress framebuffer capture check PNG: {exc}") from exc

    bytes_per_pixel = 4
    stride = width * bytes_per_pixel
    expected_size = height * (stride + 1)
    if len(filtered) != expected_size:
        raise CliError(
            "Framebuffer capture check PNG has an unexpected decoded size: "
            f"{len(filtered)}, expected {expected_size}"
        )

    decoded = bytearray(width * height * bytes_per_pixel)
    previous = bytearray(stride)
    source_offset = 0
    for row_index in range(height):
        filter_type = filtered[source_offset]
        source_offset += 1
        row = bytearray(filtered[source_offset : source_offset + stride])
        source_offset += stride
        unfilter_row(row, previous, filter_type, bytes_per_pixel)
        destination_offset = row_index * stride
        decoded[destination_offset : destination_offset + stride] = row
        previous = row
    return bytes(decoded), width, height


def unfilter_row(row: bytearray, previous: bytearray, filter_type: int, bytes_per_pixel: int) -> None:
    for index, value in enumerate(row):
        left = row[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        above = previous[index]
        upper_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        if filter_type == 0:
            continue
        if filter_type == 1:
            predictor = left
        elif filter_type == 2:
            predictor = above
        elif filter_type == 3:
            predictor = (left + above) // 2
        elif filter_type == 4:
            predictor = paeth_predictor(left, above, upper_left)
        else:
            raise CliError(f"Framebuffer capture check PNG uses unknown filter {filter_type}")
        row[index] = (value + predictor) & 255


def paeth_predictor(left: int, above: int, upper_left: int) -> int:
    estimate = left + above - upper_left
    distance_left = abs(estimate - left)
    distance_above = abs(estimate - above)
    distance_upper_left = abs(estimate - upper_left)
    if distance_left <= distance_above and distance_left <= distance_upper_left:
        return left
    if distance_above <= distance_upper_left:
        return above
    return upper_left
