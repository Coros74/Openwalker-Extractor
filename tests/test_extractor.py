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


def fake_rom(path):
    large = fake_narc([fake_member(i, 64, 48) for i in range(664)])
    small = fake_narc([fake_member(i, 32, 24) for i in range(540)])
    overlay, _ = fake_overlay()
    # Root /a/2/{4,5} folders; leaf 4/8 is FAT file 0 and 5/6 is 1.
    def directory(name, child):
        return bytes([0x80 | len(name)]) + name + struct.pack("<H", child)

    subtables = [directory(b"a", 0xF001), directory(b"2", 0xF002),
                 directory(b"4", 0xF003)+directory(b"5", 0xF004), b"\x018", b"\x016"]
    offsets = [40]
    for st in subtables[:-1]:
        offsets.append(offsets[-1]+len(st)+1)
    fnt = b"".join(struct.pack("<IHH", offsets[i], 1 if i==4 else 0,
                              5 if i==0 else (0xF000 if i==1 else 0xF001 if i==2 else 0xF002))
                   for i in range(5)) + b"".join(st+b"\0" for st in subtables)
    rom = bytearray(0x200)
    rom[0x0C:0x10] = b"IPKE"
    fnt_offset = len(rom)
    rom.extend(fnt)
    fat_offset = len(rom)
    rom.extend(bytes(24))
    overlay_offset = len(rom)
    rom.extend(struct.pack("<8I", 112, BASE, len(overlay), 0, 0, 0, 2, 0))
    for i, member in enumerate((small, large, overlay)):
        start = len(rom)
        rom.extend(member)
        struct.pack_into("<II", rom, fat_offset+i*8, start, len(rom))
    struct.pack_into("<6I", rom, 0x40, fnt_offset, len(fnt), fat_offset, 24, overlay_offset, 32)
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
