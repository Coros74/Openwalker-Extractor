"""CLI for a user-supplied ROM; never downloads or writes ROMs."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .formats import FormatError
from .hgss import extract, read_game
from .box_icons import read_box_icons
from .music import extract_music_only
from .ui_theme import extract_ui_theme, extract_firmware


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract original HGSS walker artwork from your own local .nds file.")
    parser.add_argument("rom", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="new directory for an OpenWalker sprite pack")
    group.add_argument("--inspect", action="store_true", help="identify archive and lookup-table layout without writing")
    parser.add_argument("--no-png", action="store_true", help="skip optional PNG preview copies")
    parser.add_argument("--no-box-icons",action="store_true",help="extract the original walker-only pack")
    parser.add_argument("--music-renderer",type=Path,help="local DualRip-cli executable; export ready-to-use menu WAV")
    parser.add_argument("--music-only",action="store_true",help="render only the original menu music, into a new directory")
    parser.add_argument("--ui-icons",action="store_true",help="also extract native interface icon theme from verified US HGSS ROM")
    parser.add_argument("--ui-theme-only",action="store_true",help="extract only native UI theme and score data")
    parser.add_argument("--firmware-assets",action="store_true",help="extract resident graphics, font and timer metadata from known local firmware")
    args = parser.parse_args()
    if sum((args.music_only,args.ui_theme_only,args.firmware_assets))>1:parser.error("choose one standalone output mode")
    if (args.ui_theme_only or args.firmware_assets or args.ui_icons) and not args.out:parser.error("UI and firmware extraction require --out")
    if args.music_only and (not args.out or not args.music_renderer):parser.error("--music-only requires --out and --music-renderer")
    if args.inspect and args.music_renderer:parser.error("--music-renderer requires --out")
    try:
        if args.inspect:
            info, _, _, _, _ = read_game(args.rom)
            info["box_icons"]=0 if args.no_box_icons else len(read_box_icons(args.rom))
        elif args.firmware_assets:
            info=extract_firmware(args.rom,args.out,png=not args.no_png)
        elif args.ui_theme_only:
            info=extract_ui_theme(args.rom,args.out,png=not args.no_png)
        elif args.music_only:
            info = extract_music_only(args.rom,args.out,args.music_renderer)
        else:
            info = extract(args.rom, args.out, png=not args.no_png,box_icons=not args.no_box_icons,music_renderer=args.music_renderer,ui_icons=args.ui_icons)
        print(json.dumps(info, indent=2))
        if args.out:
            if args.firmware_assets:print(f"Native firmware assets: {args.out}")
            elif args.ui_theme_only:print(f"Walker theme: {args.out / 'walker.theme.json'}")
            elif args.music_only:print(f"Menu music: {args.out / 'pokewalker-menu.wav'}")
            else:print(f"Sprite pack: {args.out / 'manifest.json'}")
    except (FormatError, OSError) as e:
        parser.exit(1, f"Extraction failed: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
