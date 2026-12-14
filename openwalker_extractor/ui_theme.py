"""Original walker UI from user-provided stock US HGSS overlay or firmware.

Only layout facts from public reverse-engineering source are retained.
No game graphics, sounds, firmware or save records are bundled.
"""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import zlib

from .formats import FormatError, NdsRom, checked_slice, u32

BASE=0x021E5900
# HGSS overlay 112 ov112_021E7DFC copies these literal pointers into the
# native EEPROM UiResources record. Reference pret/pokeheartgold @1d3ed07,
# independently mapped by lumirth/pw @6dc7bc0 include/resources.h.
# slot, literal address, source, native width/height, OpenWalker slot size, clear background
UI_MAP=(
 ("menu.radar",0x021E827C,0x021F5B98,16,16,16,16,False),
 ("menu.dowsing",0x021E8280,0x021F5CD8,16,16,16,16,False),
 ("menu.connect",0x021E8284,0x021F5BD8,16,16,16,16,False),
 ("menu.trainer",0x021E8288,0x021F5A18,16,16,16,16,False),
 ("menu.inventory",0x021E828C,0x021F5C98,16,16,16,16,False),
 ("menu.settings",0x021E8290,0x021F5AD8,16,16,16,16,False),
 ("inventory.pokeball",0x021E8250,0x021F56F8,8,8,8,8,False),
 ("inventory.item",0x021E8258,0x021F5648,8,8,8,8,False),
 ("inventory.cursor",0x021E8218,0x021F5698,8,8,8,8,True),
 ("status.battery-low",0x021E8278,0x021F56A8,8,8,8,8,False),
 ("home.watts",0x021E8208,0x021F5998,16,16,6,9,True),
 # Each native home feeling is a full 24x16 EEPROM raster.
 ("feeling.item",0x021E8B54,0x021F5E78,24,16,24,16,False),
 ("feeling.watts-50",0x021E8B58,0x021F5ED8,24,16,24,16,False),
 ("feeling.watts-20",0x021E8B5C,0x021F5F38,24,16,24,16,False),
 ("feeling.watts-10",0x021E8B60,0x021F5F98,24,16,24,16,False),
 ("feeling.bored",0x021E8B64,0x021F5FF8,24,16,24,16,False),
 ("feeling.reserved",0x021E8B68,0x021F6118,24,16,24,16,False),
 ("feeling.join",0x021E8B6C,0x021F60B8,24,16,24,16,False),
 ("dowsing.grass",0x021E82B0,0x021F5C58,16,16,16,16,True),
 ("dowsing.grass-empty",0x021E82B8,0x021F59D8,16,16,16,16,True),
 ("dowsing.cursor",0x021E820C,0x021F56C8,8,8,5,6,True),
 ("radar.grass",0x021E82D0,0x021F6DD8,32,24,32,24,True),
 ("radar.bubble-one",0x021E82D8,0x021F5A58,16,16,15,9,False),
 ("radar.bubble-two",0x021E82E0,0x021F5A98,16,16,15,9,False),
 ("radar.bubble-three",0x021E82E8,0x021F5B18,16,16,15,9,False),
 ("battle.hp-full",0x021E8310,0x021F5738,8,8,7,4,True),
 ("battle.pokeball",0x021E8250,0x021F56F8,8,8,12,11,True),
 ("item.generic",0x021E8704,0x021F67D8,32,24,12,12,True),
 ("navigation.left",0x021E823C,0x021F5898,8,16,3,5,True),
 ("navigation.right",0x021E8240,0x021F58D8,8,16,3,5,True),
 # Keep the old small slot for compatibility and export all native pixels
 # for the current renderer, where nearest-neighbour reduction can erase
 # thin stems or flags.
 ("peer.note",0x021E875C,0x021F5658,8,8,3,5,True),
 ("peer.note-full",0x021E875C,0x021F5658,8,8,8,8,True),
 ("settings.volume-off",0x021E8744,0x021F5D58,24,16,24,16,False),
 ("settings.volume-low",0x021E8734,0x021F5DB8,24,16,24,16,False),
 ("settings.volume-high",0x021E873C,0x021F6058,24,16,24,16,False),
 # Native 80x16 labels contain their own heading frames. All these
 # fixed-size menu rasters are copied into UiResources by ov112_021E7DFC.
 ("menu.label-radar",0x021E8294,0x021F7418,80,16,80,16,False),
 ("menu.label-dowsing",0x021E8298,0x021F7558,80,16,80,16,False),
 ("menu.label-connect",0x021E829C,0x021F7698,80,16,80,16,False),
 ("menu.label-trainer",0x021E82A0,0x021F77D8,80,16,80,16,False),
 ("menu.label-inventory",0x021E82A4,0x021F7918,80,16,80,16,False),
 ("menu.label-settings",0x021E82A8,0x021F7A58,80,16,80,16,False),
 ("menu.navigation-left",0x021E823C,0x021F5898,8,16,8,16,False),
 ("menu.navigation-right",0x021E8240,0x021F58D8,8,16,8,16,False),
 ("menu.cursor-filled",0x021E8218,0x021F5698,8,8,8,8,False),
 ("menu.cursor-inset",0x021E821C,0x021F5598,8,8,8,8,False),
 ("lcd.watts",0x021E8208,0x021F5998,16,16,16,16,False),
 ("lcd.slash",0x021E8204,0x021F57F8,8,16,8,16,False),
 ("lcd.digit-0",0x021E81D4,0x021F5758,8,16,8,16,False),
 ("lcd.digit-1",0x021E81D8,0x021F5858,8,16,8,16,False),
 ("lcd.digit-2",0x021E81DC,0x021F5778,8,16,8,16,False),
 ("lcd.digit-3",0x021E81E0,0x021F5918,8,16,8,16,False),
 ("lcd.digit-4",0x021E81E4,0x021F5838,8,16,8,16,False),
 ("lcd.digit-5",0x021E81E8,0x021F5978,8,16,8,16,False),
 ("lcd.digit-6",0x021E81EC,0x021F5798,8,16,8,16,False),
 ("lcd.digit-7",0x021E81F0,0x021F5878,8,16,8,16,False),
 ("lcd.digit-8",0x021E81F4,0x021F57B8,8,16,8,16,False),
 ("lcd.digit-9",0x021E81F8,0x021F58B8,8,16,8,16,False),
 # Trainer Card and Settings cells, copied by the same UI transfer routine.
 ("navigation.return-full",0x021E8244,0x021F58F8,8,16,8,16,False),
 ("cursor.right-filled",0x021E8230,0x021F56B8,8,8,8,8,False),
 ("cursor.right-inset",0x021E8234,0x021F5588,8,8,8,8,False),
 ("cursor.right-outline",0x021E8238,0x021F55A8,8,8,8,8,False),
 ("trainer.icon",0x021E86D0,0x021F5D18,16,16,16,16,False),
 ("trainer.course-icon",0x021E86D8,0x021F5C18,16,16,16,16,False),
 ("lcd.steps",0x021E86E0,0x021F65D8,40,16,40,16,False),
 ("lcd.time",0x021E86E8,0x021F61F8,32,16,32,16,False),
 # The days label is copied twice; the final 40x16 write supplies the art.
 ("lcd.days",0x021E86F4,0x021F6538,40,16,40,16,False),
 ("lcd.total-days",0x021E86FC,0x021F70D8,64,16,64,16,False),
 ("settings.sound-label",0x021E871C,0x021F6498,40,16,40,16,False),
 ("settings.shade-label",0x021E8724,0x021F63F8,40,16,40,16,False),
 ("settings.contrast-sample",0x021E872C,0x021F57D8,8,16,8,16,False),
 ("lcd.colon",0x021E81FC,0x021F5818,8,16,8,16,False),
 ("lcd.hyphen",0x021E8200,0x021F5938,8,16,8,16,False),
 # Full-size gameplay UI from the verified overlay 112 transfer table.
 ("cursor.up-filled",0x021E820C,0x021F56C8,8,8,8,8,False),
 ("cursor.up-inset",0x021E8210,0x021F5718,8,8,8,8,False),
 ("dowsing.attempt-label",0x021E82C0,0x021F6178,32,16,32,16,False),
 ("dowsing.attempt-suffix",0x021E82C8,0x021F5E18,24,16,24,16,False),
 ("battle.hit-effect",0x021E82F8,0x021F62F8,16,32,16,32,False),
 ("battle.critical-effect",0x021E8300,0x021F6378,16,32,16,32,False),
 ("battle.cloud",0x021E8308,0x021F6718,32,24,32,24,False),
 ("battle.star",0x021E8314,0x021F5708,8,8,8,8,False),
 ("battle.hp-segment",0x021E8310,0x021F5738,8,8,8,8,False),
 ("battle.actions",0x021E831C,0x021FE198,96,32,96,32,False),
 ("inventory.item-detail",0x021E8704,0x021F67D8,32,24,32,24,False),
 ("inventory.gift-detail",0x021E8714,0x021F7018,32,24,32,24,False),
 ("radar.bubble-one-full",0x021E82D8,0x021F5A58,16,16,16,16,False),
 ("radar.bubble-two-full",0x021E82E0,0x021F5A98,16,16,16,16,False),
 ("radar.bubble-three-full",0x021E82E8,0x021F5B18,16,16,16,16,False),
 ("radar.reveal",0x021E82F0,0x021F5B58,16,16,16,16,False),
 # Message directory rows 23 through 41, each 96x16 before borders.
 ("message.dowsing-search",0x021E881C,0x021F9C98,96,16,96,16,False),
 ("message.dowsing-found",0x021E8824,0x021FAB98,96,16,96,16,False),
 ("message.dowsing-empty",0x021E882C,0x021F9E18,96,16,96,16,False),
 ("message.dowsing-near",0x021E8834,0x021F9F98,96,16,96,16,False),
 ("message.dowsing-far",0x021E883C,0x021FA118,96,16,96,16,False),
 ("message.radar-search",0x021E8844,0x021FA298,96,16,96,16,False),
 ("message.radar-response",0x021E884C,0x021FA418,96,16,96,16,False),
 ("message.radar-escape",0x021E8854,0x021FA598,96,16,96,16,False),
 ("message.battle-encounter",0x021E885C,0x021FA718,96,16,96,16,False),
 ("message.battle-caught",0x021E8864,0x021FA898,96,16,96,16,False),
 ("message.battle-escape",0x021E886C,0x021FAA18,96,16,96,16,False),
 ("message.battle-defeat",0x021E8874,0x021FAD18,96,16,96,16,False),
 ("message.battle-attack",0x021E887C,0x021FAE98,96,16,96,16,False),
 ("message.battle-dodge",0x021E8884,0x021FB018,96,16,96,16,False),
 ("message.battle-critical",0x021E888C,0x021FB318,96,16,96,16,False),
 ("message.battle-hit",0x021E8894,0x021FB498,96,16,96,16,False),
 ("message.battle-throw",0x021E889C,0x021FB618,96,16,96,16,False),
 ("message.battle-almost",0x021E88A4,0x021FB918,96,16,96,16,False),
 ("message.battle-stare",0x021E88AC,0x021FBA98,96,16,96,16,False),



)
FIRMWARE_SIZE=49152
FIRMWARE_SHA256="f9e210a3b74afbbd12c5a66a51cc05cb9fbac986805ff0a3bfb4be6074d15607"
# lumirth/pw config/artwork.json; dimensions and offsets only.
FIRMWARE_ART=(("walker",47988,32,32,2),("neutral-face",48244,16,8,2),
 ("smile-face",48276,16,8,2),("frown-face",48308,16,8,2),
 ("button-arrow",48340,8,8,2),("ir-signal",48356,8,8,2),("font",48372,108,8,1))
SCORE_NAMES=("confirm","back","move","radar-response","failure","found","completion","success",
             "score-8","peer-play","battle-encounter","hit","dodge","critical","escape","throw")
SCORE_POINTERS=(0x021FF17A,0x021FF1A4,0x021FF16C,0x021FF172,0x021FF19A,0x021FF1D8,
                0x021FF200,0x021FF21C,0x021FF1B8,0x021FF1C6,0x021FF284,0x021FF192,
                0x021FF182,0x021FF18A,0x021FF1AE,0x021FF1EC)


def decode_raster(raw,w,h,planes=2):
    if len(raw)!=w*h*planes//8 or h%8:raise FormatError("Invalid native UI raster size")
    out=[]
    for y in range(h):
        for x in range(w):
            i=((y//8)*w+x)*planes
            v=0
            for p in range(planes):v=v*2+((raw[i+p]>>(y%8))&1)
            out.append(str(v if planes==2 else v*3))
    return "".join(out)


def fit(pixels,w,h,tw,th,transparent):
    # Preserve aspect ratio when the prototype has a smaller icon footprint.
    # Exact-size native slots retain all pixel values.
    if w*th>=h*tw: nw=tw;nh=max(1,h*tw//w)
    else: nh=th;nw=max(1,w*th//h)
    out=list("."*(tw*th))
    ox=(tw-nw)//2;oy=(th-nh)//2
    for y in range(nh):
        for x in range(nw):
            p=pixels[(min(h-1,(2*y+1)*h//(2*nh)))*w+min(w-1,(2*x+1)*w//(2*nw))]
            out[(oy+y)*tw+ox+x]="." if transparent and p=="0" else p
    return "".join(out)


def checked_overlay_theme(overlay,base):
    if base!=BASE:raise FormatError("UI extraction requires verified stock US HGSS overlay layout")
    icons={}
    for name,literal,source,w,h,tw,th,transparent in UI_MAP:
        if u32(overlay,literal-base)!=source:
            raise FormatError(f"Native UI asset pointer differs: {name}")
        raw=checked_slice(overlay,source-base,w*h//4,name)
        icons[name]=fit(decode_raster(raw,w,h),w,h,tw,th,transparent)
    # Raw note commands are isolated from runtime icon theme; sound player
    # can synthesize them. Two independent literal pointers and every entry
    # pointer must match the verified transfer routine before reading bytes.
    if u32(overlay,0x021F0DB8-base)!=0x021FF2CC or u32(overlay,0x021F0DBC-base)!=0x021FF244:
        raise FormatError("Native sound directory layout differs")
    lengths=checked_slice(overlay,0x021FF2CC-base,16,"sound lengths")
    if sum(lengths)>480:raise FormatError("Native sound directory exceeds EEPROM capacity")
    scores={}
    for i,(name,source,size) in enumerate(zip(SCORE_NAMES,SCORE_POINTERS,lengths)):
        if u32(overlay,0x021FF244-base+4*i)!=source or not 2<=size<=128 or size%2:
            raise FormatError("Invalid native sound score directory entry")
        raw=checked_slice(overlay,source-base,size,name)
        if (raw[-1]&127) not in (126,127):raise FormatError("Native sound score lacks end/repeat")
        scores[name]=list(raw)
    return {"schema":1,"icons":icons},{"schema":1,"format":"native-duration-pitch-pairs","scores":scores}


def write_theme(root,rom_path,*,png=True):
    from .hgss import _png_chunk
    with NdsRom(rom_path) as rom:
        if rom.game_code not in ("IPKE","IPGE"):
            raise FormatError("Optional UI theme currently supports US HeartGold/SoulSilver only")
        base,overlay=rom.overlay(112)
        theme,scores=checked_overlay_theme(overlay,base)
    (root/"ui").mkdir()
    paths={}
    for name,_,_,_,_,w,h,_ in UI_MAP:
        relative=f"ui/{name}.txt"
        rows=theme["icons"][name]
        # Theme TXT supports transparent pixels; keep original canonical rows.
        (root/relative).write_text("\n".join(rows[y*w:(y+1)*w] for y in range(h))+"\n",encoding="ascii",newline="\n")
        if png:
            # Exact four-shade preview, transparent where the local theme is.
            shades={".":(0,0,0,0),"0":(255,255,255,255),"1":(170,170,170,255),
                    "2":(85,85,85,255),"3":(0,0,0,255)}
            scan=b"".join(b"\0"+bytes(c for p in rows[y*w:(y+1)*w] for c in shades[p]) for y in range(h))
            header=struct.pack(">IIBBBBB",w,h,8,6,0,0,0)
            (root/relative).with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\n"+
                _png_chunk(b"IHDR",header)+_png_chunk(b"IDAT",zlib.compress(scan,9))+_png_chunk(b"IEND",b""))
        paths[name]=relative
    (root/"walker.theme.json").write_text(json.dumps(theme,separators=(",",":"))+"\n",encoding="ascii")
    (root/"native-sound-scores.json").write_text(json.dumps(scores,indent=2)+"\n",encoding="ascii")
    return paths


def extract_ui_theme(rom_path,out,*,png=True):
    out=Path(out)
    out.mkdir(exist_ok=False)
    try:
        paths=write_theme(out,rom_path,png=png)
        (out/"manifest.json").write_text(json.dumps({"schema":1,"ui":paths},indent=2)+"\n",encoding="ascii")
    except Exception:
        shutil.rmtree(out);raise
    return {"ui_icons":len(paths),"native_sound_scores":16}


def decode_firmware_assets(data):
    if len(data)!=FIRMWARE_SIZE:raise FormatError("Expected a 48 KiB Pokéwalker firmware image")
    assets={}
    for name,offset,w,h,p in FIRMWARE_ART:
        assets[name]=decode_raster(checked_slice(data,offset,w*h*p//8,name),w,h,p)
    periods=list(checked_slice(data,47946,42,"native timer counts"))
    return assets,periods


def extract_firmware(rom_path,out,*,png=True):
    with Path(rom_path).open("rb") as f:data=f.read(FIRMWARE_SIZE+1)
    if len(data)!=FIRMWARE_SIZE or hashlib.sha256(data).hexdigest()!=FIRMWARE_SHA256:
        raise FormatError("Unknown firmware revision; expected verified stock 48 KiB image")
    assets,periods=decode_firmware_assets(data)
    out=Path(out)
    out.mkdir(exist_ok=False)
    try:
    
        from .hgss import write_frame
        for name,_,w,h,_ in FIRMWARE_ART:
            write_frame(out/f"{name}.txt",bytes(int(p) for p in assets[name]),w,h,png)
        (out/"native-timer.json").write_text(json.dumps({"schema":1,"watch_clock_hz":32768,"compare_counts":periods,
          "rest_divisor":data[47988+83]},indent=2)+"\n",encoding="ascii")
    except Exception:
        shutil.rmtree(out);raise
    return {"firmware_graphics":6,"font_sheets":1,"native_timer_counts":42}
