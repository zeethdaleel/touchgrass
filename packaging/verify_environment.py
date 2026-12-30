"""Check the build environment before packaging. Run inside the virtual environment that PyInstaller will use:

    python packaging/verify_environment.py            # on the macOS arm64 runner
    python packaging/verify_environment.py --target linux-x86_64   # on the Linux AppImage builder
    python packaging/verify_environment.py --any-platform   # development: skip the macOS-only checks

It fails when the installed packages differ from packaging/requirements-macos.txt, when two OpenCV
distributions are installed (their cv2 modules overwrite each other), or when a model is missing or has
a different checksum from packaging/models.sha256. Standard library only.
"""
import argparse
import hashlib
import platform
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
OPENCV_DISTS = ("opencv-python", "opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless")
MACOS_ONLY = ("pyobjc",)
MEDIAPIPE_VERSION = "1.5.0"
# target -> (sys.platform, platform.machine(), requirements file in packaging/)
TARGETS = {
    "macos-arm64": ("darwin", "arm64", "requirements-macos.txt"),
    "linux-x86_64": ("linux", "x86_64", "requirements-linux.txt"),
}


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirements(path: Path) -> Dict[str, str]:
    pins = {}
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", line)
        if match:
            pins[normalise(match.group(1))] = match.group(2)
    return pins


def installed_versions() -> Dict[str, str]:
    return {normalise(d.metadata["Name"]): d.version for d in metadata.distributions() if d.metadata["Name"]}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_pins(pins: Dict[str, str], installed: Dict[str, str], macos: bool) -> List[str]:
    problems = []
    for name, wanted in pins.items():
        if name.startswith(MACOS_ONLY) and not macos:
            continue
        have = installed.get(name)
        if have is None:
            problems.append(f"{name} is not installed (wanted {wanted})")
        elif have != wanted:
            problems.append(f"{name} {have} is installed, but packaging/requirements-macos.txt pins {wanted}")
    return problems


def check_opencv(installed: Dict[str, str]) -> List[str]:
    found = [name for name in OPENCV_DISTS if name in installed]
    if len(found) != 1:
        return [f"Exactly one OpenCV distribution must be installed, found {found or 'none'}. "
                "Two would overwrite each other's cv2 module."]
    return []


def check_models(models_dir: Path, checksum_file: Path) -> List[str]:
    problems = []
    for line in checksum_file.read_text().splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        path = models_dir / name.strip().lstrip("*")
        if not path.is_file():
            problems.append(f"model missing: {path} (run python scripts/download_model.py)")
        elif sha256(path) != digest:
            problems.append(f"model {name.strip()} differs from packaging/models.sha256. If the upstream file "
                            "changed on purpose, test the app with it and update the checksum.")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=sorted(TARGETS), default="macos-arm64")
    parser.add_argument("--any-platform", action="store_true", help="skip the operating system and CPU checks")
    args = parser.parse_args(argv)
    system, machine, requirements = TARGETS[args.target]
    macos = args.target.startswith("macos")
    problems: List[str] = []
    if not args.any_platform:
        if sys.platform != system:
            problems.append(f"the {args.target} build must run on {system}, not {sys.platform}")
        elif platform.machine() != machine:
            problems.append(f"the {args.target} build must run on {machine}, not {platform.machine()}")
    if sys.version_info[:2] != (3, 12):
        problems.append(f"Python 3.12 is required for the pinned wheels, found {platform.python_version()}")
    installed = installed_versions()
    pins = parse_requirements(ROOT / "packaging" / requirements)
    if not macos:
        pins["mediapipe"] = MEDIAPIPE_VERSION         # Installed with --no-deps, so it is a comment there.
    problems += check_pins(pins, installed, macos)
    problems += check_opencv(installed)
    problems += check_models(ROOT / "models", ROOT / "packaging" / "models.sha256")
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        print(f"ok    environment: Python {platform.python_version()}, {platform.system()} {platform.machine()}, "
              f"{len(pins)} pinned packages ({args.target}), models verified")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
