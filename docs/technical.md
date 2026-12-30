# TouchGrass: technical details
For downloads and a short introduction see the [README](../README.md). This page covers how TouchGrass works, how it is built, and its limits.


A local-first desktop wellness app that uses your webcam to estimate your blink rate and monitoring-session time, turns them into an approximate wellness score, and shows the result as procedural grass. Linux and macOS (Apple Silicon); Windows planned.

See [DPR.md](../DPR.md), [requirements.md](../requirements.md) and [design.md](../design.md) for the full scope.

## Current status

Implemented:

- **M1:** webcam capture (OpenCV) on a background thread, face landmarks (MediaPipe Face Landmarker, CPU), EAR and blink counting, and a PyQt5 window with the preview, EAR, blink count and monitoring status. The camera is released on stop, window close and SIGINT/SIGTERM.
- **M2:** a procedural grass renderer shown in the main window (see below).
- **M3:** a transparent, click-through desktop overlay that shows the same grass along the bottom and sides of the screen (see below).
- **M4:** a live wellness assessment from blink behaviour and monitoring-session time, shown in the window and driving the grass (see below).
- **M5:** break reminders and break management: a reminder window, a countdown, and a completed break that reduces the session penalty (see "Break reminders").

- **Posture:** approximate head and shoulder alignment against a personal calibration, as a third wellness indicator (see "Posture monitoring").
- **Liquid Glass interface:** the screens from the Figma design (Overview, Wellness, Posture, Breaks, Settings, active break, onboarding, menu bar, reminders), working on real data (see "Liquid Glass interface"). It is the default on every system. `--ui classic` opens the original window (which the glass window is built on) as a developer fallback.
- **Posture correction alerts:** a full-screen reminder with a stick-figure picture when poor posture lasts a few seconds, closing by itself once you sit upright again (see "Posture correction alerts").

Not implemented yet: relative screen-distance estimation (see "Screen distance"), Qur'an Reflection Mode, session history. The break settings, the posture alert settings and the posture calibration are saved locally.

## Wellness assessment

The wellness score is an **approximate digital wellness indicator, not a medical assessment**. It is heuristic and not clinically validated. All of it runs on your computer.

Start monitoring and the window shows the overall score (0 to 100), the current blink rate, the blink monitoring status, the monitoring session time, and each indicator with its weight. Everything is computed on the camera thread and sent to the window as immutable snapshots through a Qt signal (4 per second).

### How the score is built

| Part | What it measures | Score 0-100 |
|---|---|---|
| Blink behaviour (weight 48%) | Blinks per minute over a rolling 60 s window | 100 at 15 or more blinks/min, 0 at 5 or fewer, linear in between. Capped at 35 during a sustained low rate. |
| Session duration (weight 32%) | Uninterrupted time in this TouchGrass monitoring session | 100 up to 20 min, 0 from 90 min, linear in between. |
| Posture alignment (weight 20%) | Head and shoulder alignment compared with your calibration | See "Posture monitoring". Left out until you calibrate. |

Indicators without a valid reading are left out and the others renormalised, so their ratio is kept. Without posture (not calibrated, or not visible), blink counts 60% and session 40%, as before. The panel shows each indicator's share right now, or "not counted".

The **overall score** is the weighted mean of the indicators that have a valid reading, smoothed over time: it falls with a 15 s time constant and recovers more slowly (30 s). The grass growth is 0 at an overall score of 85 or more and 1 at 25 or less, linear in between. Every number above is in the "Wellness monitoring" section of [`src/config.py`](../src/config.py).

How it behaves:

- **Blink rate** counts only time with a tracked face. It is not reported until 30 s of tracked time exist (the window shows "Calibrating"), and blinks in the first 3 s after a face is found are ignored. The rate is smoothed (8 s time constant), so one blink changes it by a fraction of a blink per minute.
- **Sustained low blinking** means the smoothed rate stays below 9 blinks/min for 30 s of tracked time. It ends only when the rate stays at 11 or more for 15 s. The status line shows "Low blink rate" and then "Sustained low blink rate".
- **One missed blink or a short tracking loss** does not move the grass: the rate is averaged over a minute, and the score is smoothed. After the face is lost, the last blink reading is held for 10 s, then marked unavailable. If the face stays away for 30 s, the old blink data is discarded and the rate calibrates again.
- **Missing data is never counted as healthy.** An unavailable indicator is left out of the overall score, and the panel says so ("Based on: Session duration only"). While blink data is missing after it was available, the score can still fall but cannot rise.
- **Session time** measures this TouchGrass monitoring session only, not system-wide screen time. It starts when monitoring starts and resets when you stop and start again. If your face is absent for 2 minutes, that counts as a break and the uninterrupted timer restarts when you return.
- **Stopping monitoring** (or a camera error) clears the assessment, and the grass eases back to nothing, because there is no assessment to show.

### Demo mode

Tick **Demo mode (simulated wellness)** to drive the overall score and the grass from a slider instead of the webcam. A banner marks the whole panel as simulated, and the real measurements keep showing. Demo mode also speeds up the break timers (see "Break reminders"). Demo controls are disabled unless demo mode is on. The grass density and height sliders are ordinary settings and always work.

### Screen distance

I checked whether relative screen distance can be estimated from the face landmarks. The distance between the outer eye corners varied by 1.8% frame to frame on this webcam, and a 1 s average still moved about 4.7% while sitting still. Turning the head also shrinks it, which looks like moving away. A usable "too close" indicator would need its own calibration, a 10 to 15% tolerance and yaw compensation, so it is not included.

## Posture monitoring

Posture is an **approximate head and shoulder alignment indicator** compared with your own calibrated position. It does not measure spinal curvature and is not a medical or ergonomic assessment. It runs locally with MediaPipe Pose Landmarker (lite), on the same frames the camera already captures, on its own thread at 5 inferences per second. No second camera stream is opened.

**Calibrating** (never automatic):

1. Start monitoring and sit in your normal, comfortable upright position, with your head and both shoulders in view.
2. Press **Calibrate Posture** in the Posture panel. An instruction and a progress bar appear.
3. Hold still for about 6 seconds. The baseline is the median of each measure over the usable frames.
4. A confirmation appears, and the button becomes **Recalibrate Posture**. **Cancel Calibration** stops it at any time, and **Clear Calibration** removes it.

Calibration is refused, with a reason, if fewer than 15 usable frames were captured (head or shoulders not visible, too dark) or if you moved too much. A refused or cancelled calibration keeps the previous one. The baseline is saved in the local settings file, so it survives restarts. Only numbers that describe your calibrated position are stored, never images, and nothing is sent anywhere.

**What is compared**, each with its own tolerance (in `POSTURE_TOLERANCE`):

- shoulder tilt;
- the head's offset sideways and its height above the shoulders (lower usually means leaning forward or slumping);
- the shoulder midpoint's shift sideways and up or down;
- how wide the shoulders appear (wider means leaning towards the screen).

The camera's depth estimate (z) varied about as much as its own size from frame to frame on this webcam, so it is not used. Forward lean comes from the 2D cues above. A laptop camera rarely sees the hips, so the torso is judged from the shoulders only.

**How it behaves:**

- Each measure is a rolling median over 4 s, so single frames and quick movements do not count. The deviation shown is the largest difference, in tolerance units ("0.4x, within tolerance").
- **Temporary shift:** out of tolerance for less than 30 s. Its cost to the posture score builds up slowly and is capped, so a brief lean costs almost nothing.
- **Sustained deviation:** out of tolerance for 30 s. The full cost can apply, gradually.
- **Returning to alignment:** back within tolerance. The cost drains away over 20 s, so recovery is gradual too.
- **Unavailable:** landmarks lost for more than 5 s. Posture is then left out of the overall score, never counted as poor. If posture had been available, the overall score cannot rise during the first 60 s of the gap.
- A calibration made at a different camera resolution is not used, and the panel asks you to recalibrate.

Posture can lower the overall score by at most its 20% weight. The overall score's usual smoothing applies on top.

**Performance, measured on this laptop** (Zorin OS, webcam at 640x480, about 20 s per run, two runs each):

| | Camera loop | CPU (share of one core) |
|---|---|---|
| Posture off | 15.6 fps | 148% |
| Posture on (pose 5.0/s, about 24 ms per inference) | 15.7 fps | 160% |

Pose inference does not lower the camera frame rate: it runs on its own thread and only a copy of about one frame in three is handed to it. Set `POSTURE_ENABLED = False` or lower `POSE_FPS` in `config.py` to save CPU. The camera itself delivers 30 fps, but the frame-rate limiter from M1 processes only about every other frame (see "Known limitations").

## Posture correction alerts
When your posture stays clearly away from your calibrated position for a few seconds, the desktop is dimmed and a card in the middle of the screen says **"Time to fix your posture"**. The card shows two stick figures drawn with QPainter (slouching and upright, no image files) and the line "Sit upright, relax your shoulders and reposition yourself comfortably." It needs a posture calibration and runs only while monitoring runs.

**When it appears**
- It uses the tracker's smoothed deviation (the 4 s rolling median, in tolerance units against your baseline), so single frames and quick movements never count.
- Only time with the deviation above the alert threshold (default 1.5x your tolerance, above the 1.0x "temporary shift" level) counts toward the sustain time (default 6 s). Between 0.8x and the threshold the timer pauses. Below 0.8x it resets, so looking sideways, stretching or shifting in your seat and coming back does not alert.
- Never while posture is unavailable (landmarks missing, shoulders out of view, pose model not running, held readings during a brief tracking loss), not calibrated, or calibrated at another resolution. Those readings stop and reset the timer and close an open alert.
- Never while a break reminder is waiting or a break is running, or while monitoring is stopped. If one of these starts during an alert, the alert closes and the break reminder is left alone.

**How it goes away**
- **By itself** once the deviation stays below 0.8x for the recovery time (default 4 s).
- **Dismiss** (or Esc, or closing the card) hides it now. It does not come back for the same slouch: a new alert needs a genuine recovery (the recovery time below 0.8x) and the cooldown to pass.
- **Snooze** hides it and silences alerts for the snooze time (default 10 min). If you are still slouching after that, a new alert follows.
- After any alert closes there is a cooldown (default 5 min) before the next one.

The alert never resets the wellness score or the calibration. The posture indicator and the score keep updating underneath. There is only ever one alert. The grass overlay is hidden while the alert shows and comes back afterwards (the overlay checkbox is not changed).

**Settings.** **Settings...** has an on/off switch, the sensitivity (threshold), the sustain time, the recovery time, the cooldown and the snooze length. Defaults and limits are in the "Posture correction alerts" section of [`src/config.py`](../src/config.py) (`POSTURE_ALERT_*`).

### Linux behaviour of the alert
Tested on Zorin OS (GNOME Shell 46, Wayland session, Qt through XWayland), with the window stack read through X properties and real clicks injected through XTEST:

| Check | Result under XWayland |
|---|---|
| Coverage | The dim layer covers the work area, 1920x1028 of the 1920x1080 screen. GNOME keeps managed windows out of the top bar, so the top bar stays visible. One dim layer is created per screen. |
| Stacking | The card is above the dim, and the dim is above ordinary windows, the main window and the grass overlay. The alert raises itself again 150 ms after it appears, as the break reminder does. |
| Keyboard focus | Not taken: the active window was the same before and after the alert appeared. The card still takes mouse clicks. |
| Dim | Translucent dark green at alpha 150 (59%), on a 32-bit ARGB window. It is click-through: a click on the dimmed area reached the window underneath. |
| Dismiss, Snooze | Both work with real clicks. Auto-dismiss, cooldown, no repeat and snooze were checked on the real desktop too. |
| Blur | Not available. GNOME offers no blur protocol to applications, so the desktop is dimmed, not blurred. The desktop is never captured. |
| Native Wayland (`QT_QPA_PLATFORM=wayland`) | Untested for the alert. Windows there cannot be positioned or kept on top, so only the card is shown, with no dim layer (the fallback). Use the default XWayland. |

## Break reminders

While monitoring runs, TouchGrass reminds you to take a break after a set amount of work. Everything here runs on your computer.

**The flow**

1. After the work interval (default 30 minutes of monitoring), a reminder window opens in the top-right corner. It stays until you act on it.
2. **Start Break** begins the countdown (default 5 minutes). **Remind Me Later** hides the reminder and asks again after the snooze period (default 5 minutes). Closing the window or pressing Esc counts as Remind Me Later.
3. During the break the window shows the time left and a progress bar. **End Break Early** stops it.
4. When the timer finishes, a completion message appears (it hides itself after 20 seconds, or press **Back to Work**).

Nothing counts down until you press Start Break. You can also start a break yourself with **Take a break now**.

**The reminder window is separate from the grass overlay.** The overlay stays click-through. The reminder is an ordinary window that accepts clicks, stays above other windows, and appears without taking keyboard focus, so a keystroke meant for your work is not swallowed. It is always the one reminder window, so reminders and countdowns cannot be duplicated.

**Settings.** Press **Settings...** in the main window to turn reminders on or off and to set the work interval, the break length and the Remind Me Later delay. Changes apply at once and are saved (in `~/.config/TouchGrass/TouchGrass.conf`, with the posture alert settings and calibration numbers; no camera data is ever saved). A break already running keeps the length it started with. Defaults and limits are in the "Break reminders" section of [`src/config.py`](../src/config.py).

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

## Liquid Glass interface
The Liquid Glass window follows the Figma export (`code.zip`, a React prototype with sample data): dark translucent charcoal surfaces, a sidebar, floating cards, a score ring, green accents, and a light appearance. It is built with Qt widgets on the same logic as before, so nothing was rewritten. A web view would have needed a second runtime and a bridge to the camera and wellness code.

| Screen | What it shows (all real data) |
|---|---|
| Overview | Score ring, live grass, session time, blink rate, posture, time to the next break, blink chart, break rhythm, and a banner for inactive, no-face, camera-unavailable and permission-denied states |
| Wellness | Blink rate, session, score, blink trend over 30 minutes, the score breakdown by indicator, EAR and blink count |
| Posture | Status, deviation, calibration (Calibrate, Cancel, Clear), the camera preview, a comparison drawing |
| Breaks | Next break timer, Start Break, interval, duration and snooze, and the breaks taken since the app started |
| Break (active) | Countdown, progress and End Break Early replace the page while a break runs |
| Settings | Monitoring, break reminders, posture alerts, appearance (dark or light), grass on the desktop, grass density and height, demo mode, privacy, clear calibration and history |
| First launch | Welcome, privacy promise and the camera-permission step (once) |
| Menu bar | A status icon with a popover (score, session, blink rate, next break, pause or resume, open) |
| Reminders | The break reminder and the posture alert use the same glass style and theme |

Not carried over from the prototype because TouchGrass has no data or feature behind them: the camera chooser, session history across runs, a "confidence" value, and the desktop preview. Breaks taken are listed only until the app closes. Sizes below 940 px fold the sidebar away (the toolbar button brings it back). The appearance choice is saved.

Platform code is isolated in `src/system/`. Linux uses `GenericServices` (unchanged behaviour). macOS uses `MacServices`, which needs the optional PyObjC packages.

### macOS status
The macOS app is built and packaged by CI (see below). It has been installed on one real Mac, where the camera could not be tested because that Mac's camera did not work. Still untested on a real Mac: the camera permission prompt and capture, `NSVisualEffectView` vibrancy and the transparent title bar, the overlay's window level and Spaces, the menu bar icon and popover, and reminder focus behaviour. The Linux window is a plain translucent tint with no real blur, and TouchGrass does not claim Apple's Liquid Glass material.

## macOS app and DMG (Apple Silicon)
macOS builds are made only by GitHub Actions on a macOS runner (`.github/workflows/macos-dmg.yml`). Nothing is cross-built on Linux. The result is `TouchGrass-<version>-macos-arm64.dmg`: a self-contained app that needs no Python, pip, Homebrew, terminal or download on the user's Mac. The camera models are inside it, and it works offline.

**Apple Silicon only.** MediaPipe 1.x, which this app uses, publishes macOS wheels for Apple Silicon only, and the last Intel-capable MediaPipe (0.10.21) needs `numpy<2` and `protobuf<5`, a different stack from the one the app is tested on. An Intel build is not made. The app needs **macOS 13 or newer** (set by OpenCV 4.13; OpenCV 5.1 would need macOS 15).

### Get the DMG
1. Open the repository's **Actions** tab, then the workflow **macOS DMG (Apple Silicon)**.
2. Pick a run (or press **Run workflow** to make a new one) and open it.
3. Under **Artifacts** download `TouchGrass-macos-arm64`, and unzip it. It holds the DMG, its `.sha256` and `BUILD-INFO.txt`, which says whether this build is signed and notarised.
4. On the Mac, optionally check it: `shasum -a 256 -c TouchGrass-*.dmg.sha256`.
5. Open the DMG and drag **TouchGrass** into **Applications**.

Pushing a tag such as `v0.6.0` publishes a GitHub release with the DMG and the Linux AppImage (`packaging/publish_release.sh`).

### Opening an unsigned build
Without Apple Developer secrets the app is signed ad hoc, which macOS does not trust. The first time, open it from Finder with **right-click, Open, Open**. If macOS still refuses, go to **System Settings, Privacy & Security** and press **Open Anyway** next to TouchGrass. A downloaded file may also need the quarantine flag removed: `xattr -dr com.apple.quarantine /Applications/TouchGrass.app`. TouchGrass asks for camera access the first time monitoring starts (**System Settings, Privacy & Security, Camera** to change it later).

### Developer ID signing and notarisation
Add these under **Settings, Secrets and variables, Actions**. Without them the build still runs and says "AD HOC" in `BUILD-INFO.txt`. Nothing is ever printed, and no credentials are stored in the repository.

| Secret | What it is |
|---|---|
| `MACOS_CERTIFICATE` | "Developer ID Application" certificate exported as `.p12`, then `base64 -i cert.p12 \| pbcopy` |
| `MACOS_CERTIFICATE_PASSWORD` | the password you set when exporting the `.p12` |
| `MACOS_SIGN_IDENTITY` | optional, e.g. `Developer ID Application: Your Name (TEAMID)`. Found automatically when empty |
| `APPLE_API_KEY`, `APPLE_API_KEY_ID`, `APPLE_API_ISSUER_ID` | App Store Connect API key for notarisation: the text of the `.p8` file, its key ID, and the issuer ID |
| `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID` | alternative to the API key |

With a certificate and one set of notarisation credentials, the app is signed with the hardened runtime and the camera entitlement, notarised, stapled, put in the DMG, and the DMG is signed, notarised and stapled too.

### What the pipeline does
1. Installs the exact versions in `packaging/requirements-macos.txt` (Python 3.12, all wheels, nothing compiled) and downloads the two MediaPipe models.
2. `packaging/verify_environment.py`: pins match, exactly one OpenCV distribution, models match `packaging/models.sha256`.
3. Runs the whole test suite on macOS (headless).
4. PyInstaller (`packaging/touchgrass.spec`) builds `TouchGrass.app` with the Python runtime, PyQt5/Qt, OpenCV, NumPy, MediaPipe (including its native `libmediapipe` engine, which is loaded with ctypes), the models and `Info.plist` (`NSCameraUsageDescription`, bundle id, version, minimum macOS 13).
5. `packaging/verify_bundle.py`: Info.plist keys, both models present with the right checksums, the engine, OpenCV, Qt cocoa plugin and Python runtime present, **every Mach-O file contains arm64**, no library loads from outside the bundle, and the bundled app passes its own `--self-check` (loads both models and runs both detectors on a frame, without a camera).
6. `packaging/sign_app.sh` signs inside-out (ad hoc, or Developer ID with hardened runtime), `packaging/notarize.sh` notarises, `packaging/build_dmg.sh` makes the DMG.
7. `packaging/verify_dmg.sh` mounts the finished DMG and verifies the app inside it again, including the signature and the camera entitlement. Then the DMG, its checksum and `BUILD-INFO.txt` are uploaded.

To check an installation yourself: `/Applications/TouchGrass.app/Contents/MacOS/TouchGrass --self-check`.

### What is and is not validated
Verified here on Linux: the packaging rules (a PyInstaller build of the same spec starts, finds its models and `libmediapipe`, and passes `--self-check`), the verification scripts (unit tests with synthetic Mach-O files), and the app's test suite on the exact pinned dependency stack. Verified only by the macOS runner, when it runs: that the build works on macOS and passes its checks and unit tests. **Not validated on a real Mac:** launching with a window, the camera permission prompt, camera capture, vibrancy, the menu bar item, the overlay, Gatekeeper behaviour, and macOS 26 rendering with Qt 5.15. Treat the first DMG as a build to try, not a release.

Build locally on a Mac only if needed: `python -m pip install -r packaging/requirements-macos.txt && python scripts/download_model.py && python -m PyInstaller packaging/touchgrass.spec --noconfirm`.

## Linux AppImage (x86_64)
`.github/workflows/linux-appimage.yml` builds `TouchGrass-<version>-linux-x86_64.AppImage`: one file with Python, Qt, OpenCV, MediaPipe and both models inside. It is built in an Ubuntu 22.04 container (`packaging/linux/docker_build.sh`, the same script for local builds and CI), so it runs on Ubuntu 22.04, Debian 12, Fedora 36 or anything newer. It needs only the system's OpenGL libraries, which every desktop has.

Build it locally with Docker (models in `models/` first): `packaging/linux/docker_build.sh`. The result is in `dist/`.

How it differs from the macOS build:
- `opencv-contrib-python-headless` instead of the normal wheel, whose own copy of Qt clashes with PyQt5's. MediaPipe is installed with `--no-deps` for that reason (`packaging/linux/install_deps.sh`).
- PyQt5 is pinned to 5.15.11 on both systems. PyQt5 5.15.13 crashes as soon as any window is shown on X11 (reproduced with a ten-line script).
- `appimagetool` is downloaded from a fixed release and checked against its SHA-256.

Checks: the bundle verifier and `--self-check` in the build container; the finished AppImage on Ubuntu 24.04 offscreen and on an X display (opening both main windows), and on Debian 12 and Fedora 41. On the development machine (Zorin OS 18) the AppImage was also run as a user would: the window opened, a real click started monitoring with the webcam, and stopping released the camera.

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

All grass values (blade counts, heights, layers, colours, sway, speed, smoothing) are in the "Grass rendering" section of [`src/config.py`](../src/config.py). Rendering cost grows with the number of visible blades. If it is slow on your machine, lower `GRASS_FPS`, `GRASS_BLADES_PER_100PX`, or set `GRASS_USE_GRADIENT = False`.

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

Overlay settings (frame rate, grass size and density for a full screen, click-through, screen area) are in the "Desktop overlay" section of [`src/config.py`](../src/config.py). The overlay repaints only the strips that can hold grass, which keeps its cost to roughly 30 to 45% of one CPU core on a 1920x1080 screen (measured on top of the camera and preview).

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
python src/main.py              # the Liquid Glass interface
python src/main.py --ui glass   # the Liquid Glass interface on any system
python src/main.py --ui classic # the original window (developer fallback)
python src/main.py --self-check # check the installation, no camera needed
python src/main.py --overlay    # also show the grass overlay at start-up
```


Click **Start monitoring**. Calibration takes about 35 seconds before a blink rate appears. Close the window or click **Stop monitoring** to release the camera.

## Tests

The tests use only the standard library. They cover blink-rate calculations with synthetic timestamps, sustained low blinking and recovery, session timing, scoring, whole-session scenarios (missed blink, tracking loss, camera disconnection), the worker with a fake camera, and the window (growth sync between the preview and the overlay, demo mode, layout). For breaks they cover reminder timing, snooze, duplicate prevention, the countdown, early end, stop/restart and camera failure during a reminder or a break, break credit and gradual wellness recovery, saved settings, demo-mode timing, and one end-to-end simulation of the wellness monitor, break workflow, window, preview and overlay together. For posture they use synthetic landmark sequences: measure extraction, calibration (steady, wild frames, not visible, too few frames, movement, a shift halfway), sustained deviations, brief movements, tracking loss and recovery, saving and loading after a restart, the weights and their renormalisation, grass smoothness and overlay sync, the pose thread's rate, and a slow pose model not slowing the blink loop.

```bash
python -m unittest discover -s tests
QT_QPA_PLATFORM=xcb python -m unittest discover -s tests -p "test_main_window*.py"   # with real fonts, on a desktop
QT_QPA_PLATFORM=xcb python -m unittest discover -s tests -p "test_posture_ui.py"
QT_QPA_PLATFORM=xcb python -m unittest discover -s tests -p "test_posture_alerts.py"
QT_QPA_PLATFORM=xcb python -m unittest discover -s tests -p "test_glass.py"
```
For posture alerts the tests use virtual time: small and large deviations, sustained triggering, brief movements and flicker around the threshold, the hysteresis band, auto-dismiss, Dismiss and Snooze (including the buttons), cooldown, no repeat while the same deviation continues, a single alert window, missing landmarks, low-confidence and stale readings (camera loss), disabling, saved settings and the Settings window, and, through the main window, break reminder and countdown interaction, hiding and restoring the grass overlay, camera disconnection, stop and shutdown, and that the score and the saved calibration are not touched.

## Configuration

All thresholds and timing constants are in [`src/config.py`](../src/config.py): camera index and resolution, processing frame rate, the EAR close/open thresholds, blink duration limits, the grass and overlay settings, and the wellness settings (blink-rate window, thresholds, session limits, score weights and smoothing, and the grass mapping). If the wrong camera opens, change `CAMERA_INDEX` (some laptops expose a metadata node as `/dev/video1`).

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
  camera/pose.py           MediaPipe Pose on its own thread (5/s)
  camera/posture_runtime.py  pose thread, tracker and calibration inside the camera worker
  posture/                 no Qt/MediaPipe dependency
    features.py            alignment measures from landmarks, deviations, tolerances
    calibration.py         median baseline and the reasons a calibration is refused
    tracker.py             rolling median, sustained deviation, gradual penalty and recovery
    alerts.py              when to show and close a posture alert (no Qt)
    status.py              what the worker reports to the panel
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
    posture_panel.py       posture status, calibration controls and deviation (classic window)
    glass/                 the Liquid Glass interface: theme, widgets, pages, window, menu bar, onboarding
  system/                  platform services: generic (Linux) and macOS (optional PyObjC)
    posture_alert_window.py   dim layers, the alert card and the stick figures
    posture_alert_controller.py  connects the alert logic, the window and a timer
    overlay.py             transparent click-through desktop overlay
tests/                     unit and integration tests (unittest)
scripts/download_model.py  one-time model download
models/                    downloaded model (not committed)
```

## Known limitations

- **Frame rate:** the camera delivers 30 fps, but the processing limiter from M1 (`PROCESSING_FPS = 30`) schedules the next frame at "now + 1/30 s". Frames arrive at that same spacing, so jitter makes it skip every other one, and about 15.7 fps are processed. Processing all 30 fps works (tested by setting `PROCESSING_FPS = 40`) but raises CPU from about 148% to 181% of one core with posture off, and to about 197% with posture on. It has not been changed.
- **Posture needs your shoulders in view.** On this laptop the shoulders sit right at the bottom edge of the image. Leaning back or tilting the screen may move them out of view, and posture then shows as unavailable.
- **Posture is camera-relative.** Moving the laptop or the screen angle changes the picture, not your posture. Recalibrate after such changes.
- **No depth:** forward lean is inferred from 2D cues, so a change in seat height can look like slumping.
- **Posture alerts dim the work area, not the top bar,** and the desktop is not blurred (see "Linux behaviour of the alert").
- **Posture alert defaults are first guesses.** In a live test, a clear forward slouch reached about 1.5x to 1.9x tolerance, so the default threshold of 1.5x needs a clear slouch. Lower it in Settings for a more sensitive alert.
- **Thresholds are first guesses.** The tolerances in `POSTURE_TOLERANCE` were set from synthetic tests and a short live session, not from a study.

## Troubleshooting

- **"Could not open camera"**: close other apps using the webcam, check `ls /dev/video*`, confirm your user is in the `video` group, or change `CAMERA_INDEX`.
- **"Face landmark model not found"** or **"Pose model not found"**: run `python scripts/download_model.py`. It downloads both models. Without the pose model, posture shows as unavailable and everything else works.
- **Posture says "Unavailable: shoulders outside the frame"** or calibration fails as not visible: sit back a little or tilt the screen so both shoulders are in view.
- **Calibrate Posture is greyed out**: start monitoring first.
- **Missing package message**: re-run `pip install -r requirements.txt` inside the virtual environment.
- **No face detected**: face the camera in good light. The EAR shows an em dash when no measurement exists.
- **Qt platform errors on Wayland**: the app runs through XWayland by default. Try `QT_QPA_PLATFORM=xcb python src/main.py`.
- **The reminder does not appear**: check that monitoring is running (reminders count monitoring time), that reminders are on in **Settings...**, and that the interval has passed. The status line under the buttons shows the time left. Try Demo mode to see it in seconds.
- **The reminder appears behind the grass or takes focus**: you are probably on native Wayland. Start with `QT_QPA_PLATFORM=xcb`.
- **The posture alert never appears**: calibrate first, keep your shoulders in view, check that alerts are on in **Settings...**, and remember the cooldown (5 min) and snooze after an earlier alert. A break reminder or a break also holds alerts back.
- **Start monitoring is greyed out**: a break is in progress. It becomes available when the break ends.
- **Overlay checkbox is disabled**: Qt is running on native Wayland. Start with `QT_QPA_PLATFORM=xcb`.
- **Qt prints "Ignoring XDG_SESSION_TYPE=wayland on Gnome"**: harmless. It only reports that Qt uses XWayland.
