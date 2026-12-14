"""Headless tests of destination selection and extraction progress."""
import tempfile
from pathlib import Path
import unittest
from openwalker_extractor.gui import available_output
from openwalker_extractor.hgss import extract
from test_extractor import fake_rom


class GuiTests(unittest.TestCase):
    def test_destination_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            first = available_output(parent, zip_output=False)
            self.assertEqual(first.name, "OpenWalker-sprites")
            first.mkdir()
            (first / "important.txt").write_text("keep me")
            second = available_output(parent, zip_output=False)
            self.assertEqual(second.name, "OpenWalker-sprites-2")
            self.assertEqual((first / "important.txt").read_text(), "keep me")

    def test_progress_monotonic_and_finalized(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            rom = parent / "fixture.nds"
            fake_rom(rom)
            progress = []
            output = parent / "pack"
            extract(rom, output, png=False, progress=lambda *event: progress.append(event))
            self.assertEqual(progress[0], ("Reading the ROM", 0, 0))
            steps = [done for _, done, total in progress if total]
            self.assertEqual(steps, sorted(steps))
            self.assertEqual(steps[-1], progress[-1][2])
            self.assertTrue((output / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
