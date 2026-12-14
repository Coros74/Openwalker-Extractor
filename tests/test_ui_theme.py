"""Synthetic original pixels and note commands, never retail artwork."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from openwalker_extractor.formats import FormatError,NdsRom
from openwalker_extractor.hgss import extract
from openwalker_extractor.ui_theme import (UI_MAP,FIRMWARE_ART,FIRMWARE_SIZE,extract_firmware,
    checked_overlay_theme,extract_ui_theme,decode_firmware_assets)
from test_extractor import fake_rom


class NativeUiTests(unittest.TestCase):
    def test_real_data_boundary_native_theme_and_sound_table(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);rom=p/"fictional.nds";fake_rom(rom,native_ui=True)
            digest=hashlib.sha256(rom.read_bytes()).digest()
            with NdsRom(rom) as r:base,overlay=r.overlay(112)
            theme,scores=checked_overlay_theme(overlay,base)
            self.assertEqual(len(theme["icons"]),len(UI_MAP))
            self.assertEqual(theme["icons"]["menu.radar"][:16],"2"+"0"*15)
            self.assertEqual(len(theme["icons"]["inventory.pokeball"]),64)
            self.assertEqual(len(theme["icons"]["inventory.item"]),64)
            # Synthetic one-pixel strokes are lost when reduced to 3x5,
            # but remain in the actual 8x8 slot the new app draws.
            self.assertEqual(theme["icons"]["peer.note"],"."*15)
            self.assertEqual(theme["icons"]["peer.note-full"],"2"+"."*7+"1"+"."*55)
            for event in ("item","watts-50","watts-20","watts-10","bored","reserved","join"):
                self.assertEqual(theme["icons"][f"feeling.{event}"],"2"+"0"*23+"1"+"0"*359)
            for name in ("radar","dowsing","connect","trainer","inventory","settings"):
                self.assertEqual(theme["icons"][f"menu.label-{name}"],"2"+"0"*79+"1"+"0"*1199)
            for name in ("menu.navigation-left","menu.navigation-right","lcd.slash",
                         *(f"lcd.digit-{i}" for i in range(10))):
                self.assertEqual(theme["icons"][name],"2"+"0"*7+"1"+"0"*119)
            self.assertEqual(theme["icons"]["menu.cursor-filled"],"2"+"0"*7+"1"+"0"*55)
            self.assertEqual(theme["icons"]["menu.cursor-inset"],"2"+"0"*7+"1"+"0"*55)
            self.assertEqual(theme["icons"]["lcd.watts"],"2"+"0"*15+"1"+"0"*239)
            # Full trainer/settings cells keep sparse strokes and native size.
            for key,w,h in (
                ("navigation.return-full",8,16),("cursor.right-filled",8,8),
                ("cursor.right-inset",8,8),("cursor.right-outline",8,8),
                ("trainer.icon",16,16),("trainer.course-icon",16,16),
                ("lcd.steps",40,16),("lcd.time",32,16),("lcd.days",40,16),
                ("lcd.total-days",64,16),("settings.sound-label",40,16),
                ("settings.shade-label",40,16),("settings.contrast-sample",8,16),
                ("lcd.colon",8,16),("lcd.hyphen",8,16)
            ):
                self.assertEqual(theme["icons"][key],"2"+"0"*(w-1)+"1"+"0"*(w*h-w-1))
            for key,w,h in (
                ("battle.actions",96,32),("battle.hp-segment",8,8),
                ("battle.hit-effect",16,32),("battle.critical-effect",16,32),
                ("battle.cloud",32,24),("battle.star",8,8),
                ("dowsing.attempt-label",32,16),("dowsing.attempt-suffix",24,16),
                ("cursor.up-filled",8,8),("cursor.up-inset",8,8),
                ("inventory.item-detail",32,24),("inventory.gift-detail",32,24),
                ("radar.bubble-one-full",16,16),("radar.bubble-two-full",16,16),
                ("radar.bubble-three-full",16,16),("radar.reveal",16,16),
                ("message.dowsing-search",96,16),("message.dowsing-found",96,16),
                ("message.dowsing-empty",96,16),("message.battle-encounter",96,16),
                ("message.battle-caught",96,16),("message.battle-stare",96,16)
            ):
                self.assertEqual(theme["icons"][key],"2"+"0"*(w-1)+"1"+"0"*(w*h-w-1))
            self.assertLess(len(json.dumps(theme,separators=(",",":")).encode("ascii")),64*1024)
            self.assertEqual(len(scores["scores"]),16)
            self.assertEqual(scores["scores"]["move"],[120,123,6,2,0,127])
            # The transfer table uses nonsequential source digit/label
            # addresses. A distinct pixel in each source must not change a
            # neighboring digit or the selected heading.
            altered=bytearray(overlay)
            altered[0x021F5918-base]=0xff # digit 3
            altered[0x021F7558-base]=0xff # Dowsing title
            altered[0x021F6718-base]=0xff # closing cloud
            altered[0x021F5708-base]=0xff # capture star
            altered_theme,_=checked_overlay_theme(altered,base)
            self.assertNotEqual(altered_theme["icons"]["lcd.digit-3"],theme["icons"]["lcd.digit-3"])
            self.assertEqual(altered_theme["icons"]["lcd.digit-2"],theme["icons"]["lcd.digit-2"])
            self.assertNotEqual(altered_theme["icons"]["menu.label-dowsing"],theme["icons"]["menu.label-dowsing"])
            self.assertEqual(altered_theme["icons"]["menu.label-radar"],theme["icons"]["menu.label-radar"])
            self.assertNotEqual(altered_theme["icons"]["battle.cloud"],theme["icons"]["battle.cloud"])
            self.assertNotEqual(altered_theme["icons"]["battle.star"],theme["icons"]["battle.star"])
            self.assertEqual(altered_theme["icons"]["battle.hit-effect"],theme["icons"]["battle.hit-effect"])
            changed=bytearray(overlay);changed[UI_MAP[0][1]-base]^=1
            with self.assertRaises(FormatError):checked_overlay_theme(changed,base)
            out=p/"theme";result=extract_ui_theme(rom,out)
            self.assertEqual(result["ui_icons"],len(UI_MAP))
            self.assertEqual(json.loads((out/"walker.theme.json").read_text()),theme)
            self.assertTrue((out/"ui/menu.radar.png").is_file())
            # Complete pack integration, same ready-to-use standalone file.
            pack=p/"pack"
            info=extract(rom,pack,png=False,ui_icons=True)
            self.assertEqual(info["ui_icons"],len(UI_MAP))
            self.assertEqual(json.loads((pack/"walker.theme.json").read_text()),theme)
            self.assertEqual(hashlib.sha256(rom.read_bytes()).digest(),digest)
            core=os.environ.get("OPENWALKER_ROOT")
            if core and (Path(core)/"tools/ui_theme.py").is_file():
                compiled=p/"compiled.json"
                subprocess.run([sys.executable,str(Path(core)/"tools/ui_theme.py"),"compile",str(pack),
                                "--out",str(compiled)],check=True,capture_output=True)
                self.assertEqual(json.loads(compiled.read_text()),theme)
                checked=subprocess.run([sys.executable,str(Path(core)/"tools/sprite_pack.py"),"validate",str(pack)],
                                       check=True,capture_output=True,text=True)
                self.assertEqual(json.loads(checked.stdout)["ui_icons"],len(UI_MAP))

    def test_firmware_known_hash_gating_and_complete_resident_assets(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);src=root/"synthetic.bin";data=bytearray(FIRMWARE_SIZE)
            for _,offset,w,h,planes in FIRMWARE_ART:data[offset]=1
            src.write_bytes(data)
            assets,periods=decode_firmware_assets(bytes(data))
            self.assertEqual(len(assets),7);self.assertEqual(len(periods),42)
            self.assertEqual(assets["walker"][0],"2")
            self.assertEqual(assets["font"][0],"3")
            with self.assertRaisesRegex(FormatError,"Unknown firmware"):
                extract_firmware(src,root/"rejected")
            self.assertFalse((root/"rejected").exists())
            # Internal synthetic fixture only; production still requires the
            # known retail hash and never accepts arbitrary binaries.
            with patch("openwalker_extractor.ui_theme.FIRMWARE_SHA256",hashlib.sha256(data).hexdigest()):
                info=extract_firmware(src,root/"assets")
                self.assertEqual(info["firmware_graphics"],6)
                self.assertEqual(len(list((root/"assets").glob("*.png"))),7)
            self.assertEqual(src.read_bytes(),data)


if __name__=="__main__":unittest.main()
