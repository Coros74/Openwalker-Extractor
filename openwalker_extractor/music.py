"""Optional local HGSS menu music render via a user-selected DualRip CLI.

The ROM is opened read-only, and only its sound archive is passed to the
local renderer in a private temporary directory. No game audio is bundled.
"""
from pathlib import Path
import os
import sys
import shutil
import struct
import subprocess
import tempfile

from .formats import FormatError, NdsRom, u16, u32

MUSIC_PATH="data/sound/gs_sound_data.sdat"
SEQUENCE_ID=1175
SEQUENCE_NAME=b"SEQ_GS_PHC"
WAV_NAME="pokewalker-menu.wav"
MAX_WAV=64*1024*1024


def verify_menu_sequence(data):
    """Resolve exact known HGSS sequence index/name from the supplied SDAT."""
    if (len(data)<64 or data[:4]!=b"SDAT" or u16(data,6)!=0x100 or u32(data,8)!=len(data)
            or u16(data,12)!=64):
        raise FormatError("Unexpected HGSS sound archive header")
    symbols=u32(data,16)
    if not 64<=symbols<=len(data)-40 or data[symbols:symbols+4]!=b"SYMB":
        raise FormatError("HGSS sound archive has no verified sequence symbol table")
    size=u32(data,symbols+4)
    if size<40 or symbols+size>len(data):raise FormatError("Invalid HGSS sound symbols")
    table=data[symbols:symbols+size]
    offset=u32(table,8)
    if not 40<=offset<=len(table)-4:raise FormatError("Invalid sequence symbol offset")
    count=u32(table,offset)
    if not SEQUENCE_ID<count<=65536 or offset+4+count*4>len(table):
        raise FormatError("Invalid HGSS sequence count")
    name=u32(table,offset+4+SEQUENCE_ID*4)
    if name<40 or name+len(SEQUENCE_NAME)+1>len(table) or table[name:name+len(SEQUENCE_NAME)+1]!=SEQUENCE_NAME+b"\0":
        raise FormatError("Sequence 1175 is not the expected HGSS Pokéwalker menu music")
    return data


def read_rendered_wave(path):
    """Accept exactly nonempty mono/stereo PCM16 WAV with a forward loop."""
    if path.is_symlink() or not path.is_file():raise FormatError("Renderer did not produce the expected WAV")
    with path.open("rb") as f:data=f.read(MAX_WAV+1)
    if len(data)>MAX_WAV or len(data)<12 or data[:4]!=b"RIFF" or data[8:12]!=b"WAVE" or u32(data,4)+8!=len(data):
        raise FormatError("Invalid rendered PCM WAV")
    pos=12;fmt=None;sample_bytes=None;loop=None
    while pos<len(data):
        if pos+8>len(data):raise FormatError("Truncated WAV chunk")
        tag=data[pos:pos+4];size=u32(data,pos+4);start=pos+8;end=start+size
        pos=end+(size&1)
        if pos>len(data):raise FormatError("Truncated WAV payload")
        if tag==b"fmt ":
            if size<16 or fmt is not None:raise FormatError("Invalid rendered WAV format")
            fmt=struct.unpack_from("<HHIIHH",data,start)
        elif tag==b"data":
            if sample_bytes is not None:raise FormatError("Duplicate WAV data")
            sample_bytes=size
        elif tag==b"smpl":
            if size<60 or u32(data,start+28)!=1:raise FormatError("Invalid rendered WAV loop")
            _,kind,begin,last,fraction,_=struct.unpack_from("<6I",data,start+36)
            if kind!=0 or fraction:raise FormatError("Expected a forward PCM loop")
            loop=(begin,last+1)
    if fmt is None or sample_bytes is None or loop is None:
        raise FormatError("Rendered music is missing PCM samples or original loop points")
    tag,channels,rate,byte_rate,align,bits=fmt
    if (tag!=1 or channels not in (1,2) or rate!=32768 or bits!=16 or align!=2*channels
            or byte_rate!=rate*align or sample_bytes%align or not 0<sample_bytes<=MAX_WAV):
        raise FormatError("Rendered output is not the requested 32768 Hz PCM16 WAV")
    frames=sample_bytes//align
    if not 0<=loop[0]<loop[1]<=frames:
        raise FormatError("Rendered music loop is outside audio samples")
    return data,{"sample_rate":rate,"channels":channels,"sample_frames":frames,
                 "loop_start":loop[0],"loop_end":loop[1]}


def renderer_environment():
    env=os.environ.copy()
    if getattr(sys,"frozen",False) and os.name!="nt":
        original=env.pop("LD_LIBRARY_PATH_ORIG",None)
        if original is None:env.pop("LD_LIBRARY_PATH",None)
        else:env["LD_LIBRARY_PATH"]=original
    if env.pop("OPENWALKER_APPIMAGE",None):
        appdir=env.pop("APPDIR","")
        for key in list(env):
            if key in ("LD_PRELOAD","LD_LIBRARY_PATH","LD_AUDIT","PYTHONHOME","PYTHONPATH",
                       "TCL_LIBRARY","TK_LIBRARY","FONTCONFIG_PATH","FONTCONFIG_FILE","APPIMAGE") or key.startswith(
                           ("SHARUN_","ANYLINUX_","CROSS_LIBC_")):
                env.pop(key,None)
        if appdir:
            env["PATH"]=os.pathsep.join(path for path in env.get("PATH","").split(os.pathsep)
                                         if path!=appdir and not path.startswith(appdir.rstrip("/")+"/"))
    return env


def render_menu_music(rom_path,output,renderer):
    """Render own-ROM SSEQ to directly importable WAV. No shell/downloads."""
    renderer=Path(renderer).expanduser().resolve()
    if not renderer.is_file():raise FormatError("Choose an installed DualRip-cli executable")
    output=Path(output)
    if output.exists() or output.is_symlink():raise FormatError("Music destination already exists")
    with NdsRom(rom_path) as rom:
        sdat=verify_menu_sequence(rom.file_at(MUSIC_PATH))
    with tempfile.TemporaryDirectory(prefix="openwalker-music-") as directory:
        root=Path(directory)
        archive=root/"menu.sdat"
        archive.write_bytes(sdat)
        rendered=root/"rendered"
        try:
            p=subprocess.run([str(renderer),"--file",str(archive),"--sequence",str(SEQUENCE_ID),
                              "--rate","32768","--out",str(rendered)],cwd=root,
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              timeout=180,check=False,env=renderer_environment(),
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
        except subprocess.TimeoutExpired as e:
            raise FormatError("Menu music renderer timed out; no WAV was installed") from e
        if p.returncode:
            raise FormatError(f"DualRip music renderer exited with code {p.returncode}")
        folder=rendered/"SSEQ"
        if folder.is_symlink():raise FormatError("Unexpected rendered output directory")
        paths=list(folder.glob("*.wav"))
        expected=folder/f"{SEQUENCE_ID}_{SEQUENCE_NAME.decode('ascii')}.wav"
        if paths!=[expected]:
            raise FormatError("Expected exactly one rendered HGSS menu track")
        data,info=read_rendered_wave(expected)
        # Only the validated WAV is published; the SDAT and all renderer
        # staging files are removed with the private temporary directory.
        with output.open("xb") as f:
            f.write(data)
        if output.read_bytes()!=data:
            output.unlink(missing_ok=True)
            raise FormatError("Rendered WAV read-back differs")
    return info


def extract_music_only(rom_path,directory,renderer):
    directory=Path(directory).expanduser()
    directory.mkdir(mode=0o700,exist_ok=False)
    try:
        return render_menu_music(rom_path,directory/WAV_NAME,renderer)
    except Exception:
        shutil.rmtree(directory)
        raise
