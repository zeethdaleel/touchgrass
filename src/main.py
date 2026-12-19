"""TouchGrass entry point. Run with: python src/main.py [--overlay]"""

import argparse
import sys

from app.application import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TouchGrass")
    parser.add_argument("--overlay", action="store_true", help="show the desktop grass overlay at start-up")
    # Qt options (for example -platform xcb) are left in sys.argv for QApplication.
    args, qt_args = parser.parse_known_args()
    sys.argv = [sys.argv[0]] + qt_args
    sys.exit(run(show_overlay=args.overlay))
