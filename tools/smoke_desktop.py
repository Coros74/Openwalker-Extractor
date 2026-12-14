"""Exercise a packaged GUI with a synthetic ROM; no commercial files."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_extractor import fake_rom
from openwalker_extractor.ui_theme import UI_MAP
from music_fixture import synthetic_sdat


def main():
    executable = Path(sys.argv[1]).resolve()
    renderer=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
    with tempfile.TemporaryDirectory() as folder:
        parent = Path(folder)
        rom = parent / "fictional ROM.nds"
        fake_rom(rom,music_sdat=synthetic_sdat() if renderer else None,native_ui=True)
        sha = hashlib.sha256(rom.read_bytes()).hexdigest()
        existing = parent / "OpenWalker-sprites.zip"
        existing.write_text("do not overwrite")
        diagnostic = parent / ".openwalker-smoke-result.json"
        cmd=[str(executable),"--smoke-test-music" if renderer else "--smoke-test",str(rom),str(parent)]
        if renderer:cmd.append(str(renderer))
        result = subprocess.run(cmd, timeout=120)
        if result.returncode:
            raise RuntimeError(diagnostic.read_text() if diagnostic.exists() else
                               f"GUI exited {result.returncode} before writing its test result")
        assert json.loads(diagnostic.read_text())["ok"]
        diagnostic.unlink()
        with ZipFile(parent / "OpenWalker-sprites-2.zip") as archive:
            names = set(archive.namelist())
            assert archive.testzip() is None
            assert "manifest.json" in names and "native-sound-scores.json" in names
            assert not any(name.endswith(".nds") for name in names)
            info = json.loads(archive.read("extraction-info.json"))
            assert info["species"] == 493 and info["route_backgrounds"] == 8 and info["box_icons"] == 536
            assert {"large/000-0.png","small/001-1.png","routes/background-1.png","ui/menu.radar.png",
                    "box/008-0.rgba","box/546-1.png"}.issubset(names)
            assert info["ui_icons"]==len(UI_MAP)
            icons=json.loads(archive.read("walker.theme.json"))["icons"]
            for name in ("item","watts-50","watts-20","watts-10","bored","reserved","join"):
                assert len(icons["feeling."+name])==24*16
            assert len(icons["peer.note-full"])==8*8
            assert len(icons)==len(UI_MAP)
            for name,width,height in (("hit-effect",16,32),("critical-effect",16,32),
                                      ("cloud",32,24),("star",8,8)):
                assert len(icons["battle."+name])==width*height
                assert "ui/battle."+name+".png" in names
            if renderer:
                assert info["menu_music"]["loop_end"]>info["menu_music"]["loop_start"]
                assert "music/pokewalker-menu.wav" in names
        assert existing.read_text() == "do not overwrite"
        assert hashlib.sha256(rom.read_bytes()).hexdigest() == sha
        bad = parent / "bad.nds"
        bad.write_bytes(bytes(512))
        error = subprocess.run([str(executable), "--smoke-test", str(bad), str(parent)], timeout=60)
        assert error.returncode != 0
        bad_result = json.loads(diagnostic.read_text())
        assert not bad_result["ok"] and bad_result["error"]
        assert not (parent / "OpenWalker-sprites-3.zip").exists()
        print("Packaged GUI selection, extraction, progress completion, collision and error checks passed.")


if __name__ == "__main__":
    main()
