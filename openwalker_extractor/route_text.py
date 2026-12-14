"""Optional English HGSS course descriptions from the user's native ROM.
Only numeric message indices and the relevant glyph decoding are included;
no original game dialogue is bundled.
"""
import struct
from .formats import FormatError, narc, checked_slice

MESSAGE_PATH = "a/0/2/7"
WALKER_BANK = 274
NAME_FIRST = 91
DESCRIPTION_FIRST = 119
COURSES = 27


def _message(bank: bytes, index: int) -> str:
    count, key = struct.unpack("<HH", checked_slice(bank, 0, 4, "message header"))
    table_end = 4 + count * 8
    if not 0 <= index < count <= 4096 or table_end > len(bank):
        raise FormatError("Invalid route message table")
    row = index + 1  # native bank encryption is one-based
    mask = (765 * row * key) & 0xffff
    mask |= mask << 16
    offset, length = struct.unpack("<II", checked_slice(bank, 4 + index * 8, 8, "message index"))
    offset ^= mask
    length ^= mask
    if offset < table_end or offset % 2 or not 1 <= length <= 256:
        raise FormatError("Invalid route message range")
    words = struct.unpack("<" + "H" * length, checked_slice(bank, offset, length * 2, "route message"))
    text = []
    seed = row * 596947 & 0xffff
    punctuation = {0x01de:" ", 0x0001:" ", 0x01ab:"!", 0x01ac:"?", 0x01ad:",",
                   0x01ae:".", 0x01b1:"/", 0x01b3:"’", 0x01be:"-", 0x0188:"é", 0xe000:" "}
    for word in words:
        code = word ^ seed
        seed = (seed + 18749) & 0xffff
        if code == 0xffff:
            return " ".join("".join(text).split())
        for start, count, base in ((0x121, 10, "0"), (0x12b, 26, "A"), (0x145, 26, "a")):
            if start <= code < start + count:
                text.append(chr(ord(base) + code - start))
                break
        else:
            if code not in punctuation:
                raise FormatError("Unsupported course text glyph")
            text.append(punctuation[code])
    raise FormatError("Missing route message terminator")


def course_text(bank: bytes) -> dict[str, str]:
    # Confirm the expected bank/layout using its first and last names,
    # rather than accidentally attaching unrelated dialogue to a route.
    if (_message(bank, NAME_FIRST).casefold() != "refreshing field" or
            _message(bank, NAME_FIRST + COURSES - 1).casefold() != "amity meadow"):
        raise FormatError("Unrecognized English walker message layout")
    descriptions = {str(i): _message(bank, DESCRIPTION_FIRST + i) for i in range(COURSES)}
    if any(not 20 <= len(text) <= 240 for text in descriptions.values()):
        raise FormatError("Incomplete course descriptions")
    return descriptions


def read_course_descriptions(rom) -> dict[str, str]:
    """Gracefully omit unsupported text instead of blocking sprite extraction."""
    if not rom.game_code.endswith("E"):
        return {}
    try:
        members = narc(rom.file_at(MESSAGE_PATH))
        if WALKER_BANK >= len(members):
            return {}
        return course_text(members[WALKER_BANK])
    except (FormatError, UnicodeError, struct.error):
        return {}
