import plistlib
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "workflow"


class ClockTests(unittest.TestCase):
    def test_calibration_and_continuity(self):
        with tempfile.TemporaryDirectory() as folder:
            test = Path(folder) / "CoreTests"
            subprocess.run(["swiftc", SRC / "ClockCore.swift", ROOT / "tests/CoreTests.swift",
                            "-o", test], check=True)
            subprocess.run([test], check=True)

    def test_panel_scaling_and_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            test = Path(folder) / "PanelTests"
            subprocess.run(["swiftc", SRC / "ClockCore.swift", SRC / "Sync.swift", SRC / "Panel.swift",
                            ROOT / "tests/PanelTests.swift", "-o", test], check=True)
            subprocess.run([test], check=True)

    def test_workflow(self):
        info = plistlib.loads((SRC / "info.plist").read_bytes())
        self.assertEqual(info["readme"], (SRC / "README.md").read_text())
        self.assertEqual(info["userconfigurationconfig"][0]["config"]["default"], "clock")
        entry, run = info["objects"]
        self.assertEqual(entry["config"]["keyword"], "{var:KEYWORD}")
        self.assertEqual(entry["config"]["argumenttype"], 2)
        [link] = info["connections"][entry["uid"]]
        self.assertEqual(link["destinationuid"], run["uid"])
        self.assertEqual(link["modifiers"], 0)
        self.assertIs(link["vitoclose"], False)
        self.assertIn("Flash Clock.app", run["config"]["script"])

    def test_alfred_package(self):
        package = ROOT / "flash-clock.alfredworkflow"
        with zipfile.ZipFile(package) as archive, tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(archive.testzip())
            for name in ("icon.png", "info.plist", "README.md"):
                self.assertEqual(archive.read(name), (SRC / name).read_bytes())
            subprocess.run(["ditto", "-x", "-k", package, folder], check=True)
            app = Path(folder) / "Flash Clock.app"
            subprocess.run(["codesign", "--verify", "--strict", app], check=True)
            binary = app / "Contents/MacOS/FlashClock"
            self.assertTrue(binary.stat().st_mode & 0o111)
            archs = subprocess.check_output(["lipo", "-archs", binary], text=True)
            self.assertEqual(set(archs.split()), {"arm64", "x86_64"})
