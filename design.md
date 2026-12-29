# TouchGrass — Product and Technical Design

**Version:** 0.1  
**Status:** Initial design specification  
**Initial platform:** Linux (Zorin OS)  
**UI framework:** PyQt5  
**Graphics:** QPainter  
**Repository:** https://github.com/zeethdaleel/touchgrass

## 1. Design Goals

TouchGrass should feel like a polished desktop wellness product, not a diagnostic dashboard or a conventional Python utility.

The design should:

1. Make the user's current monitoring state easy to understand.
2. Keep the main interface calm and uncluttered.
3. Make grass the central visual identity and feedback mechanism.
4. Keep reminders noticeable without making the computer unusable.
5. Make webcam monitoring and optional features user-controlled.
6. Work locally and degrade gracefully when tracking or compositor features are unavailable.

## 2. Product Experience

The main experience has five states:

1. **Welcome and setup** — explain camera use and privacy; request camera access.
2. **Calibration** — establish a comfortable viewing position and upright posture.
3. **Monitoring** — show compact indicators and grow grass in response to behaviour.
4. **Break reminder** — show a persistent, dismissible reminder when the trigger is reached.
5. **Optional reflection and break** — display an Ayah, temporarily obscure the rest of the screen, then start the configured break timer.

The user must be able to pause or stop monitoring. Camera status should remain visible.

## 3. Information Architecture

### Main window

- Dashboard
- Monitoring controls
- Calibration
- Break settings
- Qur'an Reflection Mode settings
- About and privacy information

### Dashboard content

- Monitoring status
- Overall wellness score
- Blink-rate estimate
- Relative distance indicator
- Posture indicator
- Continuous session timer
- Grass preview or live grass scene
- Start, pause and stop controls

The dashboard should favour a small number of useful indicators over dense charts.

## 4. Interface Layout

### 4.1 Main dashboard

Suggested structure:

```text
+----------------------------------------------------------+
| TouchGrass                                  Settings  (?) |
+----------------------------------------------------------+
|                                                          |
|  YOUR WELLNESS                                           |
|  [ Overall score / status ]                              |
|                                                          |
|  Blink rate       Distance        Posture                |
|  [ value ]        [ status ]      [ status ]             |
|                                                          |
|  Screen session                                           |
|  [ elapsed time ]          [ break in ... ]              |
|                                                          |
|  ------------------------------------------------------  |
|                                                          |
|                  Procedural grass scene                  |
|                                                          |
|  [ Start / Pause monitoring ]     [ Calibrate ]          |
+----------------------------------------------------------+
```

This is a structural wireframe, not a final visual specification. Typography, spacing and visual styling should be refined in the running application.

### 4.2 Desktop overlay

The overlay should be frameless and transparent or translucent where the Linux compositor supports it.

Design requirements:

- Remain above ordinary application windows where supported.
- Avoid blocking more screen area than necessary during normal monitoring.
- Render grass from the bottom edge, with optional growth along the sides.
- Use smooth growth transitions rather than sudden jumps.
- Provide a clear reminder when the grass reaches its configured threshold.
- Keep the reminder dismissible in the initial product version.
- Provide an obvious way to return to the main dashboard.

Do not assume that all Linux desktop environments support identical transparency, blur, focus or always-on-top behaviour. The implementation must be tested on the target Zorin OS session.

### 4.3 Break reminder

The reminder should communicate:

- That a break is due.
- A short explanation, such as “Time to look away and reset.”
- The selected break duration.
- A clear action to begin or continue the break.
- A dismiss action, consistent with the selected initial behaviour.

The reminder should not claim that the user is experiencing a medical problem.

### 4.4 Qur'an Reflection Mode

The reflection screen should be quiet and focused.

Content hierarchy:

1. Arabic Ayah, displayed with appropriate right-to-left layout and a font that supports Arabic shaping.
2. English translation.
3. Surah name and Ayah reference.
4. Translation/source attribution.
5. A clear transition to the configured break timer.

The rest of the screen may be blurred or covered with a translucent layer. A true desktop-wide blur is compositor-dependent; a translucent dimming layer is the fallback.

The break timer starts after the Ayah presentation, not before it. The user should be able to disable the mode entirely.

## 5. Visual Design Principles

No final colour palette or brand system is mandated by this document. The implementation should follow these principles:

- Calm, nature-inspired visual language.
- Strong contrast for important text and controls.
- Restrained use of colour; status should also be conveyed through labels or icons.
- Consistent spacing and alignment.
- Clear typography and readable numeric indicators.
- Subtle animation that does not compete with the user's work.
- Avoid excessive cards, borders, gradients or decorative elements.

The grass should be the main expressive element. The surrounding UI should remain quiet.

## 6. Grass Rendering Design

### 6.1 Rendering approach

Use `QPainter` to draw individual blades as paths or curved strokes. Avoid a single static grass image.

Each blade may have parameters such as:

- Base position.
- Height.
- Width or stroke weight.
- Curvature.
- Growth progress.
- Sway phase and amplitude.
- Small variation in orientation.

A blade can be represented by a quadratic or cubic Bézier path. Its visible height is multiplied by a growth factor between zero and one.

### 6.2 Growth model

The wellness evaluator should produce a normalised state that the renderer consumes.

A simple initial mapping:

- Better state: low growth rate.
- Intermediate state: moderate growth rate.
- Sustained poor state: higher growth rate.

The renderer should use smoothed input so brief detection noise does not cause visible jumps.

For the MVP, use deterministic or seeded blade placement where practical. This prevents the entire grass arrangement from changing unpredictably on every repaint.

### 6.3 Animation

Use a Qt timer to request repainting at a controlled rate. Do not run an unbounded animation loop.

Sway can be calculated from elapsed animation time and each blade's phase. Keep animation work lightweight and separate from webcam inference.

### 6.4 Coverage threshold

Define a configurable coverage threshold that triggers the reminder. The reminder should not depend on an exact pixel-perfect grass area calculation for the MVP; a controlled growth timer or aggregate growth value is sufficient.

## 7. Technical Architecture

Use a modular design so computer vision, scoring, rendering and desktop behaviour can be tested independently.

```text
src/
  main.py
  app/
    application.py
    settings.py
  camera/
    camera_worker.py
    landmarks.py
    blink.py
    distance.py
    posture.py
  wellness/
    evaluator.py
    thresholds.py
    session_timer.py
  ui/
    main_window.py
    overlay.py
    break_dialog.py
    reflection_view.py
    widgets/
  graphics/
    grass_scene.py
    grass_blade.py
  services/
    break_manager.py
    ayah_provider.py
```

This is a target structure, not a requirement to create every file during the three-hour sprint. Start with the smallest structure that keeps responsibilities clear.

### 7.1 Camera worker

- Owns webcam capture.
- Reads frames at a controlled rate.
- Runs landmark detection.
- Emits measurements and tracking status to the UI.
- Does not directly manipulate Qt widgets.
- Releases the camera on stop and application exit.

Use a worker thread or an appropriate Qt worker pattern so inference does not freeze the interface.

### 7.2 Detection modules

Keep each estimate separate:

- `blink.py`: EAR, closure state and blink events.
- `distance.py`: calibrated relative face-size or landmark measurement.
- `posture.py`: calibrated posture features, only when required landmarks are visible. (As built: `camera/pose.py` runs MediaPipe Pose on its own thread; `posture/` holds the measures, calibration and tracker with no Qt or MediaPipe dependency; see 7.7.)
- `landmarks.py`: shared landmark extraction and validation.

Thresholds should be centralised and easy to tune. Missing or low-confidence landmarks must result in an unavailable state, not a fabricated measurement.

### 7.3 Wellness evaluator

The evaluator receives measurements and their validity/confidence state. It returns:

- Overall score or state.
- Individual indicator states.
- A normalised grass-growth input.
- Data availability information.

Use smoothing or hysteresis so the score does not oscillate rapidly around a threshold. Keep the initial scoring model simple and document that it is heuristic, not clinically validated.

### 7.4 UI and rendering

The UI receives state updates and displays them. It should not run camera inference or complex calculations on the main thread.

The grass renderer receives a growth input and animation time. It should not know how the wellness score was calculated.

### 7.5 Break manager

The break manager owns:

- Work-session timing.
- Configured work interval.
- Configured break duration.
- Reflection-mode scheduling.
- State transitions between work, reflection and break.

Use a monotonic clock for elapsed durations so system clock changes do not distort timers.

### 7.6 Ayah provider

The Ayah provider should return structured content containing:

- Arabic text.
- English translation.
- Surah name and number.
- Ayah number.
- Translation name and attribution.
- Source reference.

Do not hard-code unverified text or generate Qur'anic wording. If a verified source is unavailable, show a clear unavailable state or defer the feature.

### 7.7 Posture monitoring (as built)

```text
camera worker thread                       pose thread               UI thread
  frame -> face landmarks -> blink           |                          |
        -> PostureRuntime.on_frame --copy--> PoseThread (5/s)          |
        <- PostureRuntime.poll  <-results--  MediaPipe Pose lite        |
           PostureTracker (rolling median, sustained deviation)        |
           CalibrationSession (median baseline, validity checks)       |
        -> WellnessMonitor (posture = third indicator)                  |
        == posture_changed / calibration_finished / wellness_changed ==> PosturePanel, WellnessPanel
                                                                      MainWindow saves the baseline (QSettings)
```

- Measures (per frame): shoulder tilt, head offset sideways and head height above the shoulders (in shoulder widths), shoulder midpoint shift sideways and up/down, and apparent shoulder width (leaning towards or away from the screen). Each has a tolerance; the deviation is the largest smoothed difference in tolerance units.
- A frame is usable only if both ears and both shoulders are visible enough and the shoulders are not well below the frame.
- States: not calibrated, measuring, unavailable, good alignment, temporary shift, sustained deviation, returning to alignment. Unavailable is never scored as poor.
- Weights with all indicators: blink 48%, session 32%, posture 20%. Without posture: blink 60%, session 40%.
- Pose inference never blocks the blink loop: the worker only copies a frame now and then and collects finished results.

### 7.8 Posture correction alerts (as built)
```text
posture_changed (PostureStatus) --> PostureAlertController --> PostureAlertManager (pure, caller time)
BreakController state (reminder/break) -- blocked -->   |              IDLE -> SUSTAINING -> ALERTING
                                                         v
                                   PostureAlertWindow: dim layer per screen (click-through, no focus)
                                                       + card (Dismiss, Snooze; no keyboard focus)
                                   visibility_changed --> MainWindow hides / restores the grass overlay
```
- Input: the tracker's smoothed deviation. Usable only for a running pose model, a scored state and a reading that is not held; readings older than 3 s count as unavailable.
- Only time above the alert threshold counts toward the sustain time. The band between the recover level (0.8) and the threshold pauses it; below 0.8 resets it.
- Closing: automatic after the recovery time below 0.8, Dismiss (latched until a genuine recovery, plus cooldown), Snooze (quiet for the snooze time), or blocked/unavailable/disabled.
- The alert never changes the wellness score or the baseline.

## 8. State Model

Suggested application states:

```text
IDLE
  |
  v
CAMERA_STARTING
  |
  v
CALIBRATION
  |
  v
MONITORING <----------------------+
  |                               |
  | break due                     | break completed
  v                               |
BREAK_REMINDER                    |
  |                               |
  | reflection mode enabled       |
  v                               |
REFLECTION                         |
  | Ayah displayed                |
  v                               |
BREAK                              |
  | timer completed               |
  +-------------------------------+
```

The user may pause or stop monitoring from supported states. Camera failure should move the application into a recoverable error or paused state, not leave stale values displayed as current.

## 9. Data and Settings

As built, the local settings file (`~/.config/TouchGrass/TouchGrass.conf`) holds the break settings and the posture calibration baseline (numbers describing the calibrated position, its camera resolution, frame count and date). No images or landmark streams are stored.

Persist only the settings needed for the product experience.

Potential settings:

- Camera device.
- Monitoring enabled/disabled.
- Calibration baseline.
- Work interval.
- Break duration.
- Reflection mode enabled/disabled.
- Reflection interval.
- Grass sensitivity.
- Optional local session history.

Do not store webcam frames. If session history is implemented, provide a way to clear it.

## 10. Platform Compatibility

### Linux first

The initial target is Zorin OS. Test:

- X11 or Wayland session behaviour.
- Webcam access and permissions.
- Transparent and always-on-top window behaviour.
- Focus and keyboard interactions.
- Display scaling and multiple monitors, if available.

### Windows later

Keep core logic platform-independent. Isolate window flags, transparency, blur and other OS-specific behaviour behind a small platform layer.

The same Python source can be developed on Linux, but a Windows executable should be built and tested on Windows or a Windows CI runner. A Linux executable and Windows `.exe` are separate deliverables.

## 11. Demo Mode

A demo mode should make the application easy to demonstrate without waiting for real-world intervals.

- Shorten work intervals.
- Shorten break duration.
- Allow controlled test values for blink, distance and posture.
- Make it obvious that demo values are simulated.
- Keep normal monitoring separate from simulated inputs.

Demo mode must not be presented as live sensor evidence.

## 12. Three-Hour Implementation Order

1. Verify Python environment and webcam access.
2. Build a camera window with face landmarks and live EAR.
3. Add blink counting.
4. Add a simple PyQt5 overlay.
5. Draw procedural grass and animate it.
6. Connect a controllable test value to grass growth.
7. Add a basic break reminder and configurable countdown.
8. Add distance/posture or reflection mode only if the core path is stable.

A working vertical slice is more valuable than several unfinished modules.

## 13. Design Risks

| Risk | Design response |
|---|---|
| Desktop compositor does not support true blur | Use translucent dimming as fallback. |
| Overlay steals focus or blocks interaction | Keep normal overlay non-modal and test window flags. |
| Landmark noise causes grass jitter | Smooth measurements and use threshold hysteresis. |
| Camera processing freezes UI | Use a worker and signal-based updates. |
| Arabic text renders incorrectly | Use a suitable Arabic font and test shaping and right-to-left layout. |
| Ayah source is unavailable | Do not invent content; defer or show unavailable state. |
| Feature scope exceeds deadline | Prioritise a complete camera-to-grass-to-reminder workflow. |

## 14. Definition of a Successful Design Implementation

The design is successfully implemented when:

- The main UI clearly shows monitoring status.
- The user can start and stop monitoring.
- The overlay is visually stable and usable on the target Linux session.
- Grass is generated and animated at runtime.
- Grass responds smoothly to wellness input.
- A break reminder appears at the configured trigger.
- The user can dismiss the initial reminder.
- Camera and UI failures are communicated clearly.
- Optional features do not compromise the core monitoring experience.
