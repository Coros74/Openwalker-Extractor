"""Decode the original HGSS PC-box icon archive from a user's ROM.

Reference: pret/pokeheartgold, revision 1d3ed07c1eb41af5943ac525e734a7217600e243:
heartgold.us/filesystem.csv; src/pokemon_icon_idx.c; icongra/poke_icon
builder and cell dimensions. Only factual palette-bank assignments are
retained here; no palette colors, sprite pixels, or original code are copied.
"""
import struct
from .formats import FormatError, NdsRom, narc, u16, u32

BOX_PATH="a/0/2/0"
BOX_COUNT=551
# Palette bank by native member 8..546. Derived independently for each
# member from GetMonIconNaixEx and GetMonIconPaletteEx, including their
# different alternate-form offsets. x = nonselectable/unused member.
BANKS=(
    "111000022110122000210022202222222200210022100000222111212000002220201112"
    "211100000012222222222222122000111221221100100002201210220022200000022010"
    "000022011111122222220010220001220020012211112211100222000010222002001200"
    "200220000200000002122111110201010111010000002222020211111102200111201122"
    "111102221200222222001000020120020101021111110002100000102000200100001000"
    "202200001022000022002201001111002200002200000100011110000001000222220102"
    "0220010000000222110200100011001021021102201022000022000000010xx000x00000"
    "00000000000000000000001010000100000"
)
MEMBER_BANK={i+8:int(bank) for i,bank in enumerate(BANKS) if bank!="x"}


def section(data,magic,tag):
    """Single-section Nitro graphic resource, strict standard header."""
    if (len(data)<24 or data[:4]!=magic or data[4:6] not in (b"\xff\xfe",b"\xfe\xff")
            or u16(data,12)!=16 or u16(data,14)!=1 or u32(data,8)!=len(data)
            or data[16:20]!=tag or u32(data,20)!=len(data)-16):
        raise FormatError(f"Invalid {magic.decode()} box icon resource")
    return data[16:]


def colors(palette):
    p=section(palette,b"RLCN",b"TTLP")
    if (len(p)<24 or u32(p,8)!=3 or u32(p,12)!=0 or u32(p,20)!=16
            or u32(p,16)!=len(p)-24 or not 96<=len(p)-24<=512 or (len(p)-24)%32):
        raise FormatError("Unexpected 4-bit box icon palette layout")
    words=struct.unpack_from(f"<{(len(p)-24)//2}H",p,24)
    result=[]
    for bank in range(3):
        rgba=[]
        for i,c in enumerate(words[bank*16:bank*16+16]):
            def scale(v): return (v<<3)|(v>>2)
            rgba.append(bytes((scale(c&31),scale((c>>5)&31),scale((c>>10)&31),255)) if i else bytes(4))
        result.append(rgba)
    return result


def decode_icon(member,palette):
    c=section(member,b"RGCN",b"RAHC")
    if (len(c)!=32+1024 or (u16(c,8),u16(c,10)) not in ((0xffff,0xffff),(8,4))
            or u32(c,12)!=3 or u32(c,20)!=0 or u32(c,24)!=1024 or u32(c,28)!=24):
        raise FormatError("Unexpected two-frame 4-bit box icon NCGR layout")
    if len(palette)!=16 or any(len(rgba)!=4 for rgba in palette):
        raise FormatError("Invalid icon palette")
    raw=c[32:]
    frames=[]
    # 32x64 image: two contiguous 32x32 cells (tile offsets 0 and 16).
    # Nintendo 4bpp tiles: 8x8 pixels, low nibble precedes high nibble.
    for frame in range(2):
        pixels=bytearray()
        for y in range(32):
            for x in range(32):
                tile=frame*16+(y//8)*4+x//8
                value=raw[tile*32+(y%8)*4+(x%8)//2]
                pixels.extend(palette[(value>>(4*(x%2)))&15])
        frames.append(bytes(pixels))
    return tuple(frames)


def read_box_icons(rom_path):
    with NdsRom(rom_path) as rom:
        members=narc(rom.file_at(BOX_PATH))
    if len(members)!=BOX_COUNT:
        raise FormatError(f"Unexpected PC box archive member count: {len(members)}")
    palette=colors(members[0])
    return {i:decode_icon(members[i],palette[bank]) for i,bank in MEMBER_BANK.items()}
