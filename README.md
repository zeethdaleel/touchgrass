# TouchGrass

TouchGrass uses your webcam to notice how you are doing at the screen: how often you blink, how you sit, and how long you have been working. It reminds you to take breaks and fix your posture, and grows a little patch of grass that shows how your session is going.

Everything happens on your computer. Camera images are never saved or sent anywhere.

## Download

**[Download TouchGrass from the latest release](https://github.com/zeethdaleel/touchgrass/releases/latest)**

| Your computer | File to download |
|---|---|
| Mac with Apple Silicon (M1 or newer), macOS 13 or later | `TouchGrass-…-macos-arm64.dmg` |
| Linux PC (64-bit), Ubuntu 22.04 or similar, or newer | `TouchGrass-…-linux-x86_64.AppImage` |

You do not need to install anything else. The download contains everything TouchGrass needs and works offline.

### Mac

1. Open the `.dmg` file and drag **TouchGrass** into **Applications**.
2. Open TouchGrass. The first time, macOS says it cannot verify the app, because this version is not yet notarised by Apple.
3. Go to **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to TouchGrass.
4. Allow camera access when TouchGrass asks.

### Linux

1. Right-click the `.AppImage` file, choose **Properties**, and turn on **Allow executing file as program**.
2. Double-click it.

Or in a terminal: `chmod +x TouchGrass-*.AppImage && ./TouchGrass-*.AppImage`

## Using TouchGrass

1. The first time, TouchGrass welcomes you and explains how the camera is used. Click **Get Started**.
2. Monitoring starts. Sit in view of the camera. **Overview** shows your wellness score, blink rate, posture and the time to your next break.
3. Optional: open **Posture** and click **Calibrate posture** while sitting comfortably upright, so TouchGrass knows what good posture looks like for you.
4. Keep working. TouchGrass reminds you to take a break and tells you when your posture has slipped for a while.

Click **Stop monitoring** on the Overview to turn the camera off. **Settings** has the break timing, posture alerts, dark or light appearance and the grass on your desktop.

TouchGrass gives approximate wellness hints. It is not a medical device.

## Something not working?

- **No camera picture:** close other apps that use the camera. On a Mac, check **System Settings → Privacy & Security → Camera**.
- **Check your installation:** run TouchGrass with `--self-check`. It tests everything except the camera and prints what is wrong.
  - Mac: `/Applications/TouchGrass.app/Contents/MacOS/TouchGrass --self-check`
  - Linux: `./TouchGrass-*.AppImage --self-check`
- Still stuck? [Open an issue](https://github.com/zeethdaleel/touchgrass/issues) and include the self-check output.

## For developers

Run from source (Python 3.12):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_model.py    # downloads the two camera models, one time
python src/main.py
```

Run the tests: `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests`

How it works, how the Mac and Linux downloads are built, configuration and known limits: **[docs/technical.md](docs/technical.md)**.
