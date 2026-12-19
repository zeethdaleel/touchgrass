# TouchGrass

A local-first desktop wellness app that uses your webcam to estimate blink rate and, in later releases, viewing distance, posture and screen time, with procedural grass as feedback. Linux (Zorin OS) first, Windows planned.

See [DPR.md](DPR.md), [requirements.md](requirements.md) and [design.md](design.md) for the full scope.

## Current status

This is the first vertical slice. Implemented:

- Webcam capture (OpenCV) on a background thread.
- Face landmark detection (MediaPipe Face Landmarker, CPU).
- Eye Aspect Ratio (EAR) and blink counting.
- A PyQt5 window with the webcam preview, EAR, blink count and monitoring status.
- Clean camera release on stop, window close and SIGINT/SIGTERM.

Not implemented yet: distance, posture, wellness score, procedural grass, overlay, break reminders, Qur'an Reflection Mode, settings persistence.

Blink counts are approximate behavioural estimates. TouchGrass is not a medical device.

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
python src/main.py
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
  ui/main_window.py        main window
scripts/download_model.py  one-time model download
models/                    downloaded model (not committed)
```

## Troubleshooting

- **"Could not open camera"**: close other apps using the webcam, check `ls /dev/video*`, confirm your user is in the `video` group, or change `CAMERA_INDEX`.
- **"Face landmark model not found"**: run `python scripts/download_model.py`.
- **Missing package message**: re-run `pip install -r requirements.txt` inside the virtual environment.
- **No face detected**: face the camera in good light. The EAR shows an em dash when no measurement exists.
- **Qt platform errors on Wayland**: the app runs through XWayland by default. Try `QT_QPA_PLATFORM=xcb python src/main.py`.
