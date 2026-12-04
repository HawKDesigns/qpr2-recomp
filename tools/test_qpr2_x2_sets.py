"""Phase 0 X2 removal sets (tools/qpr2_x2_sets.psd1) against the runtime.

Every variable a set forces to "0" must be read by the runtime in a form where
"0" turns it off (otherwise the pair measures nothing); no variable may sit in
two sets; no set may hold a Core or Proven item (feature ledger,
QPR2_CLEAN_RESTART_DESIGN.md section 3) except set F, which exists to re-check
two Proven items; and rebuild-and-run.ps1 must offer exactly these sets and
force them over the profile and the environment.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
rt = root / 'third_party/xboxrecomp/src'
checks = 0


def need(ok, what):
    global checks
    if not ok:
        raise SystemExit('FAIL: ' + what)
    checks += 1


text = (root / 'tools/qpr2_x2_sets.psd1').read_text()
sets_block = text[text.index('Sets = @{'):text.index('Groups = @{')]
sets = {name: re.findall(r'"(RECOMP_[A-Z0-9_]+)"', body)
        for name, body in re.findall(r'\b([A-F]) = @\((.*?)\)', sets_block, re.S)}
groups = {name: re.findall(r'"([A-F])"', body)
          for name, body in re.findall(r'\b(\w+) = @\(([^)]*)\)', text[text.index('Groups = @{'):])}
need(sorted(sets) == list('ABCDEF'), 'sets A-F present')
need(groups == {'All': ['A', 'B', 'C', 'D']}, 'All is A-D')

seen = {}
for name, names in sets.items():
    need(names, f'set {name} is not empty')
    for var in names:
        need(var not in seen, f'{var} in sets {seen.get(var)} and {name}')
        seen[var] = name

# Core and Proven items (ledger seed). Set F is the deliberate exception.
protected = {
    'RECOMP_PB_EXEC', 'RECOMP_GPU_RASTER', 'RECOMP_GPU_GEOMETRY', 'RECOMP_GPU_NATIVE', 'RECOMP_GPU_FIXED',
    'RECOMP_GPU_SIMPLE', 'RECOMP_GPU_COVERAGE', 'RECOMP_GPU_CLEAR', 'RECOMP_GPU_ASYNC',
    'RECOMP_GPU_TARGET_RESUME', 'RECOMP_GPU_TEXTURE_BRIDGE', 'RECOMP_GPU_READBACK_QUEUE',
    'RECOMP_GPU_DEPTH_SEED', 'RECOMP_GPU_HARDWARE', 'RECOMP_GPU_STATE_PROGRAMS', 'RECOMP_GPU_HW_TEXTURES',
    'RECOMP_GPU_RAW_CLIP', 'RECOMP_GPU_RAW_GUARD_BAND', 'RECOMP_GPU_FEEDBACK_DRAWS', 'RECOMP_GPU_RESUME_CHAIN',
    'RECOMP_GPU_EVENT_IDLE', 'RECOMP_GPU_FENCE_WAITER', 'RECOMP_GPU_TEXTURE_EPOCH', 'RECOMP_GPU_FLIP_PIPELINE',
    'RECOMP_GPU_PREFIX_DRAIN', 'RECOMP_GPU_REPORT_ASYNC', 'RECOMP_GPU_HELPERS', 'RECOMP_GPU_DEPTH_HANDOFF',
    'RECOMP_GPU_MESH_IN_PLACE', 'RECOMP_GPU_CORNER_BOUNDS', 'RECOMP_PB_BULK_PARAMETERS',
    'RECOMP_GPU_CLEAR_LAYOUT', 'RECOMP_GPU_CLEAR_BIND', 'RECOMP_GPU_UNIFORM_BIND',
    'RECOMP_GPU_PUBLISH_ON_DEMAND', 'RECOMP_RENDER_SCALE_QUEUE', 'RECOMP_GPU_PRESENT_DIRECT',
    'RECOMP_GPU_TURBO', 'RECOMP_ZMINMAX', 'RECOMP_FRAME_LIMIT', 'RECOMP_GPU_TEXTURE_WATCH',
    'RECOMP_GPU_ACCESS_CACHE', 'RECOMP_GPU_DEFER_READBACK', 'RECOMP_GPU_COMPLETION_TOKEN',
}
for var, name in seen.items():
    if name != 'F':
        need(var not in protected, f'{var} is Core/Proven but in set {name}')
need(set(sets['F']) == {'RECOMP_GPU_TEXTURE_WATCH', 'RECOMP_GPU_ACCESS_CACHE'}, 'set F is the re-check pair')

sources = {}
for path in list(rt.rglob('*.c')) + list(rt.rglob('*.inc')) + list(rt.rglob('*.h')):
    sources[path] = path.read_text(errors='replace')


def off_form(name):
    """The forms in which a value of "0" in `name` turns the option off."""
    n = re.escape(name)
    return re.compile(rf'!\s*{n}\s*\|\|\s*(?:!\*{n}\s*\|\|\s*)?atoi\({n}\)\s*>\s*0|'
                      rf'\b{n}\s*&&\s*atoi\({n}\)\s*>\s*0|atoi\({n}\)\s*<=\s*0')

# Some options are read in more than one place (the material set is read by
# the policy and again by the literal host); every read must honour "0".
for var in seen:
    reads = [(p, m.start()) for p, t in sources.items()
             for m in re.finditer(re.escape(f'getenv("{var}")'), t)]
    need(reads, f'{var} is read by the runtime')
    inline = f'!getenv("{var}") || atoi(getenv("{var}"))>0'
    for path, at in reads:
        text_at = sources[path]
        line_start = text_at.rfind('\n', 0, at) + 1
        window = text_at[line_start:at + 400]
        assigned = re.search(r'(\w+)\s*=\s*getenv\("' + var + r'"\)', text_at[line_start:at + 80])
        ok = inline in window or bool(assigned and off_form(assigned.group(1)).search(window))
        need(ok, f'{var}: "0" does not turn it off at {path.name}')

script = (root / 'rebuild-and-run.ps1').read_text()
vs = re.search(r'\[ValidateSet\(([^)]*)\)\]\s*\[string\]\$X2Off', script)
need(vs and re.findall(r'"(\w+)"', vs.group(1)) == ['None', 'All', 'A', 'B', 'C', 'D', 'E', 'F'],
     'launcher offers None, All and A-F')
need('foreach ($name in $x2Variables) { $settings[$name] = "0" }' in script, 'launcher forces the set to 0')
need('$name -in $x2Variables' in script, 'set overrides an inherited environment value')
need('$manifest["x2_off"] = $X2Off' in script and '$manifest["x2_variables"] = $x2Variables' in script,
     'run.json records the set')
print(f'PASS: X2 removal sets ({len(seen)} variables in {len(sets)} sets, {checks} checks)')
