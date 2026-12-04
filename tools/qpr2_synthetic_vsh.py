"""Synthetic NV2A vertex programs for fixtures that need known programs.

No game files: the programs are written here in NV2A microcode, in the two
position forms the GPU bounds proofs model (object space through c[96..99],
and a clip-space position taken as is), each followed by the Xbox screen-space
epilogue (scale c[58], reciprocal of w, offset c[59]). They go through the
real generator, tools/compile_qpr2_vertex_programs.py, so the fixture runs the
same header shape, position-form proof and tables as a local build.

When a local generated nv2a_vsh_compiled.h sits beside the interpreter, the
compiler finds that one first and the fixtures run the title's own programs.
"""
from pathlib import Path
import struct
import zipfile
import compile_qpr2_vertex_programs as compiler

R, V, C = 1, 2, 3
XYZW = 0x1B
X, Y, Z, W = 8, 4, 2, 1


def swizzle(text):
    lanes = 'xyzw'
    text = (text + text[-1] * 4)[:4]
    value = 0
    for ch in text:
        value = value << 2 | lanes.index(ch)
    return value


def instruction(mac=0, ilu=0, a=None, b=None, c=None, mm=0, im=0, om=0, dst=0, oa=0, oi=False, end=False):
    """One 128-bit instruction. Sources are (mux, register, swizzle, negate);
    an instruction reads at most one input and one constant register."""
    w1 = ilu << 25 | mac << 21
    w2 = 0
    w3 = mm << 24 | dst << 20 | im << 16 | om << 12 | (2048 if om else 0) | oa << 3 | (4 if oi else 0) | (1 if end else 0)
    vin = const = None

    def field(src):
        nonlocal vin, const
        mux, reg, swz, neg = src
        if mux == V:
            assert vin in (None, reg)
            vin = reg
            return mux, 0, swz, neg
        if mux == C:
            assert const in (None, reg)
            const = reg
            return mux, 0, swz, neg
        return mux, reg, swz, neg
    if a:
        mux, reg, swz, neg = field(a)
        w1 |= neg << 8 | swz
        w2 |= mux << 26 | reg << 28
    if b:
        mux, reg, swz, neg = field(b)
        w2 |= neg << 25 | swz << 17 | mux << 11 | reg << 13
    if c:
        mux, reg, swz, neg = field(c)
        w2 |= neg << 10 | swz << 2 | (reg >> 2 & 3)
        w3 |= mux << 28 | (reg & 3) << 30
    w1 |= (vin or 0) << 9 | (const or 0) << 13
    return (0, w1, w2, w3)


def reg(mux, n, swz='xyzw', neg=0):
    return (mux, n, swizzle(swz), neg)


def epilogue(colour):
    """mul oPos.xyz,R12,c58 + rcc R1.x,R12.w; mad oPos.xyz,R12,R1.x,c59; colour."""
    return [instruction(mac=2, ilu=3, a=reg(R, 12), b=reg(C, 58), c=reg(R, 12, 'w'), om=X | Y | Z, oa=0, im=X),
            instruction(mac=4, a=reg(R, 12), b=reg(R, 1, 'x'), c=reg(C, 59), om=X | Y | Z, oa=0)] + colour


def colour(kind):
    if kind == 2:
        # Diffuse: dp3 R0.x, v1 (the normal, as in QPR2), c100 (light direction); oD0 = R0.x * c101.
        return [instruction(mac=5, a=reg(V, 1), b=reg(C, 100), mm=X, dst=0),
                instruction(mac=2, a=reg(R, 0, 'x'), b=reg(C, 101), om=15, oa=3),
                instruction(mac=1, a=reg(V, 9), om=15, oa=9, end=True)]
    if kind == 0:
        return [instruction(mac=1, a=reg(V, 3), om=15, oa=3),
                instruction(mac=1, a=reg(V, 9), om=15, oa=9, end=True)]
    return [instruction(mac=2, a=reg(V, 3), b=reg(C, 101), om=15, oa=3),
            instruction(mac=1, a=reg(V, 9), om=15, oa=9, end=True)]


def object_space(variant):
    body = [instruction(mac=7, a=reg(V, 0), b=reg(C, 96 + row), mm=8 >> row, dst=12) for row in range(4)]
    return body + epilogue(colour(variant))


def clip_space(variant):
    return [instruction(mac=1, a=reg(V, 0), mm=15, dst=12)] + epilogue(colour(variant))


PROGRAMS = {'VS0000': object_space(0), 'VS0001': object_space(1), 'VS0002': object_space(2),
            'VS1000': clip_space(0), 'VS1001': clip_space(1)}


def write_header(directory):
    directory = Path(directory)
    archive = directory / 'synthetic-shaders.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        for name, words in PROGRAMS.items():
            data = struct.pack('<HH', 0x2078, len(words)) + b''.join(struct.pack('<4I', *w) for w in words)
            z.writestr('Synthetic/VertexShader/Assembled/' + name, data)
    text, count = compiler.generate(str(archive))
    header = directory / 'nv2a_vsh_compiled.h'
    header.write_text(text)
    return header, count


if __name__ == '__main__':
    import sys
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        header, count = write_header(d)
        print(header.read_text() if '-v' in sys.argv else 'generated %d programs' % count)
