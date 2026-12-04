#!/usr/bin/env python3
"""Drive a running QPR2 build by hand: press buttons, look at the latest frames.

Start the game with a live input file and periodic frame dumps, for example on
Linux with no display:

    RECOMP_PAD_LIVE=$PWD/pad.txt RECOMP_FB_DUMP=$PWD/frames/f RECOMP_PB_REPORT_MS=3000 \\
        python3 tools/qpr2_run_posix.py --mode Benchmark --timeout-seconds 1500 &

then, from another shell:

    python3 tools/qpr2_drive.py press pad.txt start          # one press (150 ms)
    python3 tools/qpr2_drive.py press pad.txt a:400          # hold 400 ms
    python3 tools/qpr2_drive.py press pad.txt a:45000        # hold the throttle
    python3 tools/qpr2_drive.py sheet frames --count 4       # frames/latest.png

The same environment variables work on Windows with rebuild-and-run.ps1. A
press is held for at least one rendered frame only if its hold is longer than
a frame, so on a slow (software-rendered) run use holds of 400 ms or more.

Route to the Dunes1 countdown from the title screen, with a saved profile
(verified on Linux, November 14): start, a (profile), a (Single Race),
a (rider), a (ATV), a (Dunes: Lagoon), then let the preview run. Give each
screen time to appear before the next press.

Button names are the runtime's (src/usb/usb_gamepad.c): up down left right
start back lthumb rthumb a b x y black white lt rt, and lleft lright lup ldown
rleft rright rup rdown for a stick at full throw. Combine with +.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

BUTTONS = {"up", "down", "left", "right", "start", "back", "lthumb", "rthumb",
           "a", "b", "x", "y", "black", "white", "lt", "rt",
           "lleft", "lright", "lup", "ldown", "rleft", "rright", "rup", "rdown"}
SPEC = re.compile(r"^(?:p[1-4]-)?([a-z]+(?:\+[a-z]+)*)(?::(\d+))?$")


def check_spec(spec: str) -> str:
    """Reject a typo here rather than have the runtime ignore the line."""
    text = spec.strip().lower()
    match = SPEC.match(text)
    if not match or any(name not in BUTTONS for name in match.group(1).split("+")):
        raise argparse.ArgumentTypeError(
            f"{spec!r}: use <button>[+<button>...][:<hold ms>] with buttons from: "
            + " ".join(sorted(BUTTONS)))
    return text


def press(live_file: Path, specs: list[str]) -> None:
    # One complete line per press. The runtime reads only finished lines, so a
    # partial write can never be taken as a different button.
    with live_file.open("a", encoding="ascii") as stream:
        for spec in specs:
            stream.write(spec + "\n")
    print(f"queued {', '.join(specs)} in {live_file}")


def sheet(folder: Path, count: int, output: Path | None) -> Path | None:
    frames = sorted(folder.glob("*.bmp"))[-count:]
    if not frames:
        print(f"no .bmp frames in {folder} yet", file=sys.stderr)
        return None
    try:
        from PIL import Image
    except ImportError:
        print("Pillow is not installed; latest frames are:")
        for frame in frames:
            print(f"  {frame}")
        return None
    tiles = [Image.open(frame).convert("RGB").resize((320, 240)) for frame in frames]
    image = Image.new("RGB", (320 * len(tiles), 240))
    for index, tile in enumerate(tiles):
        image.paste(tile, (index * 320, 0))
    target = output or folder / "latest.png"
    image.save(target)
    print(f"{target}: {', '.join(frame.name for frame in frames)}")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    press_parser = commands.add_parser("press", help="append presses to the live input file")
    press_parser.add_argument("live_file", type=Path, help="the file named by RECOMP_PAD_LIVE")
    press_parser.add_argument("specs", nargs="+", type=check_spec)
    sheet_parser = commands.add_parser("sheet", help="tile the newest dumped frames into one PNG")
    sheet_parser.add_argument("folder", type=Path, help="the folder RECOMP_FB_DUMP writes into")
    sheet_parser.add_argument("--count", type=int, default=4)
    sheet_parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "press":
        press(args.live_file, args.specs)
        return 0
    return 0 if sheet(args.folder, max(1, args.count), args.output) else 1


if __name__ == "__main__":
    sys.exit(main())
