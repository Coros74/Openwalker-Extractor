"""Small, bounded readers for the specific Nintendo DS file formats we need.

No ROM code is executed and no input file is modified.
"""
from __future__ import annotations
import mmap
import struct
from pathlib import Path


class FormatError(ValueError):
    """Input is malformed or has an unsupported layout."""


def checked_slice(data, start: int, length: int, label: str) -> bytes:
    if start < 0 or length < 0 or start > len(data) or length > len(data) - start:
        raise FormatError(f"{label}: out of bounds")
    return bytes(data[start:start + length])


def u16(data, offset: int) -> int:
    return int.from_bytes(checked_slice(data, offset, 2, "u16"), "little")


def u32(data, offset: int) -> int:
    return int.from_bytes(checked_slice(data, offset, 4, "u32"), "little")


class NdsRom:
    """Read only the NitroFS members and one ARM9 overlay needed by the extractor."""
    MAX_ROM = 512 * 1024 * 1024
    MAX_MEMBER = 16 * 1024 * 1024
    MAX_OVERLAY = 4 * 1024 * 1024

    def __init__(self, path: Path):
        self.path = Path(path)
        self.file = None
        self.data = None

    def __enter__(self):
        self.file = self.path.open("rb")
        try:
            size = self.file.seek(0, 2)
            if not 0x200 <= size <= self.MAX_ROM:
                raise FormatError("Not a supported Nintendo DS ROM size")
            self.data = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
            self.game_code = checked_slice(self.data, 0x0C, 4, "game code").decode("ascii", errors="replace")
            if self.game_code[:3] not in ("IPK", "IPG") or not self.game_code[3:].isalpha():
                raise FormatError(f"Not an HGSS ROM (game code {self.game_code!r})")
            self.fnt = self._table(0x40, "filename table", 8, 4 * 1024 * 1024)
            self.fat = self._table(0x48, "allocation table", 8, 4 * 1024 * 1024)
            self.overlays = self._table(0x50, "ARM9 overlays", 32, 128 * 1024)
            if len(self.fat) % 8 or len(self.overlays) % 32:
                raise FormatError("Misaligned FAT or overlay table")
            self.dir_count = u16(self.fnt, 6)
            if not 1 <= self.dir_count <= 0x1000 or self.dir_count * 8 > len(self.fnt):
                raise FormatError("Invalid filename directory count")
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, exc_type, exc, tb):
        if self.data is not None:
            self.data.close()
        if self.file is not None:
            self.file.close()

    def _table(self, header: int, label: str, minimum: int, maximum: int) -> bytes:
        offset, size = u32(self.data, header), u32(self.data, header + 4)
        if not minimum <= size <= maximum or offset < 0x200:
            raise FormatError(f"Invalid {label} size or offset")
        return checked_slice(self.data, offset, size, label)

    def file_id(self, path: str) -> int:
        parts = path.strip("/").split("/")
        folder = 0xF000
        for depth, part in enumerate(parts):
            if not part or not 0xF000 <= folder < 0xF000 + self.dir_count:
                raise FormatError("Invalid filename directory")
            entry = (folder - 0xF000) * 8
            cursor, file_id = u32(self.fnt, entry), u16(self.fnt, entry + 4)
            if cursor < self.dir_count * 8 or cursor >= len(self.fnt):
                raise FormatError("Invalid filename table offset")
            wanted = part.encode("ascii")
            found = None
            while cursor < len(self.fnt):
                marker = self.fnt[cursor]
                cursor += 1
                if marker == 0:
                    break
                n = marker & 0x7F
                if n == 0:
                    raise FormatError("Empty NitroFS filename")
                name = checked_slice(self.fnt, cursor, n, "NitroFS filename")
                cursor += n
                if marker & 0x80:
                    child = u16(self.fnt, cursor)
                    cursor += 2
                    if name == wanted and depth < len(parts) - 1:
                        if found is not None:
                            raise FormatError("Duplicate folder name")
                        found = child
                else:
                    if name == wanted and depth == len(parts) - 1:
                        if found is not None:
                            raise FormatError("Duplicate file name")
                        found = file_id
                    file_id += 1
            else:
                raise FormatError("Unterminated filename directory")
            if found is None:
                raise FormatError(f"Missing NitroFS member: {path}")
            folder = found
        return folder

    def member(self, file_id: int) -> bytes:
        if not 0 <= file_id < len(self.fat) // 8:
            raise FormatError("Invalid allocation-table file ID")
        begin, end = struct.unpack_from("<II", self.fat, file_id * 8)
        if begin < 0x200 or end < begin or end - begin > self.MAX_MEMBER:
            raise FormatError("Invalid ROM file range")
        return checked_slice(self.data, begin, end - begin, "ROM file")

    def file_at(self, path: str) -> bytes:
        return self.member(self.file_id(path))

    def overlay(self, overlay_id: int) -> tuple[int, bytes]:
        matches = [row for row in struct.iter_unpack("<8I", self.overlays) if row[0] == overlay_id]
        if len(matches) != 1:
            raise FormatError(f"Missing or duplicate ARM9 overlay {overlay_id}")
        _, addr, ram_size, _, _, _, file_id, flags_size = matches[0]
        if not 0x02000000 <= addr < 0x02400000 or not 1 <= ram_size <= self.MAX_OVERLAY:
            raise FormatError("Invalid overlay RAM address/size")
        data = self.member(file_id)
        if flags_size >> 24 & 1:
            compressed_size = flags_size & 0xFFFFFF
            if compressed_size and compressed_size != len(data):
                # Some images contain alignment padding outside the declared data.
                pad = data[compressed_size:] if compressed_size < len(data) else None
                if pad is None or len(pad) > 32 or any(b not in (0, 0xFF) for b in pad):
                    raise FormatError("Invalid compressed overlay size")
                data = data[:compressed_size]
            data = blz(data, ram_size)
        if len(data) != ram_size:
            raise FormatError("Overlay size differs from its table entry")
        return addr, data


def narc(data: bytes) -> list[bytes]:
    """Parse NARC's allocation and data blocks, ignoring only internal names."""
    if len(data) < 16 or data[:4] != b"NARC" or data[4:6] not in (b"\xff\xfe", b"\xfe\xff"):
        raise FormatError("Expected a Nintendo DS NARC")
    size, header, blocks = u32(data, 8), u16(data, 12), u16(data, 14)
    if not 16 <= header <= size <= len(data) or blocks != 3:
        raise FormatError("Invalid NARC header")
    if len(data) - size > 32 or any(b not in (0, 0xFF) for b in data[size:]):
        raise FormatError("Unexpected trailing NARC data")
    cursor = header
    sections = {}
    for _ in range(blocks):
        name = checked_slice(data, cursor, 4, "NARC block name")
        length = u32(data, cursor + 4)
        if name in sections or length < 8 or cursor + length > size:
            raise FormatError("Invalid NARC block")
        sections[name] = checked_slice(data, cursor + 8, length - 8, "NARC block")
        cursor += length
    if cursor != size or set(sections) != {b"BTAF", b"BTNF", b"GMIF"}:
        raise FormatError("Missing NARC allocation, names or image block")
    fat, image = sections[b"BTAF"], sections[b"GMIF"]
    count = u16(fat, 0)
    if not 1 <= count <= 4096 or 4 + 8 * count != len(fat):
        raise FormatError("Invalid NARC member table")
    members = []
    last_end = 0
    for i in range(count):
        start, end = struct.unpack_from("<II", fat, 4 + 8 * i)
        if start < last_end or end < start:
            raise FormatError("Invalid or overlapping NARC member")
        members.append(checked_slice(image, start, end - start, "NARC member"))
        last_end = end
    return members


def lz10(data: bytes, expected: int) -> bytes:
    """Nintendo's forward LZ10 stream; never allocate from an untrusted length."""
    if len(data) < 4 or data[0] != 0x10 or int.from_bytes(data[1:4], "little") != expected:
        raise FormatError(f"Expected LZ10 member expanding to {expected} bytes")
    out = bytearray()
    cursor = 4
    while len(out) < expected:
        if cursor >= len(data):
            raise FormatError("Truncated LZ10 flags")
        flags = data[cursor]
        cursor += 1
        for mask in (128, 64, 32, 16, 8, 4, 2, 1):
            if len(out) == expected:
                break
            if flags & mask:
                if cursor + 2 > len(data):
                    raise FormatError("Truncated LZ10 reference")
                first, second = data[cursor:cursor + 2]
                cursor += 2
                length = (first >> 4) + 3
                distance = ((first & 15) << 8 | second) + 1
                if distance > len(out) or length > expected - len(out):
                    raise FormatError("Invalid LZ10 reference")
                for _ in range(length):
                    out.append(out[-distance])
            else:
                if cursor >= len(data):
                    raise FormatError("Truncated LZ10 literal")
                out.append(data[cursor])
                cursor += 1
    # Encoders may finish the final 8-token group and align the member.
    # Permit bounded zero/FF filler; require the decoded length exactly.
    if len(data) - cursor > 16 or any(b not in (0, 0xFF) for b in data[cursor:]):
        raise FormatError("Unexpected bytes after LZ10 stream")
    return bytes(out)


def blz(data: bytes, expected: int) -> bytes:
    """Read reverse LZ overlay compression, preserving its literal prefix."""
    if len(data) < 8 or not len(data) < expected <= NdsRom.MAX_OVERLAY:
        raise FormatError("Invalid BLZ sizes")
    footer, extra = struct.unpack_from("<II", data, len(data) - 8)
    header, packed = footer >> 24, footer & 0xFFFFFF
    if not 8 <= header <= packed <= len(data) or len(data) + extra != expected:
        raise FormatError("Invalid BLZ trailer")
    source = len(data) - header
    boundary = len(data) - packed
    if any(b != 0xFF for b in data[source:len(data) - 8]):
        raise FormatError("Invalid BLZ footer padding")
    result = bytearray(expected)
    result[:boundary] = data[:boundary]
    dest = expected
    while dest > boundary:
        if source <= boundary:
            raise FormatError("Truncated BLZ flags")
        source -= 1
        flags = data[source]
        for mask in (128, 64, 32, 16, 8, 4, 2, 1):
            if dest == boundary:
                break
            if flags & mask:
                if source - boundary < 2:
                    raise FormatError("Truncated BLZ reference")
                first, second = data[source - 1], data[source - 2]
                source -= 2
                length, distance = (first >> 4) + 3, (((first & 15) << 8) | second) + 3
                if distance > expected - dest or length > dest - boundary:
                    raise FormatError("Invalid BLZ reference")
                for _ in range(length):
                    dest -= 1
                    result[dest] = result[dest + distance]
            else:
                if source <= boundary:
                    raise FormatError("Truncated BLZ literal")
                dest -= 1
                source -= 1
                result[dest] = data[source]
    if source != boundary:
        raise FormatError("BLZ stream did not end at its declared boundary")
    return bytes(result)
