"""CLI for a user-supplied ROM; never downloads or writes ROMs."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .formats import FormatError
from .hgss import extract, read_game


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract original HGSS walker artwork from your own local .nds file.")
    parser.add_argument("rom", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="new directory for an OpenWalker sprite pack")
    group.add_argument("--inspect", action="store_true", help="identify archive and lookup-table layout without writing")
    parser.add_argument("--no-png", action="store_true", help="skip optional PNG preview copies")
    args = parser.parse_args()
    try:
        if args.inspect:
            info, _, _, _, _ = read_game(args.rom)
        else:
            info = extract(args.rom, args.out, png=not args.no_png)
        print(json.dumps(info, indent=2))
        if args.out:
            print(f"Sprite pack: {args.out / 'manifest.json'}")
    except (FormatError, OSError) as e:
        parser.exit(1, f"Extraction failed: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
