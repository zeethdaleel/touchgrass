"""Packaging: the bundle and environment verifiers, the self-check, frozen resource paths, and the static
shape of the PyInstaller spec, the entitlements, the pinned requirements and the GitHub Actions workflow.

None of this can prove that a macOS build runs. It proves that the checks which will run on the macOS
runner catch the failures they exist for, and that the configuration says what it should.
"""
import hashlib
import importlib.util
import io
import os
import plistlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import helpers  # noqa: F401
from PyQt5.QtWidgets import QApplication

_app = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "packaging"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"pk_{name}", PACK / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vb = load("verify_bundle")
ve = load("verify_environment")


def thin(cpu: int) -> bytes:
    """A minimal 64-bit little-endian Mach-O header for ``cpu``."""
    return struct.pack("<IIIIIIII", 0xFEEDFACF, cpu, 0, 6, 0, 0, 0, 0)


def fat(*cpus: int) -> bytes:
    body = struct.pack(">II", 0xCAFEBABE, len(cpus))
    for cpu in cpus:
        body += struct.pack(">IIIII", cpu, 0, 4096, 100, 12)
    return body + b"\0" * 64


GOOD_INFO = {
    "CFBundleIdentifier": "app.touchgrass.TouchGrass", "CFBundleExecutable": "TouchGrass",
    "CFBundleShortVersionString": "0.6.0", "CFBundleVersion": "0.6.0", "LSMinimumSystemVersion": "13.0",
    "NSHighResolutionCapable": True,
    "NSCameraUsageDescription": "TouchGrass uses the camera to estimate your blink rate and posture.",
}


class FakeBundle:
    """A temporary .app tree with every resource the verifier looks for."""

    def __init__(self, macos=True, info=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / ("TouchGrass.app" if macos else "TouchGrass")
        self.macos = macos
        frameworks = self.root / ("Contents/Frameworks" if macos else "_internal")
        self.models = {"face_landmarker.task": b"face" * 100, "pose_landmarker_lite.task": b"pose" * 100}
        for name, data in self.models.items():
            self.put(frameworks / "models" / name, data)
        ext = ".dylib" if macos else ".so"
        self.put(frameworks / f"mediapipe/tasks/c/libmediapipe{ext}", thin(vb.ARM64))
        self.put(frameworks / "cv2/cv2.abi3.so", thin(vb.ARM64))
        self.put(frameworks / "PyQt5/Qt5/plugins/platforms/libqcocoa.dylib", thin(vb.ARM64))
        self.put(frameworks / "libpython3.12.dylib", thin(vb.ARM64))
        if macos:
            self.put(self.root / "Contents/MacOS/TouchGrass", thin(vb.ARM64))
            (self.root / "Contents/Info.plist").write_bytes(plistlib.dumps(info or GOOD_INFO))
        self.hash_file = Path(self.tmp.name) / "models.sha256"
        self.hash_file.write_text("".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in self.models.items()))
        self.frameworks = frameworks

    def put(self, path: Path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def close(self):
        self.tmp.cleanup()


class MachOTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data):
        path = Path(self.tmp.name) / "f"
        path.write_bytes(data)
        return path

    def test_reads_thin_and_universal_headers(self):
        self.assertEqual(vb.macho_cpus(self.write(thin(vb.ARM64))), {vb.ARM64})
        self.assertEqual(vb.macho_cpus(self.write(thin(vb.X86_64))), {vb.X86_64})
        self.assertEqual(vb.macho_cpus(self.write(fat(vb.X86_64, vb.ARM64))), {vb.X86_64, vb.ARM64})

    def test_other_files_are_not_macho(self):
        self.assertIsNone(vb.macho_cpus(self.write(b"#!/bin/sh\necho hi\n")))
        self.assertIsNone(vb.macho_cpus(self.write(b"")))
        self.assertIsNone(vb.macho_cpus(self.write(b"\xca\xfe\xba\xbe\x00\x00\x00\x34" + b"\0" * 20)))   # A Java class file.

    def test_intel_only_code_is_reported(self):
        bundle = FakeBundle()
        self.addCleanup(bundle.close)
        self.assertEqual(vb.check_architecture(bundle.root), [])
        bundle.put(bundle.frameworks / "intel.dylib", thin(vb.X86_64))
        problems = vb.check_architecture(bundle.root)
        self.assertEqual(len(problems), 1); self.assertIn("intel.dylib", problems[0])
        bundle.put(bundle.frameworks / "intel.dylib", fat(vb.X86_64, vb.ARM64))
        self.assertEqual(vb.check_architecture(bundle.root), [])

    def test_a_tree_without_macho_files_is_not_a_macos_bundle(self):
        empty = Path(self.tmp.name) / "empty"; empty.mkdir(); (empty / "a.txt").write_text("x")
        self.assertIn("no Mach-O", vb.check_architecture(empty)[0])


class BundleCheckTests(unittest.TestCase):
    def test_a_complete_bundle_passes(self):
        b = FakeBundle(); self.addCleanup(b.close)
        self.assertEqual(vb.check_plist(b.root, "0.6.0"), [])
        self.assertEqual(vb.check_resources(b.root, b.hash_file, macos=True), [])

    def test_info_plist_problems(self):
        for key in ("NSCameraUsageDescription", "LSMinimumSystemVersion", "CFBundleIdentifier"):
            info = {k: v for k, v in GOOD_INFO.items() if k != key}
            b = FakeBundle(info=info)
            self.assertTrue(any(key in p for p in vb.check_plist(b.root, "0.6.0")), key); b.close()
        b = FakeBundle(); self.assertTrue(any("0.7.0" in p for p in vb.check_plist(b.root, "0.7.0"))); b.close()
        b = FakeBundle(info=dict(GOOD_INFO, NSCameraUsageDescription="camera")); self.assertTrue(any("too short" in p for p in vb.check_plist(b.root, "0.6.0"))); b.close()
        b = FakeBundle(info=dict(GOOD_INFO, CFBundleExecutable="Other")); self.assertTrue(any("executable" in p for p in vb.check_plist(b.root, "0.6.0"))); b.close()

    def test_missing_or_altered_model_is_reported(self):
        b = FakeBundle(); self.addCleanup(b.close)
        (b.frameworks / "models" / "pose_landmarker_lite.task").write_bytes(b"changed")
        (b.frameworks / "models" / "face_landmarker.task").unlink()
        problems = vb.check_resources(b.root, b.hash_file, macos=True)
        self.assertTrue(any("face_landmarker.task is not in the bundle" in p for p in problems))
        self.assertTrue(any("pose_landmarker_lite.task in the bundle has the wrong checksum" in p for p in problems))

    def test_missing_native_pieces_are_reported(self):
        b = FakeBundle(); self.addCleanup(b.close)
        (b.frameworks / "mediapipe/tasks/c/libmediapipe.dylib").unlink()
        (b.frameworks / "PyQt5/Qt5/plugins/platforms/libqcocoa.dylib").unlink()
        (b.frameworks / "libpython3.12.dylib").unlink()
        problems = " | ".join(vb.check_resources(b.root, b.hash_file, macos=True))
        self.assertIn("MediaPipe engine", problems); self.assertIn("cocoa", problems); self.assertIn("Python runtime", problems)

    def test_linux_folder_layout_uses_so_files(self):
        b = FakeBundle(macos=False); self.addCleanup(b.close)
        self.assertEqual(vb.check_resources(b.root, b.hash_file, macos=False), [])

    def test_references_outside_the_bundle_are_flagged(self):
        b = FakeBundle(); self.addCleanup(b.close)
        otool = "x:\n\t@rpath/libfoo.dylib (compatibility version 1)\n\t/usr/lib/libSystem.B.dylib (x)\n\t/opt/homebrew/lib/libbad.dylib (x)\n"
        with mock.patch.object(vb.shutil, "which", return_value="/usr/bin/otool"), \
             mock.patch.object(vb.subprocess, "run", return_value=mock.Mock(stdout=otool)):
            problems = vb.check_references(b.root)
        self.assertTrue(problems and all("/opt/homebrew/lib/libbad.dylib" in p for p in problems))

    def test_otool_output_of_universal_binaries_is_parsed_without_headers(self):
        output = (
            "/Users/runner/x/_objc.cpython-312-darwin.so (architecture x86_64):\n"
            "\t/usr/lib/libobjc.A.dylib (compatibility version 1.0.0, current version 228.0.0)\n"
            "/Users/runner/x/_objc.cpython-312-darwin.so (architecture arm64):\n"
            "\t/usr/lib/libobjc.A.dylib (compatibility version 1.0.0, current version 228.0.0)\n"
            "\t@rpath/libswiftCoreMedia.dylib (compatibility version 1.0.0, current version 1.0.0, weak)\n"
        )
        self.assertEqual(vb.parse_otool(output), ["/usr/lib/libobjc.A.dylib", "/usr/lib/libobjc.A.dylib", "@rpath/libswiftCoreMedia.dylib"])
        thin_output = "/a/b/libmediapipe.dylib:\n\t@rpath/libmediapipe.dylib (compatibility version 0.0.0, current version 0.0.0)\n\t/opt/homebrew/lib/libz.dylib (compatibility version 1.0.0)\n"
        refs = vb.parse_otool(thin_output)
        self.assertEqual(refs, ["@rpath/libmediapipe.dylib", "/opt/homebrew/lib/libz.dylib"])
        self.assertEqual([r for r in refs if not r.startswith(vb.ALLOWED_PREFIXES)], ["/opt/homebrew/lib/libz.dylib"])

    def test_command_line_reports_failure_and_success(self):
        b = FakeBundle(); self.addCleanup(b.close)
        argv = [str(b.root), "--no-run", "--models-hash-file", str(b.hash_file), "--version", "0.6.0"]
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(vb.main(argv), 0)
            (b.frameworks / "models" / "face_landmarker.task").unlink()
            self.assertEqual(vb.main(argv), 1)
            self.assertEqual(vb.main([str(b.root.parent / "nothing")]), 1)


class EnvironmentCheckTests(unittest.TestCase):
    def test_pins_are_parsed_and_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.txt"
            path.write_text("# c\nPyQt5==5.15.13\nopencv-contrib-python==4.13.0.92  # x\npyobjc-core==13.1\nnot a pin\n")
            pins = ve.parse_requirements(path)
        self.assertEqual(pins, {"pyqt5": "5.15.13", "opencv-contrib-python": "4.13.0.92", "pyobjc-core": "13.1"})
        self.assertEqual(ve.check_pins(pins, {"pyqt5": "5.15.13", "opencv-contrib-python": "4.13.0.92", "pyobjc-core": "13.1"}, macos=True), [])
        problems = ve.check_pins(pins, {"pyqt5": "5.15.11"}, macos=True)
        self.assertEqual(len(problems), 3)
        self.assertEqual(len(ve.check_pins(pins, {"pyqt5": "5.15.13", "opencv-contrib-python": "4.13.0.92"}, macos=False)), 0)   # PyObjC is macOS only.

    def test_two_opencv_distributions_are_rejected(self):
        self.assertEqual(ve.check_opencv({"opencv-contrib-python": "4"}), [])
        self.assertTrue(ve.check_opencv({"opencv-contrib-python": "4", "opencv-python": "4"}))
        self.assertTrue(ve.check_opencv({}))

    def test_model_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp); (models / "a.task").write_bytes(b"abc")
            sums = Path(tmp) / "s"; sums.write_text(f"{hashlib.sha256(b'abc').hexdigest()}  a.task\n")
            self.assertEqual(ve.check_models(models, sums), [])
            (models / "a.task").write_bytes(b"abd")
            self.assertIn("differs", ve.check_models(models, sums)[0])
            (models / "a.task").unlink()
            self.assertIn("missing", ve.check_models(models, sums)[0])

    def test_repository_checksums_match_the_models_on_disk_when_present(self):
        models = ROOT / "models"
        if not (models / "face_landmarker.task").is_file():
            self.skipTest("models not downloaded")
        self.assertEqual(ve.check_models(models, PACK / "models.sha256"), [])


class SelfCheckTests(unittest.TestCase):
    def test_passes_with_the_real_models(self):
        from app import selfcheck
        out = io.StringIO()
        self.assertEqual(selfcheck.run(out), 0, out.getvalue())
        for name in ("Resources", "Libraries", "Detectors", "Qt", "Application", "Windows"):
            self.assertIn(f"ok    {name}", out.getvalue())
        self.assertIn("MainWindow", out.getvalue()); self.assertIn("GlassWindow", out.getvalue())

    def test_reports_every_failure_and_a_nonzero_exit_code(self):
        from app import selfcheck
        out = io.StringIO()
        with mock.patch("config.FACE_LANDMARKER_MODEL_PATH", Path("/nonexistent/face.task")):
            self.assertEqual(selfcheck.run(out), 1)
        text = out.getvalue()
        self.assertIn("FAIL  Resources", text); self.assertIn("FAIL  Detectors", text)
        self.assertIn("ok    Qt", text); self.assertIn("Self-check failed (2)", text)

    def test_the_command_line_flag_exists(self):
        source = (ROOT / "src" / "main.py").read_text()
        self.assertIn("--self-check", source)


class FrozenPathTests(unittest.TestCase):
    def test_unfrozen_root_is_the_project_folder(self):
        import config
        self.assertEqual(config._resource_root(), ROOT)
        self.assertEqual(config.FACE_LANDMARKER_MODEL_PATH.parent, ROOT / "models")

    def test_frozen_root_is_pyinstallers_data_folder(self):
        import config
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "_MEIPASS", "/App/Contents/Frameworks", create=True):
            self.assertEqual(config._resource_root(), Path("/App/Contents/Frameworks"))

    def test_frozen_without_meipass_falls_back_to_the_executable_folder(self):
        import config
        with mock.patch.object(sys, "frozen", True, create=True):
            if hasattr(sys, "_MEIPASS"):
                self.skipTest("running inside a frozen app")
            self.assertEqual(config._resource_root(), Path(sys.executable).resolve().parent)

    def test_camera_error_names_the_privacy_setting_on_macos(self):
        from camera import camera_worker
        capture = mock.Mock(isOpened=lambda: False)
        for platform_name, expected in (("darwin", "Privacy & Security > Camera"), ("linux", "/dev/video")):
            with mock.patch.object(camera_worker.sys, "platform", platform_name), mock.patch.object(camera_worker.cv2, "VideoCapture", return_value=capture):
                worker = camera_worker.CameraWorker.__new__(camera_worker.CameraWorker)
                with self.assertRaises(camera_worker.CameraError) as caught:
                    worker._open_camera()
                self.assertIn(expected, str(caught.exception))


class LinuxPackagingTests(unittest.TestCase):
    LINUX = PACK / "linux"

    def pins(self, name):
        return ve.parse_requirements(PACK / name)

    def test_pyqt5_is_pinned_to_the_version_that_does_not_crash_on_x11(self):
        for name in ("requirements-macos.txt", "requirements-linux.txt"):
            self.assertEqual(self.pins(name)["pyqt5"], "5.15.11", name)
        self.assertNotIn("5.15.13", "".join(l.split("#")[0] for l in (PACK / "requirements-macos.txt").read_text().splitlines()))

    def test_linux_uses_headless_opencv_and_installs_mediapipe_without_its_dependencies(self):
        pins = self.pins("requirements-linux.txt")
        self.assertIn("opencv-contrib-python-headless", pins)
        self.assertFalse({"opencv-python", "opencv-contrib-python", "mediapipe"} & set(pins))
        script = (self.LINUX / "install_deps.sh").read_text()
        self.assertIn("--no-deps mediapipe==" + ve.MEDIAPIPE_VERSION, script)

    def test_environment_check_knows_both_targets(self):
        self.assertEqual(ve.TARGETS["linux-x86_64"][:2], ("linux", "x86_64"))
        self.assertEqual(ve.TARGETS["macos-arm64"][:2], ("darwin", "arm64"))
        with mock.patch("sys.stdout", io.StringIO()) as out, mock.patch.object(ve, "check_models", return_value=[]), \
             mock.patch.object(ve, "installed_versions", return_value={}):
            self.assertEqual(ve.main(["--target", "linux-x86_64", "--any-platform"]), 1)
        self.assertIn("mediapipe is not installed", out.getvalue())

    def test_desktop_entry_and_entry_point(self):
        desktop = (self.LINUX / "touchgrass.desktop").read_text()
        for line in ("Type=Application", "Name=TouchGrass", "Exec=TouchGrass", "Icon=touchgrass", "Terminal=false"):
            self.assertIn(line, desktop)
        apprun = self.LINUX / "AppRun"
        self.assertTrue(os.access(apprun, os.X_OK))
        self.assertIn('exec "$HERE/usr/lib/touchgrass/TouchGrass" "$@"', apprun.read_text())

    def test_build_scripts_pin_and_verify_their_downloads(self):
        build = (self.LINUX / "build_appimage.sh").read_text()
        self.assertRegex(build, r'TOOL_VERSION="\d+\.\d+\.\d+"')
        self.assertRegex(build, r'TOOL_SHA256="[0-9a-f]{64}"')
        self.assertIn("sha256sum -c", build)
        docker = (self.LINUX / "docker_build.sh").read_text()
        self.assertIn('IMAGE="ubuntu:22.04"', docker)
        self.assertRegex(docker, r'UV_SHA256="[0-9a-f]{64}"')
        self.assertIn("--target linux-x86_64", docker)
        self.assertIn("--exclude=./.venv", docker)

    def test_linux_workflow_builds_in_the_container_and_runs_the_appimage_on_a_display(self):
        import re
        text = (ROOT / ".github/workflows/linux-appimage.yml").read_text()
        self.assertEqual(re.findall(r"^\s*runs-on:\s*(\S+)", text, re.M), ["ubuntu-24.04", "ubuntu-latest"])
        for needle in ("packaging/linux/docker_build.sh", "xvfb-run", "QT_QPA_PLATFORM=xcb", "--self-check",
                       "debian:12", "fedora:41", "actions/upload-artifact@", "publish_release.sh", "unittest discover"):
            self.assertIn(needle, text, needle)
        self.assertLess(text.index("xvfb-run"), text.index("actions/upload-artifact@"))

    def test_macos_workflow_opens_the_windows_on_the_window_server(self):
        text = (ROOT / ".github/workflows/macos-dmg.yml").read_text()
        self.assertIn("verify_bundle.py dist/TouchGrass.app --native-display", text)
        self.assertLess(text.index("--native-display"), text.index("build_dmg.sh"))

    def test_native_display_self_check_keeps_the_real_platform(self):
        seen = {}
        def fake_run(cmd, **kw):
            seen.update(kw["env"])
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(vb.subprocess, "run", side_effect=fake_run), mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "xcb"}):
            vb.run_self_check(Path("/bin/true"), native_display=True)
            self.assertEqual(seen.get("QT_QPA_PLATFORM"), None)
            vb.run_self_check(Path("/bin/true"))
            self.assertEqual(seen.get("QT_QPA_PLATFORM"), "offscreen")

    def test_release_publishing_tolerates_the_other_workflow(self):
        script = (PACK / "publish_release.sh").read_text()
        self.assertIn("gh release view", script); self.assertIn("|| gh release view", script)
        self.assertIn("--clobber", script)
        self.assertTrue((PACK / "release-notes.md").read_text().count("Open Anyway") == 1)


class ConfigurationFilesTests(unittest.TestCase):
    def test_spec_declares_the_bundle_metadata_and_resources(self):
        spec = (PACK / "touchgrass.spec").read_text()
        for needle in ("NSCameraUsageDescription", "LSMinimumSystemVersion", '"13.0"', "NSHighResolutionCapable",
                       "CFBundleShortVersionString", "BUNDLE_ID", "face_landmarker.task", "pose_landmarker_lite.task",
                       'collect_all("mediapipe")', 'target_arch="arm64"', "BUNDLE("):
            self.assertIn(needle, spec, needle)
        self.assertNotIn("universal2", spec)
        self.assertNotIn("x86_64", spec)

    def test_entitlements_allow_the_camera(self):
        data = plistlib.loads((PACK / "entitlements.plist").read_bytes())
        self.assertIs(data["com.apple.security.device.camera"], True)
        self.assertIs(data["com.apple.security.cs.disable-library-validation"], True)

    def test_requirements_are_exact_and_use_one_opencv(self):
        lines = [l.split("#")[0].strip() for l in (PACK / "requirements-macos.txt").read_text().splitlines()]
        lines = [l for l in lines if l]
        self.assertTrue(all("==" in l for l in lines), lines)
        names = [l.split("==")[0].lower() for l in lines]
        self.assertIn("mediapipe", names); self.assertIn("opencv-contrib-python", names); self.assertIn("pyinstaller", names)
        self.assertNotIn("opencv-python", names)
        self.assertTrue(any(n.startswith("pyobjc") for n in names))

    def test_bundle_identity_comes_from_one_place(self):
        sys.path.insert(0, str(ROOT / "src"))
        import version
        self.assertRegex(version.__version__, r"^\d+\.\d+\.\d+$")
        self.assertTrue(version.BUNDLE_ID.count(".") >= 2 and " " not in version.BUNDLE_ID)

    def test_scripts_are_executable_and_never_embed_credentials(self):
        for script in PACK.glob("*.sh"):
            self.assertTrue(os.access(script, os.X_OK), script.name)
            text = script.read_text()
            self.assertTrue(text.startswith("#!/usr/bin/env bash")); self.assertIn("set -euo pipefail", text)
            self.assertNotIn("BEGIN PRIVATE KEY", text)

    def test_workflow_builds_on_macos_arm_only_and_uploads_the_dmg(self):
        import re
        text = (ROOT / ".github/workflows/macos-dmg.yml").read_text()
        labels = re.findall(r"^\s*runs-on:\s*(.+)$", text, re.M)
        self.assertEqual(labels, ["${{ inputs.runner || 'macos-15' }}", "ubuntu-latest"])   # The build, then the release.
        choices = re.search(r"options:\s*\[([^\]]*)\]", text).group(1).replace(" ", "").split(",")
        self.assertEqual(choices[0], "macos-15")
        self.assertTrue(all(c.startswith("macos-") and "intel" not in c for c in choices), choices)
        self.assertNotIn("universal2", text)
        self.assertIn("workflow_dispatch:", text)
        for needle in ("actions/setup-python@", "actions/upload-artifact@", "verify_environment.py", "touchgrass.spec",
                       "sign_app.sh", "build_dmg.sh", "verify_dmg.sh", "verify_bundle.py", "unittest discover",
                       "download_model.py", "python-version: \"3.12\""):
            self.assertIn(needle, text, needle)
        # The DMG must be checked after it is built, and uploaded last.
        self.assertLess(text.index("verify_dmg.sh"), text.index("actions/upload-artifact@"))
        self.assertLess(text.index("build_dmg.sh"), text.index("verify_dmg.sh"))

    def test_workflow_takes_secrets_only_from_the_secrets_context(self):
        text = (ROOT / ".github/workflows/macos-dmg.yml").read_text()
        for name in ("MACOS_CERTIFICATE", "MACOS_CERTIFICATE_PASSWORD", "APPLE_API_KEY", "APPLE_API_KEY_ID", "APPLE_API_ISSUER_ID", "APPLE_ID", "APPLE_APP_SPECIFIC_PASSWORD", "APPLE_TEAM_ID"):
            self.assertIn(f"{name}: ${{{{ secrets.{name} }}}}", text)
        self.assertNotIn("echo \"$MACOS_CERTIFICATE\"", text)
        self.assertNotIn("echo \"$APPLE_API_KEY\"", text)

    def test_gitignore_keeps_build_output_out_of_git(self):
        ignored = (ROOT / ".gitignore").read_text().split()
        for entry in ("build/", "dist/", "*.dmg", "models/"):
            self.assertIn(entry, ignored)


if __name__ == "__main__":
    unittest.main()
