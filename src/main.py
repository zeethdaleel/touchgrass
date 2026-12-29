"""TouchGrass entry point. Run with: python src/main.py [--overlay]"""

import argparse
import sys

from app.application import default_ui, run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TouchGrass")
    parser.add_argument("--overlay", action="store_true", help="show the desktop grass overlay at start-up")
    parser.add_argument("--ui", choices=("glass", "classic"), default=None,
                        help="glass: the Liquid Glass interface (default on macOS). "
                             "classic: the original window (default elsewhere)")
    parser.add_argument("--self-check", action="store_true",
                        help="check the installation (resources, libraries, models) without a camera, then exit")
    # Qt options (for example -platform xcb) are left in sys.argv for QApplication.
    args, qt_args = parser.parse_known_args()
    sys.argv = [sys.argv[0]] + qt_args
    if args.self_check:
        import os
        if not os.environ.get("DISPLAY") and sys.platform != "darwin":
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from app.selfcheck import run as self_check
        sys.exit(self_check())
    sys.exit(run(show_overlay=args.overlay, ui=args.ui or default_ui()))
