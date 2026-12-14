"""Exercise the actual CLI and compare its ZIP to the legacy output."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from test_extractor import fake_rom


class ZipPackTests(unittest.TestCase):
    def test_cli_zip_preserves_layout_and_existing_output(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            rom = root / "fixture.nds"
            fake_rom(rom, native_ui=True)
            zip_only = root / "portable.zip"
            loose = root / "loose"
            command = [sys.executable, "-m", "openwalker_extractor", str(rom), "--no-png", "--ui-icons"]
            subprocess.run(command + ["--out", str(loose)], check=True, capture_output=True)
            subprocess.run(command + ["--zip", str(zip_only)], check=True, capture_output=True)
            previous = zip_only.read_bytes()
            self.assertNotEqual(subprocess.run(command + ["--zip", str(zip_only)], capture_output=True).returncode, 0)
            self.assertEqual(previous, zip_only.read_bytes())
            with ZipFile(zip_only) as archive:
                files = {p.relative_to(loose).as_posix(): p for p in loose.rglob("*") if p.is_file()}
                self.assertEqual(set(archive.namelist()), set(files))
                for name, file in files.items():
                    self.assertEqual(archive.read(name), file.read_bytes(), name)
            # CI pins the matching actual host source. Test the ZIP output
            # through the single-file consumer, not just archive internals.
            core = os.environ.get("OPENWALKER_ROOT")
            if core:
                installed = root / "installed"
                subprocess.run([sys.executable, str(Path(core)/"tools/asset_pack.py"),
                                "import", str(zip_only), "--out", str(installed)],
                               check=True, capture_output=True)
                for file in ("walker.theme.json","native-sound-scores.json","manifest.json","route-backgrounds.json"):
                    self.assertEqual(json.loads((installed/file).read_text()),
                                     json.loads((loose/file).read_text()), file)

    def test_failed_extraction_leaves_no_zip(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            rom, output = root / "bad.nds", root / "bad.zip"
            rom.write_bytes(bytes(512))
            self.assertNotEqual(subprocess.run(
                [sys.executable, "-m", "openwalker_extractor", str(rom), "--zip", str(output)],
                capture_output=True,
            ).returncode, 0)
            self.assertFalse(output.exists())
