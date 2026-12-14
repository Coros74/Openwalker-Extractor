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
from music_fixture import synthetic_sdat


def main():
    executable = Path(sys.argv[1]).resolve()
    renderer=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
    with tempfile.TemporaryDirectory() as folder:
        parent = Path(folder)
        rom = parent / "fictional ROM.nds"
        fake_rom(rom,music_sdat=synthetic_sdat() if renderer else None,native_ui=True)
        sha = hashlib.sha256(rom.read_bytes()).hexdigest()
        existing = parent / "OpenWalker-sprites"
        existing.mkdir()
        (existing / "keep.txt").write_text("do not overwrite")
        diagnostic = parent / ".openwalker-smoke-result.json"
        cmd=[str(executable),"--smoke-test-music" if renderer else "--smoke-test",str(rom),str(parent)]
        if renderer:cmd.append(str(renderer))
        result = subprocess.run(cmd, timeout=120)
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
        assert info["ui_icons"]==103 and (pack/"walker.theme.json").is_file()
        icons=json.loads((pack/"walker.theme.json").read_text())["icons"]
        for name in ("item","watts-50","watts-20","watts-10","bored","reserved","join"):
            assert len(icons["feeling."+name])==24*16
        assert len(icons["peer.note-full"])==8*8
        assert (pack/"ui/menu.radar.png").is_file()
        assert (pack / "box/008-0.rgba").is_file() and (pack / "box/546-1.png").is_file()
        if renderer:
            assert info["menu_music"]["loop_end"]>info["menu_music"]["loop_start"]
            assert (pack/"music"/"pokewalker-menu.wav").is_file()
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
