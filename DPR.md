# Detailed Project Report (DPR)

## TouchGrass: A Webcam-Based Desktop Digital Wellness Application

| Field | Details |
|---|---|
| Project type | Software development / digital wellness technology |
| Development stage | Functional minimum viable product (MVP) |
| Development approach | Individual development |
| Initial platform | Linux (Zorin OS) |
| Planned platform | Windows |
| Project model | Open source |
| Development sprint | Three-hour hackathon sprint |
| Repository | https://github.com/zeethdaleel/touchgrass |

## 1. Executive Summary

TouchGrass is a webcam-powered desktop application designed to encourage healthier computer-use habits. It monitors selected behaviours associated with prolonged screen use, including blink frequency, approximate viewing distance, sitting posture and uninterrupted screen time.

Unlike conventional reminder applications that rely only on fixed schedules, TouchGrass combines behavioural estimates with configurable break reminders. Its central visual feature is a procedural grass animation: grass grows across the desktop overlay in response to the user's wellness indicators. The visual feedback is intended to make otherwise easy-to-ignore habits more noticeable.

The application is designed for local processing. Webcam frames are analysed on the user's computer and are not sent to a cloud service.

An optional Qur'an Reflection Mode is planned for Muslim users. At a configurable interval, initially one hour, the application displays one Qur'anic Ayah in Arabic with an English translation. The rest of the screen is temporarily blurred or obscured. The configured break timer begins after the Ayah has been displayed.

The immediate objective is a demonstrable Linux MVP. Windows support, richer analytics and further refinements are part of the future roadmap. The project will be released as open source.

## 2. Introduction and Background

Computers are central to education, employment, research and communication. Extended computer sessions can involve sustained visual attention, reduced blinking, unsuitable viewing distance and prolonged static sitting.

Many existing reminder tools rely on fixed intervals. They may remind users without considering their current behaviour, and they do not necessarily provide feedback about blinking, viewing distance or posture.

TouchGrass proposes a behaviour-responsive desktop wellness tool. It combines webcam-based estimates, configurable break scheduling and an animated visual metaphor to encourage users to pause and adjust their screen habits.

## 3. Problem Statement

Prolonged and uninterrupted computer use can be accompanied by behaviours that users may not readily notice, including:

- Reduced blinking during sustained visual attention.
- Working closer to the display than intended.
- Slouching or adopting a forward-head position.
- Remaining at the computer for long periods without a break.
- Limited awareness of personal screen-use patterns.

A lightweight application that provides timely, understandable feedback may help users become more aware of these behaviours and establish regular breaks without requiring wearable devices or additional sensors.

## 4. Aim and Objectives

### 4.1 Aim

To develop an accessible, webcam-based desktop wellness application that estimates selected computer-use behaviours and encourages healthier screen habits through visual feedback and configurable breaks.

### 4.2 Objectives

1. Capture webcam frames locally using OpenCV.
2. Estimate blink frequency using facial landmarks and Eye Aspect Ratio (EAR).
3. Estimate relative screen distance using facial measurements and user calibration.
4. Estimate posture changes using available facial and upper-body landmarks.
5. Track uninterrupted screen-use duration.
6. Combine monitoring indicators into an overall wellness score and display individual indicators.
7. Generate procedural grass that responds to the wellness score.
8. Provide a desktop overlay and a break reminder when configured thresholds are reached.
9. Provide an optional Qur'an Reflection Mode that displays one Arabic Ayah and an English translation before a scheduled break.
10. Prioritise local processing and minimise collection or retention of personal data.
11. Establish a shared codebase that can later be packaged for Linux and Windows.

## 5. Proposed Solution

TouchGrass consists of four monitoring functions, a wellness evaluation layer and a visual feedback system.

### 5.1 Blink-rate estimation

Facial landmarks around the eyes are used to calculate EAR. Changes in EAR are evaluated over time to detect eye closures and count blinks. Blink frequency is estimated over a rolling time window and compared with configurable thresholds.

Blink rate varies between individuals and circumstances. The application will present this as an approximate behavioural indicator, not a diagnosis or a definitive measure of eye strain.

### 5.2 Relative screen-distance estimation

Facial landmark measurements are used as a proxy for the user's distance from the webcam. A calibration step establishes a personal reference while the user sits at their preferred viewing distance. Subsequent measurements are compared with that reference.

This approach estimates relative changes. It does not guarantee an accurate physical distance in centimetres without suitable camera calibration and assumptions about camera geometry.

### 5.3 Posture estimation

The application uses visible facial and upper-body landmarks to estimate changes from a calibrated upright position. It may identify sustained forward-head movement or slouch-like changes when the required landmarks are visible.

A single webcam view cannot provide a complete clinical or ergonomic assessment. Camera placement and visibility affect reliability.

### 5.4 Screen-time monitoring

TouchGrass tracks the duration of an uninterrupted work session. Users can configure break intervals and break duration. A 20-20-20-inspired reminder may be offered as a preset.

### 5.5 Wellness score

The four indicators contribute to an overall wellness score. Individual indicator values or states remain visible so that users can understand what is affecting the score.

The score is a product feedback mechanism. It is not a validated health metric. Weights, thresholds and smoothing will be configurable during development and refined through testing.

## 6. Procedural Grass Visualisation

The defining feature of TouchGrass is its responsive grass animation.

Grass blades are drawn programmatically rather than displayed as a static image. Each blade can vary in height, curvature and sway. The system uses the wellness state to adjust growth speed and density.

- More favourable behaviour results in slower growth.
- Sustained unfavourable indicators increase growth.
- Grass spreads from the bottom and, where appropriate, the edges of the overlay.
- Growth and animation are smoothed to avoid abrupt visual changes.

When the grass reaches a configured coverage threshold, the application displays a break reminder. The selected initial interaction is a persistent but dismissible overlay, rather than an unconditionally forced full-screen lock.

## 7. Optional Qur'an Reflection Mode

Qur'an Reflection Mode is an optional experience intended for Muslim users. It does not affect the core monitoring functions and is disabled unless the user enables it.

### Intended flow

1. The user enables the mode and selects an interval. The initial default is one hour.
2. At the scheduled interval, the application presents one Ayah in Arabic with an English translation.
3. The rest of the screen is temporarily blurred or obscured to reduce distraction.
4. After the Ayah has been displayed, the configured break timer begins.
5. The user completes the break and returns to work.

A verified digital Qur'an source must be selected during implementation. The application must retain source and translation attribution, avoid modifying the Arabic text, and distinguish the translation from the original text. If reliable offline content is not available, the feature should not silently display unverified text.

## 8. Technical Architecture

The initial application uses a Python-based architecture intended for local execution.

| Component | Technology | Responsibility |
|---|---|---|
| Core application | Python | Application logic and coordination |
| Camera and image processing | OpenCV | Webcam capture and frame handling |
| Landmark detection | MediaPipe | Facial and, if available, pose landmarks |
| Desktop interface | PyQt5 | Windows, controls and overlay |
| Procedural graphics | QPainter | Grass rendering and animation |
| Numerical operations | NumPy | Landmark calculations and signal processing |
| Packaging | PyInstaller | Later application packaging |

### 8.1 Main application components

**Camera input:** Captures frames from the built-in webcam and manages camera lifecycle.

**Detection pipeline:** Extracts landmarks and estimates blink events, relative distance and posture.

**Wellness evaluator:** Smooths measurements, applies thresholds and calculates an overall score.

**Overlay and renderer:** Displays the desktop interface, grass animation and reminders.

**Break manager:** Tracks work intervals, break duration and optional reflection-mode scheduling.

**Settings and persistence:** Stores user preferences locally. Persistent monitoring history should remain optional.

## 9. Privacy and Data Handling

Local processing is a core design requirement.

- Webcam frames should be processed on the user's computer.
- Raw webcam footage must not be transmitted to external servers.
- The application should not record or save webcam video by default.
- Monitoring history, if introduced, should be stored locally and be user-controllable.
- Network access should not be required for core monitoring.
- Any external Qur'anic text source must be clearly disclosed and should not receive webcam data.

## 10. Development Methodology

The project will be built incrementally. Each component should be tested independently before integration.

1. Verify webcam access and desktop compatibility.
2. Implement webcam capture and blink estimation.
3. Add relative distance and posture estimation with calibration.
4. Build and test the PyQt5 overlay.
5. Implement procedural grass rendering and animation.
6. Connect the wellness evaluator to grass growth.
7. Add break reminders and configurable duration.
8. Implement Qur'an Reflection Mode if the core workflow is stable.
9. Test the integrated application and prepare the demonstration.

## 11. Three-Hour MVP Plan

The three-hour deadline requires a strict distinction between essential functionality and future work.

| Priority | Deliverable | Demonstration target |
|---|---|---|
| 1 | Webcam and landmarks | Camera starts and landmarks are visible |
| 2 | Blink estimation | Live EAR and blink count |
| 3 | Distance and posture | Basic calibrated estimates, if feasible |
| 4 | Desktop overlay | Functional PyQt5 overlay |
| 5 | Procedural grass | Grass visibly animates and responds to a test signal |
| 6 | Break reminder | Configurable break experience |
| 7 | Presentation | Clear live demonstration |

The most important fallback is a stable visual demonstration. If one of the computer-vision indicators proves unreliable, it should be labelled experimental or omitted from the live demo rather than presented as validated.

The wellness score and Qur'an Reflection Mode should be integrated only if the core webcam-to-overlay workflow is stable. Features not completed must be identified as planned work.

## 12. Testing and Evaluation

### Functional tests

- Webcam initialises and releases correctly.
- Face and eye landmarks are detected under reasonable lighting.
- Blink events are counted without excessive false detections.
- Calibration establishes a usable baseline.
- Distance and posture estimates respond to deliberate changes.
- Work-session and break timers behave as configured.
- Grass growth responds to changing wellness inputs.
- The overlay remains usable and can be dismissed as intended.
- Reflection mode displays correctly and starts the break timer after the Ayah.

### Performance tests

- CPU usage on a standard laptop.
- Webcam processing responsiveness.
- Animation smoothness.
- Application stability over an extended session.
- Behaviour when the face leaves the camera frame.
- Compatibility with the Linux desktop compositor.

### Limitations

Webcam-based measurements are affected by lighting, camera position, image quality, glasses, landmark visibility and individual variation. Distance estimation is relative unless camera geometry is calibrated. Posture estimation from one camera angle is approximate.

TouchGrass is a wellness and habit-awareness tool, not a medical device. It must not be used to diagnose or treat a medical condition.

## 13. Feasibility

### Technical feasibility

The application uses established Python and computer-vision libraries and is intended to run on CPU-only laptop hardware. The main technical risks are landmark reliability, desktop overlay behaviour and library compatibility.

### Financial feasibility

The project has no cash budget. Development will use open-source software and the Kiro credits and Nebius tokens made available for the hackathon.

### Operational feasibility

The initial build will target Zorin OS. Windows support will be addressed later through testing and platform-specific packaging. The aim is to retain one shared Python codebase.

## 14. Expected Outcomes

The immediate outcome is a working Linux prototype that demonstrates as many of the following as can be implemented reliably:

- Live webcam monitoring.
- Blink-frequency estimation.
- Basic distance and posture estimates.
- Continuous screen-time tracking.
- Overall wellness score and individual indicators.
- Responsive desktop overlay.
- Procedural grass animation.
- Configurable break reminder.
- Optional Qur'an Reflection Mode, if completed within the sprint.

The public GitHub repository will contain the source code and project documentation.

## 15. Future Development

Future work may include:

- Windows support and automated cross-platform releases.
- Improved calibration and more robust posture estimation.
- Better wellness scoring and threshold personalisation.
- Daily and weekly statistics.
- User-controlled session history.
- More polished animations and desktop integration.
- Verified Qur'anic content with selectable, attributed translations.
- Accessibility settings and additional languages.
- Automated testing and release packaging.
- Community contributions and transparent issue tracking.

## 16. Open-Source Strategy

TouchGrass will be developed in a public GitHub repository. The repository will host the source code, issue tracking, documentation and releases.

A suitable open-source licence should be selected before the first public release. Third-party libraries, models, datasets and Qur'anic content must retain their respective licences and attribution requirements.

## 17. Conclusion

TouchGrass combines webcam-based behavioural estimates with responsive visual feedback to encourage healthier computer-use habits. Its procedural grass animation turns screen habits into a visible reminder, while configurable breaks provide a practical opportunity to pause.

The optional Qur'an Reflection Mode adds a user-controlled reflection experience for Muslim users. Local processing and open-source development are central to the project's design.

The immediate goal is a reliable Linux MVP that demonstrates the core monitoring and visual feedback loop. Further accuracy improvements, analytics and Windows support will follow as future development.
