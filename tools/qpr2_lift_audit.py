#!/usr/bin/env python3
"""Count instructions the lift turned into comments (Phase 0, X1 input).

The QPR2 runtime's lifter (XboxRecomp v0.17.0 plus the fork's changes) still
emits some instructions as a bare C comment, which the compiler reads as
nothing: the guest instruction vanishes and execution carries on with stale
registers. Upstream v0.18.0 (commit 27ce783) lifts the xmm forms of pand,
pandn, por, pxor, pcmpgtd and movq, and routes the remaining comment-only
fallbacks through RECOMP_UNIMPL so they are counted at run time. Whether that
matters for QPR2 depends on whether the title's code contains those forms,
and only the user's own lift output can say.

    python3 tools/qpr2_lift_audit.py src/recomp/gen            # summary
    python3 tools/qpr2_lift_audit.py src/recomp/gen --sites 20 # + 20 sites

Reads the generated C (local, never packaged) and prints counts by mnemonic
and kind, plus optionally the first sites as (file, line, function). It prints
no instruction operands or code, so the summary can be shared. Exit status is
0 whatever it finds (it is a survey, not a gate), 2 if there is nothing to read.

Kinds:
  simd_integer   xmm/mm integer ops the fork lifter drops ("(MMX/SIMD integer)")
  dropped        any other comment-only instruction line
  benign         lines that change no state the model keeps (nop, fwait, int3,
                 and "no adc/sbb in this function consumes CF" flag-only ops)
  unimplemented  RECOMP_UNIMPL sites (counted and reported at run time already)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

COMMENT_ONLY = re.compile(r'^\s*/\*\s*([a-z][a-z0-9]*)\b(.*?)\*/\s*$')
UNIMPL = re.compile(r'RECOMP_UNIMPL\(\s*"([a-z][a-z0-9]*)')
FUNCTION = re.compile(r'^(?:static\s+)?void\s+(sub_[0-9A-F]{8})\s*\(')
BENIGN_HEAD = {"nop", "wait", "int3"}
# Words that open an explanatory comment rather than a dropped instruction.
PROSE = {"the", "a", "an", "this", "that", "it", "if", "when", "see", "note", "todo", "fallthrough",
         "fall", "case", "label", "block", "entry", "return", "call", "jump", "goto", "end",
         "loop", "switch", "manual", "generated", "guest", "va", "and", "or", "for", "with"}


def classify(mnemonic: str, rest: str) -> str | None:
    if mnemonic in PROSE:
        return None
    if "(MMX/SIMD integer)" in rest:
        return "simd_integer"
    if mnemonic in BENIGN_HEAD or "no adc/sbb in this function consumes CF" in rest:
        return "benign"
    return "dropped"


def audit(gen: Path, sites: int = 0) -> dict:
    files = sorted(gen.glob("*.c"))
    if not files:
        raise ValueError(f"no generated C files in {gen}")
    counts: dict[str, dict[str, int]] = {}
    unimplemented: dict[str, int] = {}
    found: list[dict] = []
    functions_hit: set[str] = set()
    for path in files:
        function = None
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for number, line in enumerate(stream, 1):
                fm = FUNCTION.match(line)
                if fm:
                    function = fm.group(1)
                for um in UNIMPL.finditer(line):
                    unimplemented[um.group(1)] = unimplemented.get(um.group(1), 0) + 1
                cm = COMMENT_ONLY.match(line)
                if not cm:
                    continue
                kind = classify(cm.group(1), cm.group(2))
                if kind is None:
                    continue
                bucket = counts.setdefault(kind, {})
                bucket[cm.group(1)] = bucket.get(cm.group(1), 0) + 1
                if kind != "benign":
                    if function:
                        functions_hit.add(function)
                    if len(found) < sites:
                        found.append({"file": path.name, "line": number, "function": function,
                                      "kind": kind, "mnemonic": cm.group(1)})
    totals = {kind: sum(v.values()) for kind, v in counts.items()}
    out = {"files": len(files), "totals": totals, "by_kind": counts,
           "functions_with_drops": len(functions_hit), "unimplemented": unimplemented}
    if sites:
        out["sites"] = found
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("gen", type=Path, help="generated C directory (src/recomp/gen)")
    parser.add_argument("--sites", type=int, default=0, help="also list the first N non-benign sites")
    args = parser.parse_args(argv)
    try:
        out = audit(args.gen, args.sites)
    except (OSError, ValueError) as exc:
        print(f"qpr2_lift_audit: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
