"""HGSS walker-specific archive and species/form mapping.

All graphic data comes from the user's ROM. The two small lookup algorithms
describe numeric member indices; route pixels and gender table are read from
overlay 112 instead of copying the tables/art into this project.
"""
from __future__ import annotations
import json
from pathlib import Path
import shutil
import struct
import tempfile
import zlib
from collections.abc import Callable
from .formats import FormatError, NdsRom, checked_slice, narc, lz10
from .box_icons import read_box_icons
from .music import render_menu_music, WAV_NAME
from .ui_theme import write_theme
from .route_text import read_course_descriptions

LARGE_PATH = "a/2/5/6"
SMALL_PATH = "a/2/4/8"
SPECIES_COUNT = 493
LARGE_COUNT = 664
SMALL_COUNT = 540

# Special-case numeric member ranges, zero-based; derived from the title's
# overlay 112 species/form selection routine (ov112_021E9480 in US HG).
# Each tuple is (first large archive member, number of supported forms).
LARGE_FORMS = {
    172: (662, 2), 201: (590, 28), 351: (618, 4), 386: (586, 4),
    412: (622, 3), 413: (625, 3), 421: (632, 2), 422: (628, 2),
    423: (630, 2), 479: (654, 6), 487: (660, 2), 492: (652, 2),
    493: (634, 18),
}
# First nonzero-form member in the small icon archive. Form 0 uses species ID.
# These are the icon selection indices, minus the seven UI resources that
# precede them in the ordinary icon archive.
SMALL_FORMS = {
    386: 496, 201: 500, 412: 527, 413: 529, 422: 531,
    423: 532, 487: 533, 492: 534, 479: 535,
}


def gender_table(data: bytes) -> tuple[int, list[tuple[int, int]]]:
    """Locate and validate the table rather than relying on a fixed offset."""
    signature = struct.pack("<8H", 0, 0, 0, 0, 1, 1, 2, 493)
    candidates = []
    start = 0
    while True:
        offset = data.find(signature, start)
        if offset < 0:
            break
        start = offset + 1
        if offset % 2 or offset + (SPECIES_COUNT + 1) * 4 > len(data):
            continue
        pairs = list(struct.iter_unpack("<HH", data[offset:offset + (SPECIES_COUNT + 1) * 4]))
        if pairs[0] != (0, 0) or any(male != i - 1 for i, (male, _) in enumerate(pairs[1:], 1)):
            continue
        alt = [female for male, female in pairs if female != male]
        if sorted(alt) != list(range(493, 586)):
            continue
        candidates.append((offset, pairs))
    if len(candidates) != 1:
        raise FormatError("Could not uniquely identify HGSS species/gender table in overlay 112")
    return candidates[0]


def route_table(data: bytes, base: int) -> tuple[int, dict[int, bytes]]:
    """Find the nine route image pointers by their verified 192-byte strides.

    Index 0 is not a standard course background; standard course IDs use 1..8.
    All pointers must reside in this overlay, and the shape must be unique.
    """
    candidates = []
    # The eight stock backgrounds are in this order within a contiguous
    # image block (one unreferenced member lies between 5 and 7).
    order = (8, 0, 5, 7, 4, 1, 3, 2)
    for offset in range(0, len(data) - 35, 4):
        ptrs = struct.unpack_from("<9I", data, offset)
        block = ptrs[2]
        if ptrs[1] != block + 8 * 192 or ptrs[3] != block + 5 * 192:
            continue
        if tuple(ptrs[1:]) != tuple(block + i * 192 for i in order):
            continue
        if len(set(ptrs)) != 9 or any(p < base or p - base + 192 > len(data) for p in ptrs):
            continue
        candidates.append((offset, {i: checked_slice(data, ptrs[i] - base, 192, "route image")
                                    for i in range(1, 9)}))
    if len(candidates) != 1:
        raise FormatError("Could not uniquely identify the stock route-image table in overlay 112")
    return candidates[0]


def decode_frame(raw: bytes, width: int, height: int) -> bytes:
    """Two interleaved bit planes per column, in vertical eight-pixel pages.

    Original data is MSB shade plane then LSB shade plane; bits themselves
    advance from top (bit zero) to bottom. Output row-major shades 0..3.
    No artificial transparency, resize, mirroring or recoloring.
    """
    if width <= 0 or height <= 0 or height % 8 or len(raw) != width * height // 4:
        raise FormatError("Invalid walker bitmap shape")
    shade = bytearray(width * height)
    for y in range(height):
        page, bit = divmod(y, 8)
        for x in range(width):
            i = (page * width + x) * 2
            shade[y * width + x] = (((raw[i] >> bit) & 1) << 1) | ((raw[i + 1] >> bit) & 1)
    return bytes(shade)


def decode_pair(member: bytes, width: int, height: int) -> tuple[bytes, bytes]:
    size = width * height // 4
    raw = lz10(member, size * 2)
    return decode_frame(raw[:size], width, height), decode_frame(raw[size:], width, height)


def indices(pairs: list[tuple[int, int]]) -> list[dict]:
    """Build deterministic, unambiguous schema-1 species selectors."""
    records = []
    for species in range(1, SPECIES_COUNT + 1):
        male, female = pairs[species]
        if species in LARGE_FORMS:
            first, count = LARGE_FORMS[species]
            # Base form is also the species-wide fallback.
            records.append({"species": species, "large_index": first, "small_index": species})
            for form in range(1, count):
                small = SMALL_FORMS[species] + form - 1 if species in SMALL_FORMS else species
                records.append({"species": species, "form": form, "large_index": first + form,
                                "small_index": small})
        else:
            records.append({"species": species, "large_index": male, "small_index": species})
            if female != male:
                records.append({"species": species, "gender": 1, "large_index": female,
                                "small_index": species})
    return records


def _png_chunk(name: bytes, content: bytes) -> bytes:
    return (struct.pack(">I", len(content)) + name + content +
            struct.pack(">I", zlib.crc32(name + content) & 0xFFFFFFFF))


def write_frame(path: Path, pixels: bytes, width: int, height: int, png: bool) -> None:
    if len(pixels) != width * height or any(x > 3 for x in pixels):
        raise FormatError("Invalid indexed frame")
    rows = ["".join(str(x) for x in pixels[y:y + width]) for y in range(0, len(pixels), width)]
    path.write_text("\n".join(rows) + "\n", encoding="ascii", newline="\n")
    if png:
        # Standard 8-bit grayscale PNG with exact quarter-palette values,
        # using only the standard library. TXT remains the canonical input.
        gray = bytes(255 - x * 85 for x in pixels)
        scanlines = b"".join(b"\0" + gray[y:y + width] for y in range(0, len(gray), width))
        ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
        path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\n" +
            _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(scanlines, 9)) +
            _png_chunk(b"IEND", b""))


def write_box_frame(path: Path,pixels: bytes,png: bool) -> None:
    if len(pixels)!=32*32*4:
        raise FormatError("Invalid box RGBA frame")
    rows=[pixels[y*128:(y+1)*128].hex() for y in range(32)]
    path.write_text("\n".join(rows)+"\n",encoding="ascii",newline="\n")
    if png:
        scanlines=b"".join(b"\0"+pixels[y*128:(y+1)*128] for y in range(32))
        ihdr=struct.pack(">IIBBBBB",32,32,8,6,0,0,0)
        path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\n"+
            _png_chunk(b"IHDR",ihdr)+_png_chunk(b"IDAT",zlib.compress(scanlines,9))+_png_chunk(b"IEND",b""))


def _write_json(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n", encoding="ascii", newline="\n")


def read_game(rom_path: Path):
    with NdsRom(rom_path) as rom:
        large, small = narc(rom.file_at(LARGE_PATH)), narc(rom.file_at(SMALL_PATH))
        if len(large) != LARGE_COUNT or not SMALL_COUNT <= len(small) <= 4096:
            raise FormatError(f"Unexpected walker archive member counts: large={len(large)}, small={len(small)}")
        base, overlay = rom.overlay(112)
        gender_offset, pairs = gender_table(overlay)
        route_offset, routes = route_table(overlay, base)
        metadata = {"game_code": rom.game_code, "large_members": len(large), "small_members": len(small),
                    "overlay_ram_address": f"0x{base:08X}",
                    "gender_table_offset": f"0x{gender_offset:X}",
                    "route_table_offset": f"0x{route_offset:X}"}
        descriptions=read_course_descriptions(rom)
        if descriptions: metadata["route_descriptions"]=descriptions
    return metadata, large, small, pairs, routes


def extract(rom_path: Path, output: Path, *, png: bool = True, box_icons: bool = True,
            progress: Callable[[str, int, int], None] | None = None, music_renderer: Path | None = None, ui_icons: bool = False) -> dict:
    output = Path(output).expanduser().resolve()
    if output.exists():
        raise FormatError(f"Output directory already exists: {output}")
    if not output.parent.is_dir():
        raise FormatError("Output parent directory must exist")
    def report(phase: str, completed: int, total: int) -> None:
        if progress is not None:
            progress(phase, completed, total)

    report("Reading the ROM", 0, 0)
    metadata, large, small, pairs, routes = read_game(rom_path)
    icons=read_box_icons(rom_path) if box_icons else {}
    total = 2 * (len(large) + SMALL_COUNT) + len(routes) + 1 + len(icons) + int(music_renderer is not None) + int(ui_icons)
    completed = 0
    records = indices(pairs)
    # Validate and decode all specified large and small archive members before
    # creating files. Extra small members (if any) are not guessed at.
    frames_large, frames_small = [], []
    for phase, members, frames, w, h in (
            ("Decoding large sprites", large, frames_large, 64, 48),
            ("Decoding small sprites", small[:SMALL_COUNT], frames_small, 32, 24)):
        report(phase, completed, total)
        for member in members:
            frames.append(decode_pair(member, w, h))
            completed += 1
            if completed % 32 == 0:
                report(phase, completed, total)
    if any(not 0 <= r["large_index"] < len(frames_large) or
           not 0 <= r["small_index"] < len(frames_small) for r in records):
        raise FormatError("Sprite lookup references nonexistent archive member")
    if box_icons and any(r["small_index"]+7 not in icons for r in records):
        raise FormatError("PC box lookup references an unknown native icon")
    stage = Path(tempfile.mkdtemp(prefix=f".{output.name}.tmp-", dir=output.parent))
    try:
        (stage / "large").mkdir()
        (stage / "small").mkdir()
        (stage / "routes").mkdir()
        for kind, w, h, frames in (("large", 64, 48, frames_large), ("small", 32, 24, frames_small)):
            phase = f"Writing {kind} sprites"
            report(phase, completed, total)
            for index, pair in enumerate(frames):
                for frame, pixels in enumerate(pair):
                    write_frame(stage / kind / f"{index:03d}-{frame}.txt", pixels, w, h, png)
                completed += 1
                if completed % 32 == 0:
                    report(phase, completed, total)
        if icons:
            (stage/"box").mkdir()
            report("Writing PC box icons",completed,total)
            for index,pair in icons.items():
                for frame,pixels in enumerate(pair):
                    write_box_frame(stage/"box"/f"{index:03d}-{frame}.rgba",pixels,png)
                completed+=1
                if completed%32==0: report("Writing PC box icons",completed,total)
        manifest = {"schema": 1, "species_namespace": "national", "entries": []}
        for record in records:
            entry = {k: record[k] for k in ("species", "form", "gender") if k in record}
            for kind in ("large", "small"):
                entry[kind] = [f"{kind}/{record[kind + '_index']:03d}-{f}.txt" for f in range(2)]
            if icons:
                entry["box"]=[f"box/{record['small_index']+7:03d}-{f}.rgba" for f in range(2)]
            manifest["entries"].append(entry)
        backgrounds = {}
        report("Writing route backgrounds", completed, total)
        for i, raw in routes.items():
            relative = f"routes/background-{i}.txt"
            write_frame(stage / relative, decode_frame(raw, 32, 24), 32, 24, png)
            backgrounds[str(i)] = relative
            completed += 1
        if music_renderer is not None:
            report("Rendering optional menu music",completed,total)
            (stage/"music").mkdir()
            metadata["menu_music"]=render_menu_music(rom_path,stage/"music"/WAV_NAME,music_renderer)
            completed+=1
        if ui_icons:
            report("Extracting native UI icons",completed,total)
            manifest["ui"]=write_theme(stage,rom_path,png=png)
            metadata["ui_icons"]=len(manifest["ui"])
            metadata["native_sound_scores"]=16
            completed+=1
        report("Creating sprite manifest", completed, total)
        _write_json(stage / "manifest.json", manifest)
        route_manifest={"schema":1,"catalog":"hgss","backgrounds":backgrounds}
        descriptions=metadata.pop("route_descriptions",{})
        if descriptions:route_manifest["descriptions"]=descriptions
        metadata["route_descriptions"]=len(descriptions)
        _write_json(stage / "route-backgrounds.json",route_manifest)
        _write_json(stage / "extraction-info.json", {"schema": 1, **metadata,
                    "species": SPECIES_COUNT, "sprite_entries": len(records), "route_backgrounds": len(routes), "box_icons":len(icons)})
        if output.exists():
            raise FormatError("Output directory appeared during extraction; refusing to replace it")
        stage.rename(output)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    report("Complete", total, total)
    return {**metadata, "species": SPECIES_COUNT, "sprite_entries": len(records), "route_backgrounds": len(routes), "box_icons":len(icons)}
