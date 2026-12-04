"""tools/qpr2_lift_audit.py on synthetic generated C (no retail code).

Comment-only instruction lines are counted by kind, prose comments and
statements with trailing comments are not, RECOMP_UNIMPL sites are counted
separately, and site listings carry no operands.
"""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
GEN = '''void sub_00010000(void)
{
    /* The guest's frame setup. */
    eax = MEM32(esp + 4); /* mov */
    /* pxor xmm0, xmm0 (MMX/SIMD integer) */
    /* pand xmm1, xmm2 (MMX/SIMD integer) */
    /* nop */
    /* adc: no adc/sbb in this function consumes CF */
    /* cvtpi2ps xmm0, mm1 */
    RECOMP_UNIMPL("bsf eax, ecx", 0x00010010u);
}
static void sub_00010020(void)
{
    /* wait - FPU sync */
    /* shufps xmm0, xmm1, 0x1b */
}
'''
with tempfile.TemporaryDirectory(prefix='qpr2-lift-audit-') as d:
    gen = Path(d) / 'gen'
    gen.mkdir()
    (gen / 'recomp_0000.c').write_text(GEN)
    run = subprocess.run([sys.executable, str(root / 'tools/qpr2_lift_audit.py'), str(gen), '--sites', '10'],
                         check=True, capture_output=True, text=True)
    out = json.loads(run.stdout)
    assert out['totals'] == {'simd_integer': 2, 'benign': 3, 'dropped': 2}, out['totals']
    assert out['by_kind']['simd_integer'] == {'pxor': 1, 'pand': 1}
    assert out['by_kind']['dropped'] == {'cvtpi2ps': 1, 'shufps': 1}
    assert out['unimplemented'] == {'bsf': 1}
    assert out['functions_with_drops'] == 2
    assert [s['function'] for s in out['sites']] == ['sub_00010000'] * 3 + ['sub_00010020']
    assert all(set(s) == {'file', 'line', 'function', 'kind', 'mnemonic'} for s in out['sites'])
    assert 'xmm' not in run.stdout, 'operands must not be printed'
    empty = Path(d) / 'empty'
    empty.mkdir()
    rc = subprocess.run([sys.executable, str(root / 'tools/qpr2_lift_audit.py'), str(empty)],
                        capture_output=True).returncode
    assert rc == 2
print('PASS: lift audit counts comment-only instructions by kind (synthetic)')
