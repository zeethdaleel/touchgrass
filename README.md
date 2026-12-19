# TouchGrass

A local-first desktop wellness app that uses your webcam to estimate blink rate and, in later releases, viewing distance, posture and screen time, with procedural grass as feedback. Linux (Zorin OS) first, Windows planned.

See [DPR.md](DPR.md), [requirements.md](requirements.md) and [design.md](design.md) for the full scope.

## Current status

Implemented:

- **M1:** webcam capture (OpenCV) on a background thread, face landmarks (MediaPipe Face Landmarker, CPU), EAR and blink counting, and a PyQt5 window with the preview, EAR, blink count and monitoring status. The camera is released on stop, window close and SIGINT/SIGTERM.
- **M2:** a procedural grass renderer shown in the main window (see below).
- **M3:** a transparent, click-through desktop overlay that shows the same grass along the bottom and sides of the screen (see below).

Not implemented yet: distance, posture, wellness score, break reminders, Qur'an Reflection Mode, settings persistence.

## Procedural grass

Grass is drawn at runtime with `QPainter` and `QPainterPath`; no image is used. Each blade is a tapered shape made of two cubic Bézier curves, with its own height, width, lean, S-bend, colour, sway phase and sway speed. Blades are generated once from a fixed seed (`GRASS_SEED`), so the layout is the same on every run.

- **Layers:** three layers (tall dark, medium, short bright) are drawn back to front for depth. Each blade is shaded from a darker base to a lighter tip.
- **Placement:** blades grow along the bottom edge and climb the left and right edges. Patches of lean, height and hue vary smoothly along each edge, so the grass looks clumped, not evenly spaced.
- **Animation:** blades sway with sinusoidal motion plus a faster harmonic. A slow travelling gust varies the wind strength. The widget repaints at `GRASS_FPS` (30) and pauses when hidden.
- **Growth:** growth is a level from 0 to 1. Each blade has its own start threshold, so low growth gives sparse, short grass, and higher growth adds more and taller blades, with the side grass appearing from about 30% growth. The displayed level eases toward the target (`GRASS_GROWTH_SMOOTHING_S`), so changes never jump.
- **Density and height:** both are adjustable. Density hides or shows blades from a fixed pool, so dragging the slider does not reshuffle the layout.

The window has three demo sliders next to the grass: **Simulated wellness** (0 poor to 100 good; less wellness means more grass), **Grass density** and **Grass height**. The wellness value is simulated and not connected to the camera. The mapping is a placeholder (`growth_from_wellness`) until the wellness evaluator exists.

The renderer does not import the camera code and runs entirely on the GUI thread. To drive it from code:

```python
from graphics.grass_widget import GrassWidget

grass = GrassWidget()
grass.set_growth(0.6)          # target growth 0..1, eased in
grass.set_density(1.5)         # multiplier, 0..GRASS_MAX_DENSITY
grass.set_height_scale(1.2)
```

All grass values (blade counts, heights, layers, colours, sway, speed, smoothing) are in the "Grass rendering" section of [`src/config.py`](src/config.py). Rendering cost grows with the number of visible blades. If it is slow on your machine, lower `GRASS_FPS`, `GRASS_BLADES_PER_100PX`, or set `GRASS_USE_GRADIENT = False`.

Blink counts are approximate behavioural estimates. TouchGrass is not a medical device.

## Desktop overlay

Tick **Show grass overlay on the desktop** in the main window, or start with `python src/main.py --overlay`. The overlay is a frameless, translucent window that draws the existing grass renderer straight onto the desktop, growing from the bottom edge and the side edges of the primary screen. It is shown above normal windows, does not take keyboard focus, and passes mouse clicks through to whatever is underneath. The main window stays available for monitoring and controls, and the wellness, density and height sliders drive both the preview and the overlay.

Untick the checkbox to hide the overlay. A hidden overlay stops its repaint timer and uses no CPU. Closing the main window closes the overlay and releases the camera.

Because the overlay never takes clicks or focus, use the main window to hide it. The grass stays inside the screen's work area, so it sits above a bottom panel or dock instead of behind it.

### Linux support

Tested on Zorin OS (GNOME Shell 46, Wayland session) with Qt 5.15 (PyQt5 5.15.11):

| Feature | XWayland (`xcb`, the default here) | Native Wayland (`QT_QPA_PLATFORM=wayland`) |
|---|---|---|
| Transparency | Works: 32-bit ARGB window, about 94% of pixels fully transparent | Not used (overlay disabled) |
| Above other windows | Works: `_NET_WM_STATE_ABOVE`, stays above a normal window that is raised later | Not possible: a normal window cannot request it, and GNOME has no layer-shell |
| Keyboard focus | Not taken: the active window did not change when the overlay was shown | Taken: the window became the active window |
| Click-through | Works: empty input region, and a click reached the window underneath | Not possible: Qt 5.15 does not set a Wayland input region |
| Position and size | Exact (the work area) | The compositor decides |

Because of this, on a Wayland session the app sets `QT_QPA_PLATFORM=xcb` for itself (turn this off with `PREFER_XWAYLAND = False` in `config.py`). If you force native Wayland, the overlay checkbox is disabled and the main window and camera work as before.

Known limits:

- Mutter marks the overlay "demands attention" because it never takes focus. The overlay is hidden from the taskbar, so no notification is expected, but this was not checked visually.
- The overlay stays on the workspace where it was shown. It is not on all workspaces.
- Only the primary screen is covered.
- Always-on-top behaviour on other desktop environments, X11 sessions and fullscreen applications is untested. If the normal hints fail on your desktop, set `OVERLAY_BYPASS_WINDOW_MANAGER = True` in `config.py` for an override-redirect window. Its stacking order has not been tested.

Overlay settings (frame rate, grass size and density for a full screen, click-through, screen area) are in the "Desktop overlay" section of [`src/config.py`](src/config.py). The overlay repaints only the strips that can hold grass, which keeps its cost to roughly a quarter of one CPU core on a 1920x1080 screen.

## Privacy

Webcam frames are processed on your computer, are not saved and are never sent anywhere. The only network access is the one-time model download below, which fetches a model file and sends no camera data.

## Setup

Requires Python 3.9+ and a webcam.

```bash
# 1. Create a virtual environment
python3 -m venv .venv          # needs the python3-venv package on Debian/Ubuntu/Zorin
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Download the face landmark model (about 3.7 MB, one time)
python scripts/download_model.py
```

If `python3 -m venv` fails with "ensurepip is not available", install it with `sudo apt install python3-venv`, or use [uv](https://docs.astral.sh/uv/):

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

MediaPipe pulls in `opencv-contrib-python` as a dependency. Having it alongside `opencv-python` is harmless for this project.

## Run

```bash
python src/main.py             # main window
python src/main.py --overlay   # also show the desktop grass overlay
```

Click **Start monitoring**. Close the window or click **Stop monitoring** to release the camera.

## Configuration

All thresholds and timing constants are in [`src/config.py`](src/config.py): camera index and resolution, processing frame rate, the EAR close/open thresholds, and blink duration limits. If the wrong camera opens, change `CAMERA_INDEX` (some laptops expose a metadata node as `/dev/video1`).

## Project layout

```text
src/
  main.py                  entry point
  config.py                central thresholds and constants
  app/application.py       dependency checks, Qt start-up
  camera/
    camera_worker.py       webcam thread, emits frames and measurements
    landmarks.py           MediaPipe face landmarks
    blink.py               EAR and blink detection (no Qt/OpenCV dependency)
  graphics/
    grass_blade.py         blade parameters and Bézier outline
    grass_scene.py         blade generation and painting
    grass_widget.py        animated Qt widget (timer, growth easing)
  ui/
    main_window.py         main window
    overlay.py             transparent click-through desktop overlay
scripts/download_model.py  one-time model download
models/                    downloaded model (not committed)
```

## Troubleshooting

- **"Could not open camera"**: close other apps using the webcam, check `ls /dev/video*`, confirm your user is in the `video` group, or change `CAMERA_INDEX`.
- **"Face landmark model not found"**: run `python scripts/download_model.py`.
- **Missing package message**: re-run `pip install -r requirements.txt` inside the virtual environment.
- **No face detected**: face the camera in good light. The EAR shows an em dash when no measurement exists.
- **Qt platform errors on Wayland**: the app runs through XWayland by default. Try `QT_QPA_PLATFORM=xcb python src/main.py`.
- **Overlay checkbox is disabled**: Qt is running on native Wayland. Start with `QT_QPA_PLATFORM=xcb`.
- **Qt prints "Ignoring XDG_SESSION_TYPE=wayland on Gnome"**: harmless. It only reports that Qt uses XWayland.
