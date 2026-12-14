# OpenWalker Extractor

A separate, offline tool for extracting walker-compatible artwork from a
**local, user-supplied HeartGold or SoulSilver Nintendo DS ROM**. The extractor
does not modify the ROM or save, download game assets, redistribute graphics,
or depend on OpenWalker at runtime. This repository ships code and synthetic
tests, not game art.

## Desktop application

Download the Windows portable ZIP or the Linux x86-64 **AnyLinux
AppImage** from [GitHub Releases](https://github.com/Coros74/Openwalker-Extractor/releases/latest).
Extract the Windows ZIP and launch `OpenWalker-Extractor.exe`, or launch
`OpenWalker-Extractor-x86_64.AppImage` directly on Linux. On Linux, make it executable
with your file manager or `chmod +x OpenWalker-Extractor-x86_64.AppImage`.
No Python installation or internet connection is needed.

The AnyLinux AppImage bundles a native Python/Tcl/Tk runtime and its
libraries using the pinned AnyLinux Sharun packaging tools. It is built
on Arch and regression-tested on Debian and Alpine Linux (musl), without
installing Tk on those test systems. It needs an x86-64 Linux desktop with
X11 or XWayland; no build can guarantee every historical kernel or
distribution. If mounting is unavailable, its runtime can extract and run.
A plain Linux glibc 2.35+ binary remains available as an optional fallback.

1. Click **Browse** and select your local HGSS `.nds` file.
2. Click **Extract** and choose an existing destination folder.
3. The app creates one `OpenWalker-sprites.zip` there. If that name already
   exists, it chooses `OpenWalker-sprites-2.zip`, and so on. Transfer that
   ZIP as-is to OpenWalker; there is no need to unzip it on Android.
   Select **Save a loose folder instead of ZIP** to inspect or edit the
   files. Firmware reference exports still use folders.

The GUI uses the same extractor as the CLI, including the same exact TXT
frames and optional-preview PNGs (enabled by default). Nothing is bundled
with the executable except the application and its runtime libraries.

### Run or build the GUI from source

With Python 3.10+ and Tk installed (`python3-tk` on Debian/Ubuntu):

```sh
python3 desktop.py
```

To build a standalone executable on the intended platform:

```sh
python3 -m pip install -r requirements-build.txt
python3 tools/package_desktop.py
```

The platform's binary plus applicable notices is in `package/`. CI also
runs the frozen app through its Browse/Extract callbacks with a synthetic
ROM, including a collision and error case. Windows and Linux builds are
separate; no 3DS/Android extractor is needed, because the output is
portable across OpenWalker's platforms.

## Command-line quick start

Requires Python **3.10+**, with no third-party packages. From a checkout:

```sh
python3 -m openwalker_extractor /path/to/HeartGold.nds --inspect
python3 -m openwalker_extractor /path/to/HeartGold.nds --zip OpenWalker-sprites.zip
python3 -m openwalker_extractor /path/to/HeartGold.nds --out extracted-hgss
```

Windows PowerShell:

```powershell
py -3 -m openwalker_extractor "C:\Games\HeartGold.nds" --inspect
py -3 -m openwalker_extractor "C:\Games\HeartGold.nds" --out "$env:USERPROFILE\Documents\extracted-hgss"
```

The output ZIP or directory must not already exist, and its parent directory must
exist. The extractor refuses to overwrite files and validates the relevant
inputs before generating the pack. `--inspect` reads archive/table metadata
without writing anything. Use `--no-png` if you only want the exact indexed
text frames and manifest. PC-box icon extraction is included by default;
uncheck **Include full-color PC box icons** in the GUI or pass
`--no-box-icons` in the CLI for the original walker-only output.

## Output

- `manifest.json`: OpenWalker [schema-1 sprite pack](https://github.com/Coros74/Openwalker/blob/main/docs/session-format.md),
  with National Pokédex species IDs 1–493, female variant selectors when
  different, available form selectors, and separate large/small/optional box frame pairs.
- `large/NNN-0.txt`, `large/NNN-1.txt`: 64×48 frames.
- `small/NNN-0.txt`, `small/NNN-1.txt`: 32×24 frames.
- `box/NNN-0.rgba`, `box/NNN-1.rgba`: optional 32×32 full-color RGBA8
  PC-box icon frames for the host picker. Each line is 32 RRGGBBAA pixels.
  536 distinct native icon pairs cover all 493 selectable base species and
  43 native alternate forms; gender/shiny do not change native box icons.
  Egg/nonselectable and battle-only graphics are not included.
- `routes/background-1.txt` … `background-8.txt`: eight shared 32×24 stock
  route backgrounds; multiple courses intentionally use the same background.
- PNG copies of all frames for easy viewing. The four indexed shades map to
  grayscale values 255, 170, 85 and 0. Box PNGs preserve color and alpha.
  TXT and RGBA are canonical manifest formats imported without Pillow.
- `route-backgrounds.json`: background ID to relative file path. Pick the
  background using the route JSON's `background_id`. On supported English US
  HGSS ROMs, this manifest also includes all 27 original course descriptions,
  keyed by the course ID (not background ID). Other ROM layouts safely omit
  this optional text. No original descriptions are bundled.
- `extraction-info.json`: game code, archive counts and detected table
  offsets for troubleshooting. It never contains a ROM or a local source path.

The numbered filenames are **archive member IDs**, not necessarily species
IDs. Use the manifest for species/form/gender mapping; for example, it knows
that a female Venusaur and a male Venusaur have different large member IDs.
Do not publish or commit the generated pack. Store output outside the
repository (the example above does so).

## Use with OpenWalker

Run the existing host importer from an OpenWalker checkout. With the
extracted pack, a local companion JSON, and a selected route:

```sh
python3 tools/build_session.py \
  --route content/hgss/routes/00-refreshing-field.json \
  --companion /path/to/companion.json \
  --sprite-pack /path/to/extracted-hgss/manifest.json \
  --route-sprite /path/to/extracted-hgss/routes/background-1.txt \
  --out walk-session.json
```

For a test walk with no companion, substitute `--empty` for the companion
argument. The host selects the three encounter candidates and embeds only
the relevant walker frames in the session; box icons stay on the host.
Existing sprite packs without the optional box field remain valid. OpenWalker need not know about the ROM
file or the complete sprite database. This is **not** yet a save picker or a
communication tool; existing active walker profiles are not replaced.

## What the extractor reads

The DS selection UI at `a/1/5/1` is not the artwork transmitted to the
handheld. The original transfer code in ARM9 overlay 112 reads:

| Resource | Layout |
| --- | --- |
| `a/2/5/6` | 664 LZ10-compressed members, two large frames of 768 bytes each |
| `a/2/4/8` | Small icons, two 192-byte frames per used member |
| ARM9 overlay 112 | Gender lookup table and route image pointer table |

The reader traverses the ROM's NitroFS FNT/FAT, parses the NARC allocation
blocks and expands the relevant LZ10 streams. If overlay 112 is BLZ-compressed,
it is expanded read-only. Rather than hardcoding the original graphic data
or the full gender table, it finds and validates the table shape and route
pointer layout in the provided overlay. The numeric special-form ranges
follow the original selection routine. A walker image is decoded in pages of
eight rows; each column's two bytes represent the significant and
less-significant shade planes, with the least significant bit of each byte
at the top. Both frames are exported without resizing or inventing colors.

The optional native PC-box artwork comes from ordinary icon archive
`a/0/2/0` (same stock US HeartGold/SoulSilver archive SHA-1), not the
walker small-icon archive. The archive has 551 members: member 0 is NCLR
4-bit palette data (the game uses three 16-color banks for these icons),
members 1–6 are cell/animation UI resources, species use member ID + 7,
and verified native alternate-form indices are selected as in the
game's icon routine. The two frames are tiled 32×32 cells within one
32×64 NCGR, using low nibble first; tile 0 and tile 16 begin the two
frames. The selected palette bank is per native species/form, index zero
is transparent, RGB555 expands to RGB888 without grayscale conversion.
The extractor reads the actual palette and pixel data only from the
provided ROM, checks the full layout and refuses incompatible archives.
Numeric palette-bank assignments are factual metadata, not color/art data.

Research references (format/lookup behavior, not copied artwork or code):

- [pret HGSS overlay 112](https://github.com/pret/pokeheartgold/blob/1d3ed07c1eb41af5943ac525e734a7217600e243/asm/overlay_112.s):
  transfer routines, large-sprite selector, female member table and route pointer table.
- [pret icon selector](https://github.com/pret/pokeheartgold/blob/1d3ed07c1eb41af5943ac525e734a7217600e243/src/pokemon_icon_idx.c):
  small-form, native box member and palette-bank index rules.
- [HGSS US NitroFS file map](https://github.com/pret/pokeheartgold/blob/1d3ed07c1eb41af5943ac525e734a7217600e243/heartgold.us/filesystem.csv) and
  [icon archive build/cell metadata](https://github.com/pret/pokeheartgold/tree/1d3ed07c1eb41af5943ac525e734a7217600e243/files/poketool/icongra/poke_icon):
  archive path, 4-bit palette, 32×64 character resources and two 32×32 cells.
  Only layout metadata is used as reference, no original artwork is bundled.
- [Dmitry.GR's hardware research](https://dmitry.gr/?proj=28.+pokewalker&r=05.Projects):
  original display dimensions, bitplane and EEPROM image layout.
- [S-len's Pokewalker-Scripts](https://github.com/S-len/Pokewalker-Scripts):
  independently identifies the large archive and LZ10 format.
- [HGSS file map](https://ds-pokemon-hacking.github.io/docs/generation-iv/resources/hgss-file_structure/):
  DS UI and small-icon archive locations.
- [GBATEK](https://problemkaputt.de/gbatek.htm): Nintendo DS filesystem and compression formats.

## Limitations and tests

Initial target is standard HGSS ROMs matching the verified US overlay table
layout (the code checks the layout instead of trusting a region-specific RAM
address alone). Other regional or modified builds may work when they share
that structure; they are not asserted compatible. Unknown layouts and
invalid lengths fail explicitly. No shiny-specific original walker member
is assumed, and procedurally generated Spinda spots are not yet reproduced.
The pack includes the base artwork for Spinda. Pokémon name images, UI
graphics, item data, sound and save data are outside this milestone.

The tests generate a **fictional ROM** and exercise malformed inputs,
compression, exact pixel order, separate animation frames, gender/form
selectors, PNG export and complete CLI output. CI also exercises OpenWalker's
real host importer with the fictional pack. No original game ROM is stored
in CI or shipped. Extraction has been tested successfully against user-owned copies of both HeartGold and SoulSilver. The Windows GUI and AnyLinux AppImage were also verified by the owner. The packaged desktop GUI is built and separately smoke-tested with synthetic data.

```sh
python3 -m unittest discover -s tests -v
```

### AnyLinux AppImage build

The separate `.github/workflows/appimage.yml` workflow builds in a disposable
Arch Linux container, verifies the SHA-256 of the pinned `quick-sharun.sh`,
bundles the system Python installation and explicit Tk/Tcl dependencies,
and tests the staged and final AppImage through the actual GUI callbacks.
`tools/build_appimage.sh` is the build script; it installs files into
`/usr` inside the disposable container and should not be run on your
personal host. CI uploads the AppImage and SHA-256 checksum. Separate
glibc and musl container jobs exercise the exact same artifact with a
synthetic ROM. No original ROM data or extracted sprites are packaged.

The optional PC box path is verified on generated synthetic Nitro resources,
including tile order, frame offsets, palette bank mapping, transparent pixels,
and import/session isolation. Real-ROM verification of this new option is
still pending; the existing walker-only extraction is unchanged.

## Optional original HGSS Pokéwalker menu music

The DS host menu plays SSEQ `SEQ_GS_PHC` (1175), confirmed by the
[original menu overlay](https://github.com/pret/pokeheartgold/blob/1d3ed07c1eb41af5943ac525e734a7217600e243/asm/overlay_112.s)
and [sequence constants](https://github.com/pret/pokeheartgold/blob/1d3ed07c1eb41af5943ac525e734a7217600e243/include/constants/sndseq.h).
The music is separate from the handheld's beeps. It is sequenced music, not
a ready-made audio file.

Use the optional [DualRip CLI v2.3.3](https://github.com/TetraSsky/DualRip/releases/tag/v2.3.3)
obtained separately from its own project (Windows: DualRip-cli.exe; Linux: DualRip-cli-linux). This renderer is **not** bundled
or downloaded by the Extractor. In the graphical Extractor, tick
**Include original menu music** and select the installed `DualRip-cli`
executable (`.exe` on Windows). Then select the ROM and extract as normal.
The Extractor verifies the supplied ROM's sound archive and sequence name,
renders only this track locally, and writes `music/pokewalker-menu.wav`
inside the new pack. The temporary SDAT and renderer outputs are removed.
The original ROM and previously extracted packs remain unchanged.

The equivalent command-line option is:

```sh
python3 -m openwalker_extractor /path/to/HeartGold.nds --out new-pack --music-renderer /path/to/DualRip-cli
```

Already have the sprites? Export only the music into a new directory:

```sh
python3 -m openwalker_extractor /path/to/HeartGold.nds --music-only --out new-music --music-renderer /path/to/DualRip-cli
```

The result is `new-music/pokewalker-menu.wav`, directly accepted by the
[OpenWalker host music importer](https://github.com/Coros74/Openwalker/blob/main/docs/menu-music.md).
It is stereo/mono PCM16 at 32768 Hz with original forward loop points in the
WAV `smpl` chunk, **no separate manual conversion required**. The user
installs or builds the trusted optional renderer once; without it normal
sprite extraction is unchanged. An invalid archive, renderer failure, or
missing loop leaves no partially published pack. Neither the renderer nor
copyrighted audio is shipped in Extractor packages.

The published DualRip v2.3.3 source revision
[320600e1502bf335174c1ab8457e6d84cffb4551](https://github.com/TetraSsky/DualRip/tree/320600e1502bf335174c1ab8457e6d84cffb4551)
and the newer 3.0.0 source revision both rendered the original artificial
fixture into byte-identical PCM WAV files. CI pins the 3.0.0 source revision
[258ea6346ec6fa3a7005b7dd091f595abf258a57](https://github.com/TetraSsky/DualRip/tree/258ea6346ec6fa3a7005b7dd091f595abf258a57)
(MIT; its credits identify the upstream FeOS/NCSF engine). CI uses the actual
pinned source only as a test executable, renders an artificial original
PSG sequence in a synthetic SDAT/ROM, checks nonzero audio and the loop
markers, and feeds the final WAV to the actual OpenWalker host importer.
Real HGSS ROM rendering and the future picker playback remain to be
verified. Do not publish a user's extracted soundtrack.

## Optional native walker interface theme and firmware assets

In addition to creature graphics and routes, US HeartGold/SoulSilver's
overlay 112 contains the native interface graphics and the 16 sound
sequences that the DS sends to the walker's EEPROM. This is verified by
the game's asset transfer routine (function `ov112_021E7DFC`, including
the sound-directory builder `ov112_021F0D48`) and the
[firmware's EEPROM resource layout](https://github.com/lumirth/pw/blob/6dc7bc09950078fa3fe0dffa4dae34e9549a99da/include/resources.h).
No physical walker or firmware dump is necessary for these assets.

Select **Include original walker UI icons (US HGSS)** when extracting, or:

```sh
python3 -m openwalker_extractor /path/to/HeartGold.nds --ui-icons --out new-pack
python3 -m openwalker_extractor /path/to/HeartGold.nds --ui-theme-only --out new-theme
```

Use an updated OpenWalker build that supports the new full-size menu slots before importing the new theme.
This exports 107 verified named icon slots, including full-size main-menu titles, arrows, selection cursor, numeric glyphs and Watts symbols, Trainer Card labels/icons, Settings labels and contrast sample, full-size battle controls, hit and critical impacts, catch cloud and stars, minigame messages and inventory detail art, seven home speech bubbles and the peer musical note, with editable
TXT/PNG files in `ui/`, an optional `ui` manifest section, and a ready-to-use
`walker.theme.json` for OpenWalker. Icons are fitted to its current slot sizes
when required; unmapped slots use OpenWalker's original defaults. Other
regions or changed overlay pointers are rejected rather than guessing:
uncheck the optional mode to extract the original regular sprite pack.
`native-sound-scores.json` contains the 16 original duration/pitch sequences
for the native sound theme player in current OpenWalker builds. Select this
file directly via Android Settings gear → Import sound effects (native-sound-scores.json), copy it beside
the 3DS walker profile, or pass it to desktop OpenWalker with
`--sound-theme FILE`. No additional conversion or firmware dump is required.
These are raw score records synthesized by OpenWalker, not ordinary audio
files. See the [sound theme guide](https://github.com/Coros74/Openwalker/blob/main/docs/sound-theme.md).
The independent local icon theme contains only mapped visuals.

The optional separate mode for a **lawfully obtained local original
Pokéwalker firmware image** supports the verified 48 KiB revision documented
by [lumirth/pw](https://github.com/lumirth/pw/blob/6dc7bc09950078fa3fe0dffa4dae34e9549a99da/config/artwork.json).
Select the firmware `.bin` in the GUI, or run:

```sh
python3 -m openwalker_extractor /path/to/walker-firmware.bin --firmware-assets --out native-assets
```

This verifies the known firmware SHA-256, extracts six resident images and
font sheet to editable TXT/PNG, and exports the native timer compare counts
for future sound synthesis. The resident startup/connect graphics and font
are distinct from the sent EEPROM menu graphics; not all have equivalents
in OpenWalker's current renderer. This output is authoring/reference data,
not automatically applied as a theme. No hardware dumping, flashing or
firmware acquisition is provided. Unknown firmware is refused.

These additional paths are tested on artificial generated image bitplanes,
score records and a synthetic overlay/ROM; the exact real HGSS ROM and
firmware input tests remain to be performed by the user. No proprietary
graphics, soundtrack, firmware or data are distributed by the extractor.
