"""CLI for a user-supplied ROM; never downloads or writes ROMs."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .formats import FormatError
from .hgss import extract, read_game
from .box_icons import read_box_icons
from .music import extract_music_only
from .zip_pack import extract_zip
from .ui_theme import extract_ui_theme, extract_firmware


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract original HGSS walker artwork from your own local .nds file.")
    parser.add_argument("rom", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="new directory for an OpenWalker sprite pack")
    group.add_argument("--zip", type=Path, help="new ZIP containing the OpenWalker pack")
    group.add_argument("--inspect", action="store_true", help="identify archive and lookup-table layout without writing")
    parser.add_argument("--no-png", action="store_true", help="skip optional PNG preview copies")
    parser.add_argument("--no-box-icons",action="store_true",help="extract the original walker-only pack")
    parser.add_argument("--music-renderer",type=Path,help="local DualRip-cli executable; export ready-to-use menu WAV")
    parser.add_argument("--music-only",action="store_true",help="render only the original menu music, into a new directory")
    parser.add_argument("--ui-icons",action="store_true",help="also extract native interface icon theme from verified US HGSS ROM")
    parser.add_argument("--ui-theme-only",action="store_true",help="extract only native UI theme and score data")
    parser.add_argument("--firmware-assets",action="store_true",help="extract resident graphics, font and timer metadata from known local firmware")
    args = parser.parse_args()
    output = args.out or args.zip
    if sum((args.music_only,args.ui_theme_only,args.firmware_assets))>1:parser.error("choose one standalone output mode")
    if (args.ui_theme_only or args.firmware_assets or args.ui_icons) and not output:parser.error("UI and firmware extraction require --out or --zip")
    if args.music_only and (not output or not args.music_renderer):parser.error("--music-only requires --out or --zip, and --music-renderer")
    if args.inspect and args.music_renderer:parser.error("--music-renderer requires --out")
    try:
        if args.inspect:
            info, _, _, _, _ = read_game(args.rom)
            info["box_icons"]=0 if args.no_box_icons else len(read_box_icons(args.rom))
        else:
            def extract_folder(folder):
                if args.firmware_assets:
                    return extract_firmware(args.rom,folder,png=not args.no_png)
                if args.ui_theme_only:
                    return extract_ui_theme(args.rom,folder,png=not args.no_png)
                if args.music_only:
                    return extract_music_only(args.rom,folder,args.music_renderer)
                return extract(args.rom,folder,png=not args.no_png,box_icons=not args.no_box_icons,music_renderer=args.music_renderer,ui_icons=args.ui_icons)
            info = extract_zip(output, extract_folder) if args.zip else extract_folder(output)
        print(json.dumps(info, indent=2))
        if args.zip:
            print(f"OpenWalker ZIP: {args.zip}")
        elif args.out:
            if args.firmware_assets:print(f"Native firmware assets: {args.out}")
            elif args.ui_theme_only:print(f"Walker theme: {args.out / 'walker.theme.json'}")
            elif args.music_only:print(f"Menu music: {args.out / 'pokewalker-menu.wav'}")
            else:print(f"Sprite pack: {args.out / 'manifest.json'}")
    except (FormatError, OSError, ValueError) as e:
        parser.exit(1, f"Extraction failed: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
