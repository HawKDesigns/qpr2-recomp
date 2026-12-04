"""The 60 fps limit on the real frame-clock code, deterministic clock."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
src=root/'tools/test_qpr2_frame_limit.c'
rt=root/'third_party/xboxrecomp/src'
with tempfile.TemporaryDirectory(prefix='qpr2-frame-limit-') as d:
    exe=Path(d)/'test'
    subprocess.run(['gcc','-std=gnu11','-O1','-fsanitize=undefined','-fno-sanitize-recover=all',
        '-ffunction-sections','-fdata-sections','-I'+str(rt),'-I'+str(rt/'kernel'),str(src),
        '-Wl,--gc-sections','-lm','-pthread','-o',str(exe)],check=True,capture_output=True)
    for mode in ['on','off']:
        subprocess.run([str(exe),mode],check=True,timeout=30)
    print('PASS: all 2 frame limit modes passed')
