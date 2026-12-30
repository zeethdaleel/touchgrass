"""Render the TouchGrass app icon from the logo drawing used in the app.

    python packaging/make_icon.py build/TouchGrass.icns      # macOS icon set (needs iconutil)
    python packaging/make_icon.py --png touchgrass.png 256     # one PNG (Linux)

It draws PNGs at the sizes an icon set needs with Qt (no image files are stored in the repository) and
converts them with Apple's ``iconutil``. Without ``iconutil`` (not macOS) it only writes the PNGs.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from ui.glass.widgets import Logo  # noqa: E402

SIZES = [(16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2), (256, 1), (256, 2), (512, 1), (512, 2)]


def render(size: int) -> QPixmap:
    logo = Logo(size)
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    logo.render(pixmap)
    return pixmap


def main(target: str) -> int:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    iconset = Path(target).with_suffix(".iconset")
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    for base, scale in SIZES:
        name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
        if not render(base * scale).save(str(iconset / name)):
            print(f"Could not write {name}", file=sys.stderr)
            return 1
    if shutil.which("iconutil"):
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", target], check=True)
        print(f"Wrote {target}")
    else:
        print(f"iconutil not found: wrote the PNGs in {iconset} only")
    return 0


def write_png(target: str, size: int) -> int:
    """One square PNG (the Linux AppImage icon)."""
    app = QApplication.instance() or QApplication([])  # noqa: F841
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    if not render(size).save(target):
        print(f"Could not write {target}", file=sys.stderr)
        return 1
    print(f"Wrote {target} ({size}x{size})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--png":
        sys.exit(write_png(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 256))
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "build/TouchGrass.icns"))
