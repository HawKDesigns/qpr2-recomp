"""Guard-band raw rasterization matches the CPU clipper's pixels and accuracy."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
src=root/'tools/test_qpr2_raw_guard_band.c'
k=root/'third_party/xboxrecomp/src/kernel'
with tempfile.TemporaryDirectory(prefix='qpr2-raw-guard-') as d:
    exe=Path(d)/'test'
    subprocess.run(['gcc','-std=gnu11','-O2','-ffp-contract=off','-I'+str(k),str(src),'-lm','-o',str(exe)],
        check=True,capture_output=True)
    for band in ['1024','256','32']:
        out=subprocess.run([str(exe),band],capture_output=True,text=True,timeout=120)
        print(out.stdout.strip())
        assert out.returncode==0,band
    print('PASS: guard-band triangles cover the clipped pixels at equal depth accuracy (3 bands)')
