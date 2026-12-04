"""Recompile QPR2's audio DSP program from a captured state.

A run records the MCPX DSP state (RECOMP_APU_DSP_CAPTURE, set by
rebuild-and-run.ps1: logs/<run>/dsp-capture-*.bin). This takes the newest
capture, keeps a copy in analysis/dsp-capture.bin, and lifts the GP program
DirectSound boots, plus the image with DirectSound's crosstalk module
installed, and the EP program with its stereo-mix overlay, to
src/generated/qpr2_dsp_programs.c with tools/dsp56k. Both
the capture and the generated C are the title's code: analysis/ and
src/generated/ are not published. Without a capture nothing is written and
the build uses src/qpr2_dsp_none.c (the GP stays a pass-through).
"""
import glob
import hashlib
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, 'third_party', 'xboxrecomp', 'tools')
KEPT = os.path.join(ROOT, 'analysis', 'dsp-capture.bin')
OUT = os.path.join(ROOT, 'src', 'generated', 'qpr2_dsp_programs.c')
STAMP = OUT + '.stamp'
# The GP kernel's command bit 0 copies 0x75 words from scratch 0x818 into
# P:0x171, the per-frame effect hook (DirectSound's crosstalk module).
GP_LOADS = ['0x171:0x818:0x75']
# The EP loads its stereo-mix overlay, 0xC9 words from scratch 0x70D4, into
# P:0x300 at the start of every frame.
EP_LOADS = ['0x300:0x70d4:0xc9']


def newest_capture():
    found = glob.glob(os.path.join(ROOT, 'logs', '*', 'dsp-capture-*.bin'))
    found = [f for f in found if os.path.getsize(f) > 0]
    if not found:
        return None
    return max(found, key=os.path.getmtime)


def digest(paths):
    h = hashlib.sha256()
    for p in paths:
        with open(p, 'rb') as f:
            h.update(f.read())
    return h.hexdigest()


def main():
    latest = newest_capture()
    if latest and (not os.path.exists(KEPT) or os.path.getmtime(latest) > os.path.getmtime(KEPT)):
        os.makedirs(os.path.dirname(KEPT), exist_ok=True)
        shutil.copy2(latest, KEPT)
        print('[DSP-LIFT] capture %s' % latest)
    if not os.path.exists(KEPT):
        print('[DSP-LIFT] no DSP capture yet; the GP stays a pass-through this build')
        return 0
    tool_files = sorted(glob.glob(os.path.join(TOOLS, 'dsp56k', '*.py')))
    key = digest([KEPT] + tool_files) + ' ' + ' '.join(GP_LOADS + ['ep'] + EP_LOADS)
    if os.path.exists(OUT) and os.path.exists(STAMP) and open(STAMP).read().strip() == key:
        print('[DSP-LIFT] up to date')
        return 0
    sys.path.insert(0, TOOLS)
    from dsp56k.__main__ import main as dsp56k
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    args = ['mcpx', KEPT, '-o', OUT, '--prefix', 'qpr2']
    for load in GP_LOADS:
        args += ['--gp-load', load]
    args.append('--ep')
    for load in EP_LOADS:
        args += ['--ep-load', load]
    rc = dsp56k(args)
    if rc:
        return rc
    with open(STAMP, 'w') as f:
        f.write(key + '\n')
    print('[DSP-LIFT] wrote %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
