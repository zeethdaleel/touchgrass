"""Download the MediaPipe face landmark model (one-time, ~3.7 MB).

This is the only network access in the project. It fetches a model file and
sends no camera data. Run from the project root: python scripts/download_model.py
"""

import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import config  # noqa: E402


def main() -> int:
    target = config.FACE_LANDMARKER_MODEL_PATH
    if target.is_file():
        print(f"Model already present: {target}")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    print(f"Downloading {config.FACE_LANDMARKER_MODEL_URL}")
    try:
        urllib.request.urlretrieve(config.FACE_LANDMARKER_MODEL_URL, partial)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    partial.replace(target)
    print(f"Saved to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
