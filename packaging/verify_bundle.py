"""Verify a built TouchGrass bundle. Standard library only.

    python packaging/verify_bundle.py dist/TouchGrass.app                    # macOS bundle
    python packaging/verify_bundle.py dist/TouchGrass --layout folder        # development build on Linux

Checks Info.plist (including NSCameraUsageDescription), that both models are inside and unchanged, that
the MediaPipe engine, OpenCV, the Qt cocoa plugin and a Python runtime are present, that every Mach-O
file is arm64 (never Intel-only), that no library points outside the bundle, and, unless --no-run, that
the bundled program passes its own --self-check. Use --require-signature to also verify the code signature.
"""
import argparse
import hashlib
import os
import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set

ROOT = Path(__file__).resolve().parent.parent
ARM64 = 0x0100000C
X86_64 = 0x01000007
# The first four bytes read big-endian. Apple Silicon and Intel files are little-endian, so they read as CF FA ED FE.
_THIN = {0xFEEDFACE: ">", 0xFEEDFACF: ">", 0xCEFAEDFE: "<", 0xCFFAEDFE: "<"}
_FAT = {0xCAFEBABE: ">", 0xBEBAFECA: "<", 0xCAFEBABF: ">", 0xBFBAFECA: "<"}
REQUIRED_PLIST = ("CFBundleIdentifier", "CFBundleExecutable", "CFBundleShortVersionString", "CFBundleVersion",
                  "LSMinimumSystemVersion", "NSCameraUsageDescription", "NSHighResolutionCapable")
ALLOWED_PREFIXES = ("@rpath/", "@loader_path/", "@executable_path/", "/System/Library/", "/usr/lib/")


def macho_cpus(path: Path) -> Optional[Set[int]]:
    """The CPU types in a Mach-O file, or None when the file is not Mach-O. Reads only the header."""
    try:
        with path.open("rb") as handle:
            head = handle.read(8)
            if len(head) < 8:
                return None
            magic_be = struct.unpack(">I", head[:4])[0]
            if magic_be in _FAT:
                order = _FAT[magic_be]
                count = struct.unpack(order + "I", head[4:8])[0]
                if count > 20:                      # A Java class file also starts with CAFEBABE.
                    return None
                cpus = set()
                for _ in range(count):
                    entry = handle.read(20 if magic_be in (0xCAFEBABE, 0xBEBAFECA) else 32)
                    cpus.add(struct.unpack(order + "I", entry[:4])[0])
                return cpus
            if magic_be in _THIN:
                order = _THIN[magic_be]
                return {struct.unpack(order + "I", head[4:8])[0]}
    except OSError:
        return None
    return None


def iter_files(root: Path) -> Iterator[Path]:
    for path in root.rglob("*"):
        if path.is_file() and not path.is_symlink():
            yield path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_plist(app: Path, version: str) -> List[str]:
    plist_path = app / "Contents" / "Info.plist"
    if not plist_path.is_file():
        return [f"{plist_path} is missing"]
    info = plistlib.loads(plist_path.read_bytes())
    problems = [f"Info.plist lacks {key}" for key in REQUIRED_PLIST if info.get(key) in (None, "", False) and key != "NSHighResolutionCapable"]
    if info.get("NSHighResolutionCapable") is not True:
        problems.append("Info.plist: NSHighResolutionCapable must be true")
    if info.get("CFBundleShortVersionString") != version:
        problems.append(f"Info.plist version {info.get('CFBundleShortVersionString')!r} is not {version!r}")
    if info.get("NSCameraUsageDescription") and len(info["NSCameraUsageDescription"]) < 20:
        problems.append("NSCameraUsageDescription is too short to explain the camera use")
    executable = app / "Contents" / "MacOS" / str(info.get("CFBundleExecutable", ""))
    if not executable.is_file():
        problems.append(f"the executable {executable} is missing")
    return problems


def check_resources(root: Path, checksum_file: Path, macos: bool) -> List[str]:
    problems = []
    for line in checksum_file.read_text().splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        name = name.strip().lstrip("*")
        matches = [p for p in iter_files(root) if p.name == name and p.parent.name == "models"]
        if not matches:
            problems.append(f"model {name} is not in the bundle")
        elif sha256(matches[0]) != digest:
            problems.append(f"model {name} in the bundle has the wrong checksum")
    suffix = ".dylib" if macos else ".so"
    wanted = {
        "MediaPipe engine": f"mediapipe/tasks/c/libmediapipe{suffix}",
        "OpenCV module": "cv2/",
        "Qt core": "PyQt5/",
    }
    rels = [p.relative_to(root).as_posix() for p in iter_files(root)]
    for label, needle in wanted.items():
        if not any(needle in rel for rel in rels):
            problems.append(f"{label} ({needle}) is not in the bundle")
    if macos:
        if not any(rel.endswith("platforms/libqcocoa.dylib") for rel in rels):
            problems.append("the Qt cocoa platform plugin (platforms/libqcocoa.dylib) is not in the bundle")
        if not any(("libpython3" in rel and rel.endswith(".dylib")) or rel.endswith("/Python") for rel in rels):
            problems.append("no bundled Python runtime (libpython3.x.dylib) was found")
    return problems


def check_architecture(root: Path) -> List[str]:
    problems, seen = [], 0
    for path in iter_files(root):
        cpus = macho_cpus(path)
        if cpus is None:
            continue
        seen += 1
        if ARM64 not in cpus:
            problems.append(f"{path.relative_to(root)} has no arm64 code (cpu types: {sorted(hex(c) for c in cpus)})")
    if seen == 0:
        problems.append("no Mach-O files found: this is not a macOS bundle")
    return problems


def external_references(path: Path) -> List[str]:
    """Libraries a Mach-O file loads from outside the bundle (needs ``otool``, so macOS only)."""
    if not shutil.which("otool"):
        return []
    out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True).stdout
    return [r for r in parse_otool(out) if not r.startswith(ALLOWED_PREFIXES)]


def parse_otool(output: str) -> List[str]:
    """Library paths from ``otool -L`` output. Header lines (the file itself, and one per architecture in
    a universal binary, such as ``/path/lib.so (architecture arm64):``) end with a colon and are skipped."""
    refs = []
    for line in output.splitlines():
        if not line.strip() or line.rstrip().endswith(":"):
            continue
        refs.append(line.strip().split(" (compatibility", 1)[0].split(" (current", 1)[0].strip())
    return refs


def check_references(root: Path) -> List[str]:
    problems = []
    for path in iter_files(root):
        if macho_cpus(path) is not None:
            for ref in external_references(path):
                problems.append(f"{path.relative_to(root)} loads {ref}, which will not exist on another Mac")
    return problems


def check_signature(app: Path, require_camera_entitlement: bool) -> List[str]:
    if not shutil.which("codesign"):
        return ["codesign is not available, so the signature cannot be verified"]
    verify = subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)], capture_output=True, text=True)
    problems = [] if verify.returncode == 0 else [f"codesign verification failed: {verify.stderr.strip()[-400:]}"]
    if require_camera_entitlement:
        ent = subprocess.run(["codesign", "-d", "--entitlements", ":-", str(app)], capture_output=True, text=True).stdout
        if "com.apple.security.device.camera" not in ent:
            problems.append("the signed app does not carry the camera entitlement")
    return problems


def run_self_check(executable: Path, native_display: bool = False) -> List[str]:
    """Run the bundled ``--self-check``. Offscreen by default; with ``native_display`` on the real window
    system (the macOS window server, or an X display), which is where start-up crashes show."""
    env = dict(os.environ)
    if native_display:
        env.pop("QT_QPA_PLATFORM", None)
    else:
        env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run([str(executable), "--self-check"], capture_output=True, text=True, env=env, timeout=300)
    print(result.stdout.rstrip())
    where = "on the native display" if native_display else "offscreen"
    return [] if result.returncode == 0 else [f"--self-check {where} failed with exit code {result.returncode}: {result.stderr.strip()[-400:]}"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--layout", choices=("app", "folder"), default="app")
    parser.add_argument("--version", default=None, help="expected version (default: src/version.py)")
    parser.add_argument("--models-hash-file", type=Path, default=ROOT / "packaging" / "models.sha256")
    parser.add_argument("--no-run", action="store_true", help="skip running the bundled --self-check")
    parser.add_argument("--native-display", action="store_true", help="run the self-check on the real window system")
    parser.add_argument("--require-signature", action="store_true")
    parser.add_argument("--require-camera-entitlement", action="store_true")
    args = parser.parse_args(argv)

    version = args.version
    if version is None:
        sys.path.insert(0, str(ROOT / "src"))
        from version import __version__ as version
    app, problems = args.bundle.resolve(), []
    if not app.exists():
        print(f"FAIL  {app} does not exist")
        return 1
    macos = args.layout == "app"
    if macos:
        problems += check_plist(app, version)
        problems += check_architecture(app)
        problems += check_references(app)
    problems += check_resources(app, args.models_hash_file, macos)
    if args.require_signature:
        problems += check_signature(app, args.require_camera_entitlement)
    if not args.no_run:
        executable = app / "Contents" / "MacOS" / "TouchGrass" if macos else app / "TouchGrass"
        problems += run_self_check(executable, args.native_display) if executable.is_file() else [f"cannot run {executable}: not found"]
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        print(f"ok    bundle verified: {app.name}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
