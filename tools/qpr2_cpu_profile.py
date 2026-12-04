#!/usr/bin/env python3
"""Sum the runtime's [CPU-SAMPLE-TOP] lines over a run: where each sampled
thread spent its time, by function.

Run the game with RECOMP_CPU_SAMPLE=1 (the fifo-executor and guest-main
threads), then:

    python tools/qpr2_cpu_profile.py logs/clean-v1-<run>/run.stderr.log
    python tools/qpr2_cpu_profile.py <log> --role fifo-executor --top 40 --skip 6

--skip drops the first N report windows (boot and menus) so a race-only
profile is not diluted. [CPU-SAMPLE-CALLER] lines (Windows) are summed too:
time in a library routine (a CRT memchr, a driver) by the title's function
that called it. Each window lists only its top 30 functions, so the
"other" row also holds functions that were outside a window's top 30.
"""
from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

HEADER = re.compile(r"^\[CPU-SAMPLE\] role=(\S+) ordinal=(\d+) samples=(\d+)")
TOP = re.compile(r"^\[CPU-SAMPLE-TOP\] role=(\S+) ordinal=(\d+) rank=\d+ pct=[\d.]+ samples=(\d+) func=(.+)$")
CALLER = re.compile(r"^\[CPU-SAMPLE-CALLER\] role=(\S+) ordinal=(\d+) rank=\d+ pct=[\d.]+ samples=(\d+) "
                    r"func=(\S+) caller=(.+)$")


def summarize(lines, role_filter=None, skip=0):
    windows = collections.Counter()
    totals = collections.Counter()
    funcs = collections.defaultdict(collections.Counter)
    callers = collections.defaultdict(collections.Counter)
    for line in lines:
        match = HEADER.match(line)
        if match:
            key = f"{match.group(1)}#{match.group(2)}"
            windows[key] += 1
            current = key if windows[key] > skip else None
            if current:
                totals[current] += int(match.group(3))
            continue
        match = TOP.match(line)
        if match:
            key = f"{match.group(1)}#{match.group(2)}"
            if windows[key] > skip:
                funcs[key][match.group(4).strip()] += int(match.group(3))
            continue
        match = CALLER.match(line)
        if match:
            key = f"{match.group(1)}#{match.group(2)}"
            if windows[key] > skip:
                callers[key][(match.group(4), match.group(5).strip())] += int(match.group(3))
    result = {}
    for key, total in totals.items():
        if role_filter and not key.startswith(role_filter + "#"):
            continue
        listed = sum(funcs[key].values())
        result[key] = {"samples": total, "windows": max(0, windows[key] - skip),
                       "functions": funcs[key].most_common(), "other": max(0, total - listed),
                       "callers": callers[key].most_common()}
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--role")
    parser.add_argument("--top", type=int, default=30)
    parser.add_argument("--skip", type=int, default=0, help="report windows to drop at the start")
    args = parser.parse_args(argv)
    lines = args.log.read_text(errors="replace").splitlines()
    result = summarize(lines, args.role, args.skip)
    if not result:
        print("no [CPU-SAMPLE] lines: run with RECOMP_CPU_SAMPLE=1", file=sys.stderr)
        return 1
    for key, data in sorted(result.items()):
        total = data["samples"] or 1
        print(f"{key}: {data['samples']} samples over {data['windows']} windows")
        for name, count in data["functions"][:args.top]:
            print(f"  {100.0 * count / total:5.1f}%  {count:8d}  {name}")
        print(f"  {100.0 * data['other'] / total:5.1f}%  {data['other']:8d}  (other)")
        if data["callers"]:
            print(f"  library time by caller:")
            for (name, caller), count in data["callers"][:args.top]:
                print(f"  {100.0 * count / total:5.1f}%  {count:8d}  {name}  <-  {caller}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
