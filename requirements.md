# TouchGrass — Product and Software Requirements

**Version:** 0.1  
**Status:** Hackathon MVP specification  
**Initial platform:** Linux (Zorin OS)  
**Future platform:** Windows  
**Repository:** https://github.com/zeethdaleel/touchgrass

## 1. Purpose

This document defines the functional, non-functional and implementation requirements for TouchGrass. It distinguishes the minimum demonstrable application from features planned for later releases.

## 2. Product Scope

TouchGrass is a local desktop wellness application. It uses the laptop's built-in webcam to estimate selected screen-use behaviours and provides feedback through an animated grass overlay and configurable break reminders.

### In scope

- Webcam capture and face landmark detection.
- Blink-rate estimation.
- Calibrated, relative screen-distance estimation.
- Basic posture estimation, subject to landmark visibility.
- Continuous work-session tracking.
- Overall wellness score and individual indicators.
- Procedural grass animation.
- Desktop overlay and break reminder.
- Optional Qur'an Reflection Mode.
- Local-first data handling.
- Linux-first development, with Windows planned.

### Out of scope for the initial MVP

- Medical diagnosis or clinical assessment.
- Guaranteed physical distance measurement without camera calibration.
- Continuous recording or cloud upload of webcam footage.
- User accounts or cloud synchronisation.
- Mobile applications.
- Fully validated ergonomic or health scoring.
- Guaranteed support for every Linux desktop compositor.
- Windows release packaging during the first Linux-focused sprint.

## 3. Users and Use Cases

### Primary users

Laptop users, including students, remote workers, office employees, developers and other people who spend extended periods at a computer.

### User stories

- As a user, I want TouchGrass to use my built-in webcam so I do not need to buy additional hardware.
- As a user, I want to see my estimated blink rate so I can become more aware of prolonged staring.
- As a user, I want to calibrate my normal viewing position so distance feedback is relative to me.
- As a user, I want posture feedback based on my initial sitting position.
- As a user, I want to know how long I have worked without a break.
- As a user, I want a wellness score and individual indicators.
- As a user, I want grass to grow in response to my screen habits.
- As a user, I want to configure my break duration.
- As a Muslim user, I want to optionally see one Qur'anic Ayah in Arabic and English before a break.
- As a privacy-conscious user, I want webcam processing to remain local.

## 4. Functional Requirements

Priority labels:

- **P0 — Essential:** Required for the core MVP demonstration.
- **P1 — Important:** Implement if the core loop is stable.
- **P2 — Later:** Future release or post-hackathon work.

### 4.1 Camera and monitoring

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-001 | P0 | The application shall request access to the built-in webcam. | Camera starts successfully or a clear error is shown. |
| FR-002 | P0 | The application shall process frames locally. | No webcam frame is sent to a remote service. |
| FR-003 | P0 | The application shall detect facial landmarks. | Landmarks or derived measurements update while a face is visible. |
| FR-004 | P0 | The application shall estimate blink events using EAR. | Eye closure and reopening produce a blink count, subject to configured thresholds. |
| FR-005 | P1 | The application shall estimate blink frequency over a rolling interval. | A live rate is displayed with an indication when data is insufficient. |
| FR-006 | P1 | The application shall provide a calibration step for viewing position. | A reference measurement is recorded and subsequent values are compared with it. |
| FR-007 | P1 | The application shall estimate relative screen-distance changes. | Moving closer or farther produces a corresponding relative change under stable camera conditions. |
| FR-008 | P1 | The application shall provide an upright-posture calibration step. | A baseline is recorded and later posture estimates are compared with it. **Implemented:** user-started, about 6 s of frames, median baseline, rejected when the body is not visible or the user moves; progress, cancel, recalibrate and clear; saved locally. |
| FR-009 | P1 | The application shall estimate posture changes when required landmarks are visible. | A deliberate posture change affects the displayed estimate. **Implemented:** head and shoulder alignment compared with the baseline, rolling median, sustained-deviation detection; unavailable (never "poor") when landmarks are missing. |
| FR-010 | P0 | The application shall handle a missing face or unavailable camera. | The interface reports unavailable data and does not treat missing measurements as healthy values. |
| FR-011 | P0 | The application shall release the webcam when monitoring stops or the application exits. | The camera can be used by another application after exit. |

### 4.2 Work session and wellness evaluation

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-012 | P0 | The application shall track continuous work-session duration. | The elapsed timer updates while a session is active. |
| FR-013 | P0 | The user shall be able to configure break duration. | The selected duration is used by the break timer. |
| FR-014 | P1 | The application shall support a configurable work interval. | A reminder is triggered at the configured interval. |
| FR-015 | P1 | The application shall calculate an overall wellness score from available indicators (implemented: blink 48%, session 32%, posture 20%; unavailable indicators are left out and the rest renormalised). | The score changes when test inputs change and is not presented as a medical measurement. |
| FR-016 | P1 | The application shall display individual indicator states. | Blink, distance, posture and screen-time states can be inspected separately. |
| FR-017 | P1 | The evaluation logic shall handle unavailable measurements. | Missing data is excluded or marked unavailable rather than silently scored as healthy. |
| FR-018 | P2 | The application may provide daily or weekly statistics. | Statistics are available only if local history storage is implemented. |
| FR-019 | P2 | Users may be able to configure thresholds and score weights. | Settings persist locally and affect evaluation. |

### 4.3 Grass visualisation and overlay

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-020 | P0 | The application shall render grass procedurally. | Grass blades are drawn at runtime rather than loaded as one static background image. |
| FR-021 | P0 | Grass growth shall respond to a wellness input. | Changing a test wellness value changes growth speed or density. |
| FR-022 | P1 | Grass blades shall have visual variation. | Blade height, curvature or sway varies across the scene. |
| FR-023 | P0 | The application shall provide a desktop overlay. | The overlay displays above ordinary application content where supported by the desktop environment. |
| FR-024 | P0 | The overlay shall display a break reminder at the configured trigger. | A visible reminder appears when the trigger condition is met. |
| FR-025 | P0 | The initial reminder overlay shall be dismissible. | The user can dismiss it using the intended control. |
| FR-026 | P1 | The overlay shall support transparent or translucent rendering. | The underlying desktop remains visible where supported. |
| FR-027 | P2 | The application may support more advanced takeover effects. | Full-screen or compositor-dependent effects are tested separately and are not assumed to work on all Linux desktops. |

### 4.4 Qur'an Reflection Mode

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-028 | P1 | Reflection Mode shall be optional and disabled by default. | The user can enable or disable it in settings. |
| FR-029 | P1 | The initial default reflection interval shall be one hour. | One reflection is scheduled after the configured interval. |
| FR-030 | P1 | The application shall display one Ayah in Arabic with an English translation. | Both texts are visible and correctly associated with the same Ayah. |
| FR-031 | P1 | The rest of the screen shall be temporarily blurred or obscured during the reflection experience. | The visual effect appears while the Ayah is presented, subject to compositor support. |
| FR-032 | P1 | The break timer shall begin after the Ayah presentation. | The configured break countdown starts after the reflection step. |
| FR-033 | P1 | Qur'anic text and translation shall come from a verified source. | Source and translation attribution are recorded and displayed where appropriate. |
| FR-034 | P1 | The application shall not invent or paraphrase Qur'anic text as if it were an Ayah. | Only verified content is displayed. |
| FR-035 | P2 | Users may be able to select a translation or adjust reflection timing. | Preferences persist locally. |

### 4.5 Settings and local data

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-036 | P0 | The user shall be able to start and stop monitoring. | Camera processing follows the selected state. |
| FR-037 | P1 | User preferences shall be stored locally. | Selected settings remain after application restart. |
| FR-038 | P2 | Session history shall be optional and locally stored. | Users can disable or clear stored history. |
| FR-039 | P0 | The application shall provide a demo mode for presentation testing. | Demo mode accelerates timers and uses predictable test inputs without requiring a long wait. |

## 5. Non-Functional Requirements

### Privacy and security

- NFR-001: Webcam frames must be processed locally by default.
- NFR-002: The application must not record webcam video by default.
- NFR-003: Core monitoring must not require a cloud account.
- NFR-004: Any network-dependent content, including Qur'anic resources, must be separate from webcam processing and clearly disclosed.
- NFR-005: Local settings and history must not contain raw webcam footage.

### Performance

- NFR-006: The initial application should run on a CPU-only laptop.
- NFR-007: Camera processing must not block the user interface thread.
- NFR-008: Animation should remain responsive while monitoring runs.
- NFR-009: Frame processing and animation rates should be configurable to manage CPU usage.

### Reliability

- NFR-010: Camera failure, missing landmarks and temporary face loss must be handled without crashing the application.
- NFR-011: The application must release camera resources on exit.
- NFR-012: The UI must distinguish unavailable data from normal or healthy data.
- NFR-013: Demo mode must be clearly distinguishable from normal monitoring.

### Usability and accessibility

- NFR-014: The interface should be simple and readable.
- NFR-015: The user must be able to start and stop monitoring easily.
- NFR-016: Break duration and optional reflection mode must be user-controlled.
- NFR-017: Visual warnings should not rely on colour alone.
- NFR-018: The overlay must provide a clear way to dismiss or return to the main interface.

### Portability and maintainability

- NFR-019: Platform-specific window behaviour should be isolated from core monitoring logic.
- NFR-020: The codebase should target Linux first while avoiding unnecessary Linux-only assumptions in shared modules.
- NFR-021: Windows packaging and testing must be performed in a Windows environment or Windows CI runner.
- NFR-022: Thresholds and timing constants should be easy to locate and tune.

## 6. Initial Technical Constraints

- Development environment: Zorin OS Linux.
- Runtime: Python.
- UI framework: PyQt5.
- Computer vision: OpenCV and MediaPipe, subject to compatible package versions.
- Execution target: CPU-only.
- Budget: No cash budget; Kiro credits and Nebius tokens are available.
- Developer capacity: One developer.
- Immediate time limit: Three hours.

## 7. MVP Acceptance Checklist

The MVP is considered demonstrable when the following essential flow works:

- [ ] Application launches on the development Linux machine.
- [ ] Webcam starts and can be stopped.
- [ ] Face and eye landmarks are detected.
- [ ] Live EAR and blink count are displayed.
- [ ] A demo or test input can change the wellness state.
- [ ] The PyQt5 overlay renders above normal desktop content where supported.
- [ ] Procedural grass is visible and animated.
- [ ] Changing the wellness input changes grass growth.
- [ ] A break reminder appears and can be dismissed.
- [ ] The application exits cleanly and releases the camera.

Distance, posture, score composition, reflection mode and packaging should be demonstrated only if implemented and tested. The presentation must clearly distinguish completed, experimental and planned features.

## 8. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| MediaPipe installation or compatibility issue | High | Verify environment early; keep a simple camera-only fallback. |
| Poor lighting or face tracking | High | Show an explicit tracking status and avoid false healthy readings. |
| Unreliable distance estimate | Medium | Use relative calibration and label the result as approximate. |
| Incomplete shoulder visibility | Medium | Treat posture as unavailable when landmarks are missing. |
| Linux compositor limits transparency or blur | Medium | Test early; provide a translucent overlay fallback. |
| Three-hour deadline | High | Prioritise a complete webcam-to-grass demonstration over secondary features. |
| Incorrect religious text or translation | High | Use a verified source and preserve attribution; defer the feature if verification is unavailable. |
| Excessive CPU usage | Medium | Limit camera and animation frame rates; keep processing off the UI thread. |

### Posture monitoring (implemented)

- PR-001: Posture is an approximate head and shoulder alignment indicator compared with the user's own calibrated position. It must not be presented as a measurement of spinal curvature or a musculoskeletal assessment.
- PR-002: Pose inference uses MediaPipe Pose Landmarker (lite) locally, on frames the camera worker already captures, on its own thread at a configurable rate (default 5 per second). No second camera stream is opened.
- PR-003: Calibration is started by the user only. Frames are captured for about 6 seconds and the baseline is the median of each measure. Calibration is rejected if fewer than 15 usable frames (or under 60% of the expected frames) were captured, or if the user moved more than the configured spread. The baseline (numbers only, no images) is stored in the local settings file and survives restarts. Calibrate, Cancel, Recalibrate and Clear are provided.
- PR-004: Live posture uses a 4 s rolling median per measure. A deviation counts as sustained after 30 s out of tolerance. Until then its cost is capped, and back in alignment the penalty drains away over 20 s. Missing landmarks are shown as unavailable and excluded from the score. After posture had been available, a gap of up to 60 s cannot make the overall score rise.
- PR-005: Camera depth (z) from a single webcam proved too noisy to use, so forward lean is estimated from 2D cues (head height above the shoulders, apparent shoulder width). Hips are usually out of view on a laptop camera, so torso alignment is judged from the shoulders only.
- PR-006: All thresholds, tolerances, rates and weights are in `src/config.py`.
- PR-007: Posture correction alerts: a sustained deviation from the calibrated baseline (above a configurable threshold for a configurable time, default 1.5x tolerance for 6 s) dims the desktop and shows a centred reminder with a QPainter stick-figure illustration (slouching and upright), Dismiss and Snooze. It closes by itself after a configurable recovery time (default 4 s) back near the baseline. A cooldown (default 5 min) follows every alert. A dismissed alert does not return for the same deviation. No alert while posture is unavailable, not calibrated, monitoring is stopped, or a break reminder or break is active. The grass overlay is hidden during the alert and restored afterwards. The alert never changes the score or the baseline. The main settings are in the Settings window.

## 9. Future Releases

Potential post-MVP work:

- Relative screen-distance estimation (FR-006, FR-007; not implemented).
- Posture with hip landmarks where the camera can see them, and an optional desk-camera mode.
- Improved scoring and personal calibration.
- Local session history and statistics.
- User-configurable thresholds.
- Verified offline Qur'anic content and translation choices.
- Windows build and compatibility testing.
- Automated Linux and Windows releases.
- Accessibility improvements and localisation.
- Expanded automated tests and documentation.

## 10. Definition of Done

A feature is complete only when it works in the application, has been tested under its intended conditions and is represented accurately in the README and presentation. A mock-up, planned feature or unverified estimate must not be described as a completed capability.
