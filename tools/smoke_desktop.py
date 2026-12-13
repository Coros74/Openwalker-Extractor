"""Exercise a packaged GUI with a synthetic ROM; no commercial files."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_extractor import fake_rom


def main():
    executable = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        parent = Path(folder)
        rom = parent / "fictional ROM.nds"
        fake_rom(rom)
        sha = hashlib.sha256(rom.read_bytes()).hexdigest()
        existing = parent / "OpenWalker-sprites"
        existing.mkdir()
        (existing / "keep.txt").write_text("do not overwrite")
        diagnostic = parent / ".openwalker-smoke-result.json"
        result = subprocess.run([str(executable), "--smoke-test", str(rom), str(parent)], timeout=120)
        if result.returncode:
            raise RuntimeError(diagnostic.read_text() if diagnostic.exists() else
                               f"GUI exited {result.returncode} before writing its test result")
        assert json.loads(diagnostic.read_text())["ok"]
        diagnostic.unlink()
        pack = parent / "OpenWalker-sprites-2"
        info = json.loads((pack / "extraction-info.json").read_text())
        assert info["species"] == 493 and info["route_backgrounds"] == 8 and info["box_icons"] == 536
        assert (pack / "large/000-0.png").is_file()
        assert (pack / "small/001-1.png").is_file()
        assert (pack / "routes/background-1.png").is_file()
        assert (pack / "box/008-0.rgba").is_file() and (pack / "box/546-1.png").is_file()
        assert (existing / "keep.txt").read_text() == "do not overwrite"
        assert hashlib.sha256(rom.read_bytes()).hexdigest() == sha
        bad = parent / "bad.nds"
        bad.write_bytes(bytes(512))
        error = subprocess.run([str(executable), "--smoke-test", str(bad), str(parent)], timeout=60)
        assert error.returncode != 0
        bad_result = json.loads(diagnostic.read_text())
        assert not bad_result["ok"] and bad_result["error"]
        assert not (parent / "OpenWalker-sprites-3").exists()
        print("Packaged GUI selection, extraction, progress completion, collision and error checks passed.")


if __name__ == "__main__":
    main()
