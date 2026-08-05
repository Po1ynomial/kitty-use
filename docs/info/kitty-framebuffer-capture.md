# Kitty GPU framebuffer capture via internal thumbnail mechanism

## Goal

Read kitty's rendered pixels directly from the GPU framebuffer (between render and
swap) without taking a screenshot of the on-screen window.

## Key files

| File | Role |
| ---- | ---- |
| `kitty/child-monitor.c` | Main loop: `process_global_state` → `render` → `render_os_window` → `render_prepared_os_window` → `thumbnail_callback` |
| `kitty/shaders.c` | `take_screenshot_of_rectangular_region()` — `glCopyTexImage2D` + `glReadPixels` from current framebuffer |
| `kitty/state.c` | `request_callback_with_thumbnail()` — Python-callable C function that sets up the async capture |
| `kitty/state.h` | `global_state.thumbnail_callback` struct: `{os_window, window, callback, scale, max_width, include_tab_bar}` |
| `kitty/boss.py` | `run_kitten_with_metadata()` — dispatches `no_ui` kittens synchronously in main process |
| `kittens/runner.py` | `create_kitten_handler()` + `import_kitten_main_module()` — kitten loading; `.py` extension triggers custom-kitten path |
| `kittens/tui/handler.py` | `result_handler(no_ui=True)` decorator — marks a kitten to run in-process |
| `glfw/nsgl_context.m` | macOS OpenGL context setup. `glfwSwapBuffers` → `[NSOpenGLContext flushBuffer]` |

## How the capture works

1. **Set up**: call `request_callback_with_thumbnail(callback_name, os_window_id, 0, include_tab_bar, scale, max_width)`.
   This stores the request in `global_state.thumbnail_callback` and calls `mark_os_window_dirty()`.

2. **Render hook**: on the next main-loop tick, `process_global_state` runs `render()` →
   `render_os_window()` → `render_prepared_os_window()`. After all drawing is done but
   before `swap_window_buffers()`, it checks `if (thumbnail_callback.os_window == os_window->id)`
   and calls `thumbnail_callback()`.

3. **Pixel readback**: `thumbnail_callback()` calls `take_screenshot_of_rectangular_region()`
   which does `glCopyTexImage2D` (framebuffer→texture), optional GPU scaling via
   `SCREENSHOT_PROGRAM`, then `glReadPixels` (GPU→CPU).

4. **Delivery**: calls `PyObject_CallMethod(global_state.boss, callback_name, "KKOII", ...)`
   with `(os_window_id, window_id, pixels_bytes, width, height)`.

5. **Cleanup**: `global_state.thumbnail_callback.os_window = 0` so the callback fires exactly once.

## Pixel format

- **RGBA** (4 bytes per pixel), `GL_UNSIGNED_BYTE`
- **sRGB** colorspace, **non-premultiplied** alpha
- The C code in `take_screenshot_of_rectangular_region` reads via the `SCREENSHOT_PROGRAM`
  shader which handles sRGB conversion. When scale=1.0 the shader path still runs.
- Row order: top-to-bottom (match `raw`, `"RGBA"` stride in PIL/Pillow)

## macOS Retina caveat: initially off-screen panels

### Symptom

On macOS 26.2 with Kitty 0.48.1, a `kitten panel` created fully outside an
internal Retina display can have an incompletely initialized OpenGL drawable.
The thumbnail callback still reports the full Retina dimensions, but only part
of that framebuffer contains rendered terminal content. For a 1104 × 724-point
panel, the callback returned 2208 × 1448 pixels while the rendered content was
confined to the lower-left portion.

This is a framebuffer initialization problem, not a PNG encoding problem:
using two independent PNG writers on the same callback bytes produced
byte-identical decoded RGBA data. Capturing a normal on-screen Kitty window was
complete, and the same off-screen panel was complete on a 1× external display.

### What triggers and repairs it

- Hiding a panel is not itself the problem. A hidden panel whose rectangle first
  intersects the display renders correctly.
- Moving an already hidden, failed panel on-screen repairs its framebuffer; it
  stays correct when moved back off-screen.
- Starting a panel with `--start-as-hidden` at the original fully off-screen
  location still fails. The initial physical display intersection is required.
- On the tested 1710 × 1107-point display, an approximately one-point vertical
  overlap was sufficient. The exact margin depends on Kitty's panel-frame
  offset and must not be treated as a portable pixel constant.

Kitty source is consistent with a Cocoa/NSGL backing-store issue: Cocoa derives
framebuffer dimensions with `convertRectToBacking:`, NSGL requests Retina
rendering with `setWantsBestResolutionOpenGLSurface:`, and the thumbnail code
copies the current framebuffer using Kitty's stored viewport dimensions. Debug
output showed the child correctly received a 2200 × 1392-pixel grid even when
the returned framebuffer was only partly rendered. The relevant source paths
were unchanged between Kitty v0.48.1 and the inspected nightly checkout.

An upstream Tahoe tracker, [kitty issue #9463](https://github.com/kovidgoyal/kitty/issues/9463),
records other Apple OpenGL framebuffer failures, chiefly around sleep and screen
changes. It does not establish the off-screen-start case above as the same bug.

### Archived project mitigation

A checkpoint implementation for hidden `kitty-use` panels:

1. passed `--start-as-hidden`, so an initially overlapping panel never flashed;
2. derived a position that retained a minimal display overlap on the tested
   layout (`DEFAULT_PANEL_VERTICAL_OFFSET_GUESS = 32`).

That placement workaround was deliberately removed in a later cleanup attempt;
`kitty-use` now lets Kitty choose the panel's default position while retaining
`--start-as-hidden`. The evidence above remains relevant when evaluating that
simpler flow. For the tested opaque panel configuration, a raw callback that is
fully opaque at the expected native resolution is a useful verification signal;
it avoids mistaking a flattened background for a correct framebuffer.

## Critical: kitten invocation path

**`kitty +kitten` DOES NOT WORK** — it runs the kitten in a subprocess where `get_boss()` is `None`.

**`kitty @ kitten screenshot.py` DOES WORK** — the remote control path calls
`run_kitten_with_metadata()` which reads the kitten via `import_kitten_main_module()`,
detects `no_ui=True` from the `@result_handler` decorator, and calls `handle_result`
synchronously in the main process with the real `boss` object.

The `.py` extension is mandatory on the kitten name — it tells `import_kitten_main_module`
to use the custom-kitten file path instead of trying `import kittens.<name>.main`.

## The kitten must have

1. A `main(args)` function (required by `import_kitten_main_module`, not used when `no_ui=True`)
2. A `handle_result` function decorated with `@result_handler(no_ui=True)` from `kittens.tui.handler`
3. In `handle_result`: import `request_callback_with_thumbnail` from `kitty.fast_data_types`
4. Attach a bound method to the boss instance for the callback:
   `boss.__name = types.MethodType(handler_func, boss)`
5. Call `request_callback_with_thumbnail("__name", os_window_id, 0, True, 1.0, 8192)` for the whole OS-window framebuffer, or pass a Kitty `window_id` and `include_tab_bar=False` to crop to one terminal window/pane.
   (all positional args according to format `"sK|KpdI"`: callback, os_window_id, window_id, include_tab_bar, scale, max_width)

## `kitty-use` screenshot workflow

`kitty-use screenshot FILE.png` uses a packaged no-UI custom kitten rather than
macOS window capture:

1. the caller resolves the current Kitty window live from `kitten @ ls`;
2. the caller chooses a unique temporary PNG path next to the requested output;
3. `kitten @ kitten --match id:WINDOW helper.py TEMP.png` runs the helper inside
   Kitty's main process;
4. the helper schedules the asynchronous thumbnail callback;
5. the render-time callback flattens the RGBA bytes over the current terminal
   background color, then encodes them with Kitty's exposed
   `png_from_32bit_rgba_data()` libpng-backed helper and writes the unique temp
   PNG;
6. the caller waits for that unique temp path and atomically replaces the final
   output.

The unique temporary path is used because the remote-control command schedules a
future render callback; the pixels are not available as the immediate command
result. It also prevents pre-existing output files and partially written files
from being mistaken for a completed capture.

`kitty-use screenshot` is PNG-only and writes opaque RGBA PNGs. Kitty exposes a
PNG encoder for these RGBA callback bytes, but not equivalent arbitrary-format
encoders through this path.

## Working standalone kitten

`~/.config/kitty/screenshot.py` — captures the full OS window at native resolution
to a PNG file. The original experiment used a small stdlib PNG writer; `kitty-use`
instead uses Kitty's exposed `png_from_32bit_rgba_data()` libpng-backed helper.
Invoke with:

    kitty @ kitten screenshot.py /tmp/output.png

Or bind in `kitty.conf`:

    map ctrl+shift+p kitten screenshot.py /tmp/kitty-capture.png

The output PNG is RGBA, 8-bit/color, non-interlaced. Kitty does not expose a matching encoder for arbitrary image formats through this callback path, so `kitty-use screenshot` is PNG-only.
