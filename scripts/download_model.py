"""Download the MediaPipe models (one-time): face landmarks (~3.7 MB) and pose landmarks (~5.8 MB).

This is the only network access in the project. It fetches a model file and
sends no camera data. Run from the project root: python scripts/download_model.py
"""

import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import config  # noqa: E402


def fetch(target: Path, url: str) -> bool:
    if target.is_file():
        print(f"Model already present: {target}")
        return True
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    print(f"Downloading {url}")
    try:
        urllib.request.urlretrieve(url, partial)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        print(f"Download failed: {exc}", file=sys.stderr)
        return False
    partial.replace(target)
    print(f"Saved to {target}")
    return True


def main() -> int:
    ok = fetch(config.FACE_LANDMARKER_MODEL_PATH, config.FACE_LANDMARKER_MODEL_URL)
    ok = fetch(config.POSE_LANDMARKER_MODEL_PATH, config.POSE_LANDMARKER_MODEL_URL) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
