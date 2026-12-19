# TouchGrass

A local-first desktop wellness app that uses your webcam to estimate your blink rate and monitoring-session time, turns them into an approximate wellness score, and shows the result as procedural grass. Linux (Zorin OS) first, Windows planned.

See [DPR.md](DPR.md), [requirements.md](requirements.md) and [design.md](design.md) for the full scope.

## Current status

Implemented:

- **M1:** webcam capture (OpenCV) on a background thread, face landmarks (MediaPipe Face Landmarker, CPU), EAR and blink counting, and a PyQt5 window with the preview, EAR, blink count and monitoring status. The camera is released on stop, window close and SIGINT/SIGTERM.
- **M2:** a procedural grass renderer shown in the main window (see below).
- **M3:** a transparent, click-through desktop overlay that shows the same grass along the bottom and sides of the screen (see below).
- **M4:** a live wellness assessment from blink behaviour and monitoring-session time, shown in the window and driving the grass (see below).
- **M5:** break reminders and break management: a reminder window, a countdown, and a completed break that reduces the session penalty (see "Break reminders").

Not implemented yet: distance and posture estimation (see "Distance and posture"), Qur'an Reflection Mode, saved calibration or history. Only the break settings are saved.

## Wellness assessment

The wellness score is an **approximate digital wellness indicator, not a medical assessment**. It is heuristic and not clinically validated. All of it runs on your computer.

Start monitoring and the window shows the overall score (0 to 100), the current blink rate, the blink monitoring status, the monitoring session time, and each indicator with its weight. Everything is computed on the camera thread and sent to the window as immutable snapshots through a Qt signal (4 per second).

### How the score is built

| Part | What it measures | Score 0-100 |
|---|---|---|
| Blink behaviour (weight 60%) | Blinks per minute over a rolling 60 s window | 100 at 15 or more blinks/min, 0 at 5 or fewer, linear in between. Capped at 35 during a sustained low rate. |
| Session duration (weight 40%) | Uninterrupted time in this TouchGrass monitoring session | 100 up to 20 min, 0 from 90 min, linear in between. |

The **overall score** is the weighted mean of the indicators that have a valid reading, smoothed over time: it falls with a 15 s time constant and recovers more slowly (30 s). The grass growth is 0 at an overall score of 85 or more and 1 at 25 or less, linear in between. Every number above is in the "Wellness monitoring" section of [`src/config.py`](src/config.py).

How it behaves:

- **Blink rate** counts only time with a tracked face. It is not reported until 30 s of tracked time exist (the window shows "Calibrating"), and blinks in the first 3 s after a face is found are ignored. The rate is smoothed (8 s time constant), so one blink changes it by a fraction of a blink per minute.
- **Sustained low blinking** means the smoothed rate stays below 9 blinks/min for 30 s of tracked time. It ends only when the rate stays at 11 or more for 15 s. The status line shows "Low blink rate" and then "Sustained low blink rate".
- **One missed blink or a short tracking loss** does not move the grass: the rate is averaged over a minute, and the score is smoothed. After the face is lost, the last blink reading is held for 10 s, then marked unavailable. If the face stays away for 30 s, the old blink data is discarded and the rate calibrates again.
- **Missing data is never counted as healthy.** An unavailable indicator is left out of the overall score, and the panel says so ("Based on: Session duration only"). While blink data is missing after it was available, the score can still fall but cannot rise.
- **Session time** measures this TouchGrass monitoring session only, not system-wide screen time. It starts when monitoring starts and resets when you stop and start again. If your face is absent for 2 minutes, that counts as a break and the uninterrupted timer restarts when you return.
- **Stopping monitoring** (or a camera error) clears the assessment, and the grass eases back to nothing, because there is no assessment to show.

### Demo mode

Tick **Demo mode (simulated wellness)** to drive the overall score and the grass from a slider instead of the webcam. A banner marks the whole panel as simulated, and the real measurements keep showing. Demo mode also speeds up the break timers (see "Break reminders"). Demo controls are disabled unless demo mode is on. The grass density and height sliders are ordinary settings and always work.

### Distance and posture

I checked whether relative screen distance can be estimated from the landmarks already in use. The distance between the outer eye corners is available with no extra model, but on this webcam it varied by 1.8% frame to frame, and a 1 s average still moved about 4.7% while sitting still. Turning the head also shrinks it, which looks like moving away. A usable "too close" indicator would need a calibration step, a tolerance of 10 to 15%, and yaw compensation. Posture needs shoulders, which the face model does not provide, so it would need MediaPipe's pose model (another download and more CPU). Neither was added, to keep the core stable. They are candidates for a later milestone.

## Break reminders

While monitoring runs, TouchGrass reminds you to take a break after a set amount of work. Everything here runs on your computer.

**The flow**

1. After the work interval (default 30 minutes of monitoring), a reminder window opens in the top-right corner. It stays until you act on it.
2. **Start Break** begins the countdown (default 5 minutes). **Remind Me Later** hides the reminder and asks again after the snooze period (default 5 minutes). Closing the window or pressing Esc counts as Remind Me Later.
3. During the break the window shows the time left and a progress bar. **End Break Early** stops it.
4. When the timer finishes, a completion message appears (it hides itself after 20 seconds, or press **Back to Work**).

Nothing counts down until you press Start Break. You can also start a break yourself with **Take a break now**.

**The reminder window is separate from the grass overlay.** The overlay stays click-through. The reminder is an ordinary window that accepts clicks, stays above other windows, and appears without taking keyboard focus, so a keystroke meant for your work is not swallowed. It is always the one reminder window, so reminders and countdowns cannot be duplicated.

**Settings.** Press **Settings...** in the main window to turn reminders on or off and to set the work interval, the break length and the Remind Me Later delay. Changes apply at once and are saved (in `~/.config/TouchGrass/TouchGrass.conf`, break settings only; no camera data is ever saved). A break already running keeps the length it started with. Defaults and limits are in the "Break reminders" section of [`src/config.py`](src/config.py).

**How breaks change the wellness assessment**

- **During a break** the assessment is paused. Scores, the grass level and the uninterrupted time are held, and the panel says "Paused during your break". Frames from the break are not counted as screen use.
- **When a break ends** the uninterrupted session time is reduced by the share of the break you took. A full break resets it. A break ended after 40% of its time removes 40%. This only changes the session indicator's input. The overall score is never set: it keeps its value and moves toward the new target at the normal recovery speed, so the grass shrinks gradually, not at once. A poor blink rate still counts, and the overall score stays below 100 until your blinking recovers too.
- **Blink data** older than the 60 s window ages out after a break. After a long break the rate is calibrated again (about 35 s), and until it is, the score can fall but not rise. That is the same "missing data is never healthy" rule as in M4, and the panel explains it.
- **Walking away** for 2 minutes already counts as a break in the session timer (see above). It also restarts the reminder timer and withdraws a waiting reminder.

**Monitoring stop, restart and camera problems**

- Stopping monitoring, or a camera failure, withdraws a waiting reminder and discards the work timer. Restarting begins a new interval, and the reminder does not come back at once.
- A break that is already running keeps counting down, because it is your rest time and does not need the camera. Monitoring cannot restart until it ends, and the Start button says why. When it ends, the completion message shows, and the assessment is not resumed because there is no live session.
- Quitting the app closes the reminder window and releases the camera.

### Demo mode for breaks

Turning on **Demo mode** also runs every break timer 60 times faster (simulated time): the work interval, the snooze and the countdown. A 30 minute interval takes 30 seconds and a 5 minute break takes 5 seconds, so you can walk through the whole workflow quickly. The reminder window, the wellness panel and the status line all say so ("DEMO MODE: timers run 60x faster (simulated time)"). Demo mode does not change the real wellness measurements, and the demo score slider still replaces the score for the grass only. Turn it off to return to real time. The speed-up is `BREAK_DEMO_TIME_SCALE`.

### Linux behaviour of the reminder

Tested on Zorin OS (GNOME Shell 46, Wayland session, Qt through XWayland) with real mouse clicks injected through the X server:

| Check | Result under XWayland (the default here) |
|---|---|
| Visible, on screen, above other windows | Yes: it is viewable, marked always-on-top, and sits on top of the window stack, above the grass overlay |
| Keyboard focus | Not taken when the reminder appears (the active window did not change) |
| Start Break, Remind Me Later, End Break Early, Back to Work | All work with real clicks |
| Grass overlay still click-through while the reminder shows | Yes: a click passed through the overlay to the window below |
| Native Wayland (`QT_QPA_PLATFORM=wayland`) | The reminder opens and its buttons work, but it takes focus, and the compositor chooses its position and stacking. Use the default XWayland. |

A window manager places a window that does not take focus just above the focused window, which can put it below the always-on-top grass overlay. The reminder therefore raises itself again shortly after it appears, and when the overlay is shown.

## Procedural grass

Grass is drawn at runtime with `QPainter` and `QPainterPath`; no image is used. Each blade is a tapered shape made of two cubic Bézier curves, with its own height, width, lean, S-bend, colour, sway phase and sway speed. Blades are generated once from a fixed seed (`GRASS_SEED`), so the layout is the same on every run.

- **Layers:** three layers (tall dark, medium, short bright) are drawn back to front for depth. Each blade is shaded from a darker base to a lighter tip.
- **Placement:** blades grow along the bottom edge and climb the left and right edges. Patches of lean, height and hue vary smoothly along each edge, so the grass looks clumped, not evenly spaced.
- **Animation:** blades sway with sinusoidal motion plus a faster harmonic. A slow travelling gust varies the wind strength. The widget repaints at `GRASS_FPS` (30) and pauses when hidden.
- **Growth:** growth is a level from 0 to 1. Each blade has its own start threshold, so low growth gives sparse, short grass, and higher growth adds more and taller blades, with the side grass appearing from about 30% growth. The displayed level eases toward the target (`GRASS_GROWTH_SMOOTHING_S`), so changes never jump.
- **Density and height:** both are adjustable. Density hides or shows blades from a fixed pool, so dragging the slider does not reshuffle the layout.

The window has **Grass density** and **Grass height** sliders next to the grass. The growth level comes from the live wellness score, or from the demo-mode slider (see above). One eased growth value feeds both the preview and the desktop overlay, so they always show the same level.

The renderer does not import the camera code or the wellness code, and runs entirely on the GUI thread. To drive it from code:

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

Tick **Show grass overlay on the desktop** in the main window, or start with `python src/main.py --overlay`. The overlay is a frameless, translucent window that draws the existing grass renderer straight onto the desktop, growing from the bottom edge and the side edges of the primary screen. It is shown above normal windows, does not take keyboard focus, and passes mouse clicks through to whatever is underneath. The main window stays available for monitoring and controls, and the growth level, density and height drive both the preview and the overlay.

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

Overlay settings (frame rate, grass size and density for a full screen, click-through, screen area) are in the "Desktop overlay" section of [`src/config.py`](src/config.py). The overlay repaints only the strips that can hold grass, which keeps its cost to roughly 30 to 45% of one CPU core on a 1920x1080 screen (measured on top of the camera and preview).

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

Click **Start monitoring**. Calibration takes about 35 seconds before a blink rate appears. Close the window or click **Stop monitoring** to release the camera.

## Tests

The tests use only the standard library. They cover blink-rate calculations with synthetic timestamps, sustained low blinking and recovery, session timing, scoring, whole-session scenarios (missed blink, tracking loss, camera disconnection), the worker with a fake camera, and the window (growth sync between the preview and the overlay, demo mode, layout). For breaks they cover reminder timing, snooze, duplicate prevention, the countdown, early end, stop/restart and camera failure during a reminder or a break, break credit and gradual wellness recovery, saved settings, demo-mode timing, and one end-to-end simulation of the wellness monitor, break workflow, window, preview and overlay together.

```bash
python -m unittest discover -s tests
QT_QPA_PLATFORM=xcb python -m unittest discover -s tests -p "test_main_window*.py"   # with real fonts, on a desktop
```

## Configuration

All thresholds and timing constants are in [`src/config.py`](src/config.py): camera index and resolution, processing frame rate, the EAR close/open thresholds, blink duration limits, the grass and overlay settings, and the wellness settings (blink-rate window, thresholds, session limits, score weights and smoothing, and the grass mapping). If the wrong camera opens, change `CAMERA_INDEX` (some laptops expose a metadata node as `/dev/video1`).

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
  app/settings.py          saved break settings (QSettings)
  services/
    break_manager.py       break reminder, snooze and countdown logic (no Qt)
  wellness/                no Qt/OpenCV dependency
    blink_rate.py          rolling blink rate, smoothing, sustained-low detection
    session.py             monitoring-session timing and break detection
    evaluator.py           indicator scores, weighted overall score, grass growth mapping
    monitor.py             combines the above into snapshots
    models.py              immutable snapshot types sent to the UI
  graphics/
    grass_blade.py         blade parameters and Bézier outline
    grass_scene.py         blade generation and painting
    grass_widget.py        animated Qt widget (repaint timer)
    growth.py              eased growth level
  ui/
    main_window.py         main window, demo mode, shared growth
    wellness_panel.py      wellness display
    break_dialog.py        the reminder / countdown / completion window
    break_controller.py    connects the break logic, the window and a timer
    settings_dialog.py     break settings window
    overlay.py             transparent click-through desktop overlay
tests/                     unit and integration tests (unittest)
scripts/download_model.py  one-time model download
models/                    downloaded model (not committed)
```

## Troubleshooting

- **"Could not open camera"**: close other apps using the webcam, check `ls /dev/video*`, confirm your user is in the `video` group, or change `CAMERA_INDEX`.
- **"Face landmark model not found"**: run `python scripts/download_model.py`.
- **Missing package message**: re-run `pip install -r requirements.txt` inside the virtual environment.
- **No face detected**: face the camera in good light. The EAR shows an em dash when no measurement exists.
- **Qt platform errors on Wayland**: the app runs through XWayland by default. Try `QT_QPA_PLATFORM=xcb python src/main.py`.
- **The reminder does not appear**: check that monitoring is running (reminders count monitoring time), that reminders are on in **Settings...**, and that the interval has passed. The status line under the buttons shows the time left. Try Demo mode to see it in seconds.
- **The reminder appears behind the grass or takes focus**: you are probably on native Wayland. Start with `QT_QPA_PLATFORM=xcb`.
- **Start monitoring is greyed out**: a break is in progress. It becomes available when the break ends.
- **Overlay checkbox is disabled**: Qt is running on native Wayland. Start with `QT_QPA_PLATFORM=xcb`.
- **Qt prints "Ignoring XDG_SESSION_TYPE=wayland on Gnome"**: harmless. It only reports that Qt uses XWayland.
