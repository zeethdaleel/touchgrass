# PyInstaller spec for TouchGrass. Run from the project root:  pyinstaller packaging/touchgrass.spec
#
# On macOS it produces dist/TouchGrass.app (Apple Silicon). On other systems it produces a plain folder
# in dist/TouchGrass, which exists so the packaging rules can be tested without a Mac.
#
# Environment (all optional):
#   TOUCHGRASS_ICON   path to an .icns file for the app icon
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from version import APP_NAME, BUNDLE_ID, __version__  # noqa: E402

MACOS = sys.platform == "darwin"
MODELS = [ROOT / "models" / "face_landmarker.task", ROOT / "models" / "pose_landmarker_lite.task"]
for model in MODELS:
    if not model.is_file():
        raise SystemExit(f"Missing model {model}. Run: python scripts/download_model.py")

# MediaPipe 1.x loads its engine (libmediapipe) with ctypes from the package folder, so PyInstaller cannot
# see it. collect_all keeps the library and its data at the same relative path inside the bundle.
mp_datas, mp_binaries, mp_hidden = collect_all("mediapipe")

hidden = list(mp_hidden)
for package in ("app", "camera", "graphics", "posture", "services", "system", "ui", "wellness"):
    hidden += collect_submodules(package)      # Some are imported only inside functions or per platform.
if MACOS:
    # PyObjC is optional at run time, but the packaged app should have the native features.
    for package in ("objc", "AppKit", "Foundation", "AVFoundation", "Cocoa", "Quartz"):
        try:
            hidden += collect_submodules(package)
        except Exception:
            pass

datas = mp_datas + [(str(model), "models") for model in MODELS]

a = Analysis(
    [str(ROOT / "src" / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=mp_binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "jax", "jaxlib", "tensorflow", "torch", "scipy", "pandas", "IPython", "notebook",
              "PyQt5.QtWebEngine", "PyQt5.QtWebEngineWidgets", "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    argv_emulation=False,
    target_arch="arm64" if MACOS else None,
    # Signing is done afterwards by packaging/sign_app.sh, inside-out, so the identity and the
    # hardened runtime are handled in one place.
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_NAME)

if MACOS:
    # PyInstaller resolves a relative icon path against this spec's folder, not the working directory,
    # so always hand it an absolute path.
    icon = os.environ.get("TOUCHGRASS_ICON")
    icon_path = Path(icon).expanduser().resolve() if icon else None
    if icon and not icon_path.is_file():
        raise SystemExit(f"TOUCHGRASS_ICON is set but {icon_path} does not exist")
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=str(icon_path) if icon_path else None,
        bundle_identifier=BUNDLE_ID,
        version=__version__,
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleExecutable": APP_NAME,
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "CFBundlePackageType": "APPL",
            "LSMinimumSystemVersion": "13.0",
            "LSApplicationCategoryType": "public.app-category.healthcare-fitness",
            "NSHighResolutionCapable": True,
            "NSPrincipalClass": "NSApplication",
            "NSSupportsAutomaticGraphicsSwitching": True,
            "NSCameraUsageDescription": (
                "TouchGrass uses the camera to estimate your blink rate and posture. Frames are processed "
                "on this Mac and are never saved or sent anywhere."
            ),
            "NSHumanReadableCopyright": "TouchGrass",
        },
    )
