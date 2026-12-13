"""Optional menu soundtrack pipeline, using only an original artificial sequence."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from openwalker_extractor.formats import FormatError
from openwalker_extractor.music import (verify_menu_sequence, extract_music_only,
    read_rendered_wave, WAV_NAME)
from openwalker_extractor.hgss import extract
from music_fixture import synthetic_sdat
from test_extractor import fake_rom


def chunk(tag,body):return tag+struct.pack("<I",len(body))+body+(b"\0" if len(body)&1 else b"")


def fake_wav():
    fmt=struct.pack("<HHIIHH",1,2,32768,131072,4,16)
    samples=struct.pack("<128h",*range(128))
    smpl=struct.pack("<15I",0,0,30517,60,0,0,0,1,0,0,0,8,47,0,0)
    return chunk(b"RIFF",b"WAVE"+chunk(b"fmt ",fmt)+chunk(b"data",samples)+chunk(b"smpl",smpl))


class MenuMusic(unittest.TestCase):
    def test_checked_symbol_and_wave(self):
        sdat=synthetic_sdat()
        self.assertEqual(verify_menu_sequence(sdat),sdat)
        for wrong in (sdat[:-1],synthetic_sdat(b"NOT_THE_MENU"),bytes(64)):
            with self.assertRaises(FormatError):verify_menu_sequence(wrong)
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"sound.wav";p.write_bytes(fake_wav())
            raw,info=read_rendered_wave(p)
            self.assertEqual(info["loop_start"],8)
            self.assertEqual(info["loop_end"],48)
            self.assertEqual(raw,fake_wav())
            p.write_bytes(raw[:-1])
            with self.assertRaises(FormatError):read_rendered_wave(p)

    def test_exact_command_and_pack_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            rom=p/"fictional.nds";fake_rom(rom,music_sdat=synthetic_sdat())
            original=hashlib.sha256(rom.read_bytes()).digest()
            renderer=p/"DualRip-cli";renderer.write_bytes(b"test")
            def render(args,**kwargs):
                self.assertEqual(args[0],str(renderer.resolve()))
                self.assertEqual(args[3:7],["--sequence","1175","--rate","32768"])
                self.assertEqual(Path(args[2]).read_bytes(),synthetic_sdat())
                self.assertEqual(args[7],"--out")
                d=Path(args[8])/"SSEQ";d.mkdir(parents=True)
                (d/"1175_SEQ_GS_PHC.wav").write_bytes(fake_wav())
                self.assertFalse(kwargs["check"])
                return subprocess.CompletedProcess(args,0)
            with patch("openwalker_extractor.music.subprocess.run",side_effect=render):
                pack=p/"pack"
                info=extract(rom,pack,png=False,music_renderer=renderer)
                self.assertEqual(info["menu_music"]["loop_start"],8)
                self.assertEqual((pack/"music"/WAV_NAME).read_bytes(),fake_wav())
                self.assertFalse(any(f.suffix==".sdat" for f in pack.rglob("*")))
                standalone=p/"music"
                info=extract_music_only(rom,standalone,renderer)
                self.assertEqual((standalone/WAV_NAME).read_bytes(),fake_wav())
                with self.assertRaises(OSError):extract_music_only(rom,standalone,renderer)
            self.assertEqual(hashlib.sha256(rom.read_bytes()).digest(),original)
            with patch("openwalker_extractor.music.subprocess.run",return_value=subprocess.CompletedProcess([],9)):
                with self.assertRaisesRegex(FormatError,"code 9"):
                    extract_music_only(rom,p/"failed",renderer)
                self.assertFalse((p/"failed").exists())

    def test_real_renderer_and_importer(self):
        renderer=os.environ.get("DUALRIP_EXE")
        core=os.environ.get("OPENWALKER_ROOT")
        if not renderer or not core:self.skipTest("real pinned renderer and host importer required")
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            rom=p/"fictional.nds";fake_rom(rom,music_sdat=synthetic_sdat())
            original=rom.read_bytes()
            out=p/"exported"
            subprocess.run([sys.executable,"-m","openwalker_extractor",str(rom),"--music-only",
                            "--music-renderer",renderer,"--out",str(out)],check=True,capture_output=True)
            wav=out/WAV_NAME
            data,info=read_rendered_wave(wav)
            self.assertGreater(info["sample_frames"],100)
            self.assertGreater(info["loop_end"],info["loop_start"])
            # The actual sequencer generated nonzero sound, not a header stub.
            start=data.index(b"data")+8
            size=struct.unpack_from("<I",data,start-4)[0]
            self.assertTrue(any(data[start:start+size]))
            dst=p/"imported"
            proc=subprocess.run([sys.executable,str(Path(core)/"tools/menu_music.py"),"import",
                                 str(wav),"--out",str(dst)],check=True,capture_output=True,text=True)
            m=json.loads(proc.stdout)
            self.assertEqual(m["media"]["loop"],[info["loop_start"],info["loop_end"]])
            self.assertEqual((dst/"track.wav").read_bytes(),data)
            self.assertEqual(rom.read_bytes(),original)


if __name__=="__main__":unittest.main()
