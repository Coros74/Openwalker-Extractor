"""All fixtures are generated from artificial pixels. No commercial ROM data."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

from openwalker_extractor.formats import FormatError, NdsRom, blz, lz10, narc
from openwalker_extractor.box_icons import MEMBER_BANK, BOX_COUNT, colors, decode_icon
from openwalker_extractor.hgss import decode_frame, decode_pair, extract, gender_table, indices, route_table, read_game

BASE = 0x021E5900


def literal_lz(raw):
    return b"\x10" + len(raw).to_bytes(3, "little") + b"".join(
        b"\x00" + raw[i:i+8] for i in range(0, len(raw), 8))


def fake_member(index, width, height):
    size = width * height // 4
    # Artificial marker at top left, with a distinct pattern in frame 1.
    first = struct.pack("<H", index) + bytes(size - 2)
    second = struct.pack("<H", index ^ 0xFFFF) + bytes(size - 2)
    return literal_lz(first + second)


def fake_narc(members):
    image = bytearray()
    entries = bytearray()
    for member in members:
        start = len(image)
        image.extend(member)
        entries.extend(struct.pack("<II", start, len(image)))
        image.extend(b"\xff" * (-len(image) % 4))

    def block(tag, payload):
        return tag + struct.pack("<I", len(payload) + 8) + payload

    parts = (block(b"BTAF", struct.pack("<HH", len(members), 0) + entries) +
             block(b"BTNF", struct.pack("<IHH", 4, 0, 1)) + block(b"GMIF", image))
    return struct.pack("<4sHHIHH", b"NARC", 0xFEFF, 0x0100, 16+len(parts), 16, 3) + parts


def fake_overlay():
    raw = bytearray(0x4000)
    # Use the validated shape without copying game mappings. The fixture
    # artificially assigns every female variant to the first 93 eligible IDs.
    pairs = [(0, 0)]
    for i in range(1, 494):
        pairs.append((i-1, i+490 if 3 <= i <= 95 else i-1))
    for i, (a, b) in enumerate(pairs):
        struct.pack_into("<HH", raw, 0x200+i*4, a, b)
    # Artificial route pixels: each background gets a unique marker.
    block = 0x1000
    order = (8, 0, 5, 7, 4, 1, 3, 2)
    ptrs = [BASE+0xE00]
    for i, off in enumerate(order, 1):
        image = block+off*192
        raw[image:image+192] = bytes([i, 0x03]) + bytes(190)
        ptrs.append(BASE+image)
    struct.pack_into("<9I", raw, 0x3000, *ptrs)
    return bytes(raw), pairs


def nitro_resource(magic,tag,payload):
    sec=tag+struct.pack("<I",8+len(payload))+payload
    return struct.pack("<4sHHIHH",magic,0xFEFF,0x0101,16+len(sec),16,1)+sec


def fake_palette():
    # Distinct synthetic banks; index zero deliberately nonzero to test alpha.
    words=[0]*256
    for bank,primary in enumerate((31,31<<5,31<<10)):
        words[bank*16]=0x7fff
        words[bank*16+1]=primary
        words[bank*16+2]=0x7fff
        words[bank*16+3]=0x001f|0x7c00
    return nitro_resource(b"RLCN",b"TTLP",struct.pack("<4I",3,0,512,16)+struct.pack("<256H",*words))


def fake_box_member(index):
    raw=bytearray(1024)
    raw[0]=0x21
    raw[32]=0x01  # next tile horizontally
    raw[128]=0x02 # next row of tiles
    raw[512]=0x03 # second frame
    return nitro_resource(b"RGCN",b"RAHC",struct.pack("<HH5I",0xffff,0xffff,3,0x10,0,1024,24)+raw)


def fake_rom(path,with_box=True,music_sdat=None,native_ui=False):
    large = fake_narc([fake_member(i, 64, 48) for i in range(664)])
    small = fake_narc([fake_member(i, 32, 24) for i in range(540)])
    overlay, _ = fake_overlay()
    if native_ui:
        from openwalker_extractor.ui_theme import UI_MAP,SCORE_POINTERS,BASE as THEME_BASE
        raw=bytearray(0x1B000)
        raw[:len(overlay)]=overlay
        for index,(_,literal,source,w,h,_,_,_) in enumerate(UI_MAP):
            struct.pack_into("<I",raw,literal-THEME_BASE,source)
            size=w*h//4
            raw[source-THEME_BASE:source-THEME_BASE+size]=bytes([1,2])+bytes(size-2)
        struct.pack_into("<I",raw,0x021F0DB8-THEME_BASE,0x021FF2CC)
        struct.pack_into("<I",raw,0x021F0DBC-THEME_BASE,0x021FF244)
        raw[0x021FF2CC-THEME_BASE:0x021FF2CC-THEME_BASE+16]=bytes([6]*16)
        for i,source in enumerate(SCORE_POINTERS):
            struct.pack_into("<I",raw,0x021FF244-THEME_BASE+4*i,source)
            raw[source-THEME_BASE:source-THEME_BASE+6]=bytes((120,123,6,i,0,127))
        overlay=bytes(raw)
    # Walker files 0/1, optional PC box archive 2, overlay last.
    def directory(name, child):
        return bytes([0x80 | len(name)]) + name + struct.pack("<H", child)

    subtables = [directory(b"a",0xF001),
                 directory(b"2",0xF002)+(directory(b"0",0xF005) if with_box else b""),
                 directory(b"4",0xF003)+directory(b"5",0xF004),b"\x018",b"\x016"]
    file_ids=[0,0,0,0,1]
    parents=[0,0xF000,0xF001,0xF002,0xF002]
    members=[small,large]
    if with_box:
        subtables.extend([directory(b"2",0xF006),b"\x010"])
        file_ids.extend([0,2])
        parents.extend([0xF001,0xF005])
        members.append(fake_narc([fake_palette()]+[fake_box_member(i) for i in range(1,BOX_COUNT)]))
    if music_sdat is not None:
        data_id=0xF000+len(subtables)
        sound_id=data_id+1
        subtables[0]+=directory(b"data",data_id)
        subtables.extend([directory(b"sound",sound_id),bytes([len(b"gs_sound_data.sdat")])+b"gs_sound_data.sdat"])
        file_ids.extend([0,len(members)])
        parents.extend([0xF000,data_id])
        members.append(music_sdat)
    overlay_id=len(members)
    members.append(overlay)
    offsets=[len(subtables)*8]
    for st in subtables[:-1]:offsets.append(offsets[-1]+len(st)+1)
    parents[0]=len(subtables)
    fnt=b"".join(struct.pack("<IHH",off,fid,parent) for off,fid,parent in zip(offsets,file_ids,parents))+b"".join(st+b"\0" for st in subtables)
    rom=bytearray(0x200)
    rom[0x0C:0x10]=b"IPKE"
    fnt_offset=len(rom);rom.extend(fnt)
    fat_offset=len(rom);fat_size=len(members)*8;rom.extend(bytes(fat_size))
    overlay_offset=len(rom);rom.extend(struct.pack("<8I",112,BASE,len(overlay),0,0,0,overlay_id,0))
    for i,member in enumerate(members):
        start=len(rom);rom.extend(member)
        struct.pack_into("<II",rom,fat_offset+i*8,start,len(rom))
    struct.pack_into("<6I",rom,0x40,fnt_offset,len(fnt),fat_offset,fat_size,overlay_offset,32)
    path.write_bytes(rom)


class FormatsTests(unittest.TestCase):
    def test_lz10_and_bounds(self):
        self.assertEqual(lz10(literal_lz(b"abcde"), 5), b"abcde")
        # one literal followed by an overlapping 5-byte backreference
        self.assertEqual(lz10(b"\x10\x06\x00\x00\x40a\x20\x00", 6), b"aaaaaa")
        for bad in (b"", b"\x10\x06\x00\x00\x80\x00\x00",
                    b"\x10\x06\x00\x00\x40a\xf0\x00"):
            with self.assertRaises(FormatError):
                lz10(bad, 6)

    def test_blz_and_bounds(self):
        # A literal prefix + three reverse literals + two overlapping references.
        payload = b"\x00\xf0\x00\xf0AAA\x18"
        data = b"prefix" + payload + struct.pack("<II", (8<<24)|16, 23)
        self.assertEqual(blz(data, 45), b"prefix"+b"A"*39)
        with self.assertRaises(FormatError):
            blz(data, 46)
        with self.assertRaises(FormatError):
            blz(data[:-4], 45)

    def test_narc(self):
        self.assertEqual(narc(fake_narc([b"a", b"two"])), [b"a", b"two"])
        bad = bytearray(fake_narc([b"a", b"two"]))
        struct.pack_into("<I", bad, 36, 0)  # second member begins before first ends
        with self.assertRaises(FormatError):
            narc(bytes(bad))

    def test_real_pixel_plane_significance(self):
        raw = bytes((0b00001010, 0b00001100, 0b00000001, 0))
        frame = decode_frame(raw, 2, 8)
        self.assertEqual(list(frame[:8]), [0, 2, 2, 0, 1, 0, 3, 0])
        pair = decode_pair(literal_lz(raw + bytes(4)), 2, 8)
        self.assertEqual(pair, (frame, bytes(16)))

    def test_box_tile_order_palette_and_forms(self):
        p=colors(fake_palette())
        self.assertEqual(len(MEMBER_BANK),536)
        self.assertEqual([MEMBER_BANK[i] for i in (8,32,503,507,533,534,536,541,546)],[1,2,0,0,0,1,1,1,0])
        frames=decode_icon(fake_box_member(32),p[2])
        self.assertEqual(frames[0][:12],bytes((0,0,255,255,255,255,255,255,0,0,0,0)))
        self.assertEqual(frames[0][8*4:9*4],bytes((0,0,255,255)))
        self.assertEqual(frames[0][8*32*4:8*32*4+4],bytes((255,255,255,255)))
        self.assertEqual(frames[1][:4],bytes((255,0,255,255)))
        for corrupted in (fake_box_member(1)[:-1],bytes(1072)):
            with self.assertRaises(FormatError):decode_icon(corrupted,p[0])
        with self.assertRaises(FormatError):colors(fake_palette()[:-1])

    def test_lookup_and_forms(self):
        ov, pairs = fake_overlay()
        self.assertEqual(gender_table(ov), (0x200, pairs))
        offset, backgrounds = route_table(ov, BASE)
        self.assertEqual(offset, 0x3000)
        self.assertEqual(list(backgrounds), list(range(1, 9)))
        self.assertEqual(backgrounds[8][:2], b"\x08\x03")
        records = indices(pairs)
        self.assertIn({"species": 3, "gender": 1, "large_index": 493, "small_index": 3}, records)
        self.assertIn({"species": 201, "form": 27, "large_index": 617, "small_index": 526}, records)
        self.assertIn({"species": 479, "form": 5, "large_index": 659, "small_index": 539}, records)
        with self.assertRaises(FormatError):
            gender_table(bytes(ov[:600]))
        with self.assertRaises(FormatError):
            route_table(ov, 0x02300000)


class IntegrationTests(unittest.TestCase):
    def test_full_cli_and_openwalker_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = tmp/"fictional.nds"
            out = tmp/"pack"
            fake_rom(source)
            digest = hashlib.sha256(source.read_bytes()).digest()
            with NdsRom(source) as rom:
                self.assertEqual(rom.file_id("a/2/5/6"), 1)
                self.assertEqual(rom.file_id("a/2/4/8"), 0)
                self.assertEqual(rom.file_id("a/0/2/0"),2)
                self.assertEqual(rom.overlay(112)[0], BASE)
                with self.assertRaises(FormatError):
                    rom.file_at("a/2/5/9")
            info, *_ = read_game(source)
            self.assertEqual(info["large_members"], 664)
            p = subprocess.run([sys.executable, "-m", "openwalker_extractor", str(source),
                                "--out", str(out)], check=True, capture_output=True, text=True)
            self.assertIn("Sprite pack:", p.stdout)
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), digest)
            pack = json.loads((out/"manifest.json").read_text())
            self.assertEqual(pack["schema"], 1)
            self.assertEqual(pack["species_namespace"], "national")
            self.assertEqual({x["species"] for x in pack["entries"]}, set(range(1, 494)))
            female = next(x for x in pack["entries"] if x["species"] == 3 and x.get("gender") == 1)
            self.assertEqual(female["large"], ["large/493-0.txt", "large/493-1.txt"])
            self.assertEqual(female["box"],["box/010-0.rgba","box/010-1.rgba"])
            form=next(x for x in pack["entries"] if x["species"]==201 and x.get("form")==27)
            self.assertEqual(form["box"],["box/533-0.rgba","box/533-1.rgba"])
            self.assertEqual(len(list((out/"box").glob("*.rgba"))),536*2)
            rgba=(out/female["box"][0]).read_text().splitlines()
            self.assertEqual((len(rgba),len(rgba[0])),(32,256))
            png=(out/female["box"][0]).with_suffix(".png").read_bytes()
            self.assertEqual(struct.unpack_from(">II",png,16),(32,32))
            self.assertEqual(png[25],6)
            size=struct.unpack_from(">I",png,33)[0]
            self.assertEqual(zlib.decompress(png[41:41+size])[:129],b"\0"+bytes.fromhex(rgba[0]))
            rows = (out/female["large"][0]).read_text().splitlines()
            self.assertEqual((len(rows[0]), len(rows)), (64, 48))
            # Every row in the indexed art must match the corresponding PNG.
            png = (out/female["large"][0]).with_suffix(".png").read_bytes()
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack_from(">II", png, 16), (64, 48))
            chunklen = struct.unpack_from(">I", png, 33)[0]
            self.assertEqual(png[37:41], b"IDAT")
            self.assertEqual(zlib.decompress(png[41:41+chunklen])[:65],
                             b"\0"+bytes(255-85*int(x) for x in rows[0]))
            self.assertEqual(len(list((out/"routes").glob("*.txt"))), 8)
            with self.assertRaises(FormatError):
                extract(source, out)

            # Optional integration against the real existing host-side importer.
            # CI pins a compatible OpenWalker source checkout, not a game ROM.
            core = os.environ.get("OPENWALKER_ROOT")
            if core:
                core = Path(core)
                companion = tmp/"companion.json"
                companion.write_text(json.dumps({"species":3, "name":"TEST", "level":5,
                                                  "gender":1, "form":0, "moves":[0,0,0,0]}))
                output = tmp/"session.json"
                subprocess.run([sys.executable, str(core/"tools/build_session.py"),
                                "--route", str(core/"content/hgss/routes/00-refreshing-field.json"),
                                "--companion", str(companion), "--sprite-pack", str(out/"manifest.json"),
                                "--route-sprite", str(out/"routes/background-1.txt"),
                                "--seed", "0", "--out", str(output)], check=True)
                session = json.loads(output.read_text())
                self.assertEqual(session["companion"]["art"]["large"][0], "".join(rows))
                self.assertEqual(len(session["encounters"][2]["art"]["large"][0]), 3072)
                self.assertEqual(len(session["route"]["art"]), 768)
                self.assertNotIn("box",session["companion"]["art"])
                if (core/"tools/box_art.py").exists():
                    check=subprocess.run([sys.executable,str(core/"tools/sprite_pack.py"),"validate",str(out)],check=True,capture_output=True,text=True)
                    self.assertEqual(json.loads(check.stdout)["box_entries"],len(pack["entries"]))
                    install=tmp/"installed"
                    subprocess.run([sys.executable,str(core/"tools/sprite_pack.py"),"import",str(out),"--out",str(install)],check=True,capture_output=True,text=True)
                    self.assertEqual((install/female["box"][0]).read_bytes(),(out/female["box"][0]).read_bytes())

    def test_old_layout_optional_walker_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            src=tmp/"fixture.nds"
            fake_rom(src,with_box=False)
            with self.assertRaises(FormatError):extract(src,tmp/"must-fail")
            self.assertFalse((tmp/"must-fail").exists())
            info=extract(src,tmp/"walker-only",png=False,box_icons=False)
            self.assertEqual(info["box_icons"],0)
            self.assertNotIn("box",json.loads((tmp/"walker-only"/"manifest.json").read_text())["entries"][0])

    def test_bad_rom_leaves_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = tmp/"bad.nds"
            source.write_bytes(bytes(0x200))
            with self.assertRaises(FormatError):
                extract(source, tmp/"pack")
            self.assertFalse((tmp/"pack").exists())


if __name__ == "__main__":
    unittest.main()
