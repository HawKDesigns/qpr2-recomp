"""Report what QPR2's vertex programs compute, for lighting work.

Usage: python tools/report_qpr2_vertex_lighting.py [nv2a_vsh_compiled.h] [--output vsh-lighting.txt]

Reads the locally generated header (game-derived; it never leaves your
machine except as this summary in a run's logs) and, for every program,
traces each output back to the vertex inputs and constant registers it
depends on. The summary answers the questions ray-traced lighting needs:
which input is the normal, which constants hold light directions and
colours, whether a separate object-to-world or object-to-view matrix exists
beside the combined position matrix (c96..c99), and which texture
coordinates are generated (environment or reflection maps, projected
shadow or light maps). Nothing here is used by the runtime.
"""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'third_party/xboxrecomp/src/kernel/nv2a_vsh_compiled.h'
OUTPUTS = ['pos', 'd0', 'd1', 'fog', 'tex[0]', 'tex[1]', 'tex[2]', 'tex[3]']
INPUT = re.compile(r'in\[(\d+)\]\[(\d)\]')
CONST = re.compile(r's_const\[(\d+)\]\[(\d)\]')
VAR = re.compile(r'\bv(\d+)\b')


def programs(text):
    pattern = re.compile(r'/\* ([^*]*?) \*/\nstatic void nv_vsh_native_(\d+)\(const float in\[16\]\[4\], Nv2aVshOutput \*out\) \{\n(.*?)\n\}', re.S)
    table = re.search(r'static const NvVshCompiled nv_vsh_compiled\[\]=\{(.*?)\};', text, re.S)
    entries = re.findall(r'\{(\d+),0x([0-9A-F]+)u,(\d+),nv_vsh_words_(\d+)', table.group(1)) if table else []
    meta = {int(n): (int(count), int(inputs, 16), int(kind)) for count, inputs, kind, n in entries}
    for names, number, body in pattern.findall(text):
        defs, outs = {}, {}
        for line in body.splitlines():
            m = re.match(r'\s*const float (v\d+)=(.*);$', line)
            if m:
                defs[m.group(1)] = m.group(2)
                continue
            m = re.match(r'\s*out->(\w+(?:\[\d\])?)\[(\d)\]=(.*);$', line)
            if m:
                outs[(m.group(1), int(m.group(2)))] = m.group(3)
        yield names, int(number), defs, outs, meta.get(int(number), (0, 0, 0))


class Program:
    def __init__(self, names, number, defs, outs, meta):
        self.names, self.number, self.defs, self.outs = names, number, defs, outs
        self.count, self.input_mask, self.kind = meta
        self.memo = {}

    def deps(self, expr):
        """Inputs, constants and special operations an expression reaches."""
        inputs, consts, ops = set(), set(), set()
        stack = [expr]
        seen = set()
        while stack:
            e = stack.pop()
            if e in self.memo:
                i, c, o = self.memo[e]
                inputs |= i; consts |= c; ops |= o
                continue
            inputs |= {int(a) for a, _ in INPUT.findall(e)}
            consts |= {int(a) for a, _ in CONST.findall(e)}
            for op, tag in (('nv_vsh_compiled_rcc', 'rcp'), ('nv_vsh_compiled_lit', 'lit'),
                            ('sqrtf', 'rsq'), ('exp2f', 'exp'), ('log2f', 'log'), ('?', 'select')):
                if op in e:
                    ops.add(tag)
            for v in VAR.findall(e):
                name = 'v' + v
                if name not in seen and name in self.defs:
                    seen.add(name)
                    stack.append(self.defs[name])
        return inputs, consts, ops

    def output(self, member):
        inputs, consts, ops = set(), set(), set()
        live = False
        for c in range(4):
            e = self.outs.get((member, c))
            if e is None or re.fullmatch(r'-?[0-9.]+f', e):
                continue
            live = True
            i, k, o = self.deps(e)
            inputs |= i; consts |= k; ops |= o
        return live, inputs, consts, ops

    def dot3(self):
        """dp3-shaped definitions: x.x*y.x+x.y*y.y+x.z*y.z where one side
        comes from an input and the other is a constant register."""
        found = set()
        for name, e in self.defs.items():
            terms = e.split('+')
            if len(terms) not in (3, 4):
                continue
            pairs = [t.split('*') for t in terms[:3]]
            if any(len(p) != 2 for p in pairs):
                continue
            consts = [CONST.fullmatch(p[1]) or CONST.fullmatch(p[0]) for p in pairs]
            if not all(consts) or len({m.group(1) for m in consts}) != 1:
                continue
            other = [p[0] if CONST.fullmatch(p[1]) else p[1] for p in pairs]
            reach = set()
            for o in other:
                reach |= self.deps(o)[0]
            for i in reach:
                found.add((i, int(consts[0].group(1)), len(terms)))
        return found


def describe(items):
    return ','.join(str(x) for x in sorted(items)) or '-'


def main():
    args = sys.argv[1:]
    output = None
    if '--output' in args:
        at = args.index('--output')
        output = Path(args[at + 1])
        del args[at:at + 2]
    path = Path(args[0]) if args else DEFAULT
    if not path.exists():
        print('[VSH-LIGHTING] no generated header at %s; nothing to report' % path)
        return 0
    if output:
        import contextlib
        with open(output, 'w') as f, contextlib.redirect_stdout(f):
            report(path)
        print('[VSH-LIGHTING] vertex program lighting report written to %s' % output)
        return 0
    report(path)
    return 0


def report(path):
    text = path.read_text()
    progs = [Program(*p) for p in programs(text)]
    print('[VSH-LIGHTING] programs=%d header=%s' % (len(progs), path.name))
    signature = Counter()
    light_consts = Counter()
    dot_pairs = Counter()
    tex_from_position = Counter()
    tex_from_other = Counter()
    lit_programs = 0
    extra_matrices = Counter()
    for p in progs:
        row = ['program=%d names=%s kind=%d inputs=%s' % (p.number, p.names.replace(' ', ''), p.kind,
               describe(i for i in range(16) if p.input_mask >> i & 1))]
        dots = p.dot3()
        for i, c, n in dots:
            dot_pairs['v%d.c%d.%s' % (i, c, 'dp3' if n == 3 else 'dp4')] += 1
            if i == 0 and not 96 <= c <= 99:
                extra_matrices[c] += 1
        for member in OUTPUTS[1:]:
            live, inputs, consts, ops = p.output(member)
            if not live:
                continue
            row.append('%s<-in:%s c:%s ops:%s' % (member, describe(inputs), describe(consts), describe(ops)))
            if member in ('d0', 'd1'):
                signature['%s in:%s ops:%s' % (member, describe(inputs), describe(ops))] += 1
                if inputs - {0, 3, 4} or 'lit' in ops:
                    for c in consts:
                        light_consts[c] += 1
                if 'lit' in ops:
                    lit_programs += 1
            if member.startswith('tex'):
                key = '%s in:%s c:%s' % (member, describe(inputs), describe(consts))
                (tex_from_position if 0 in inputs else tex_from_other)[key] += 1
        print('[VSH-PROGRAM] ' + ' '.join(row))
        if dots:
            print('[VSH-DOT] program=%d %s' % (p.number, ' '.join('v%d.c%d.%s' % (i, c, 'dp3' if n == 3 else 'dp4') for i, c, n in sorted(dots))))
    print('[VSH-SUMMARY] programs_with_lit=%d' % lit_programs)
    for key, n in signature.most_common(24):
        print('[VSH-COLOUR] programs=%d %s' % (n, key))
    for (c, n) in light_consts.most_common(32):
        print('[VSH-LIGHT-CONST] c%d programs=%d' % (c, n))
    for key, n in dot_pairs.most_common(48):
        print('[VSH-DOT-PAIR] %s programs=%d' % (key, n))
    for c, n in extra_matrices.most_common(16):
        print('[VSH-POSITION-MATRIX] c%d programs=%d (position input dotted with a constant other than c96..c99)' % (c, n))
    for key, n in tex_from_position.most_common(16):
        print('[VSH-TEXGEN-POSITION] programs=%d %s' % (n, key))
    for key, n in tex_from_other.most_common(24):
        print('[VSH-TEXCOORD] programs=%d %s' % (n, key))


if __name__ == '__main__':
    sys.exit(main())
