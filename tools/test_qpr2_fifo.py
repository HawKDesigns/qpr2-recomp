"""Persistent FIFO decoder: wraps, split packets, budgets, CALL/RETURN, bulk runs."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='qpr2-fifo-') as d:
    exe=Path(d)/'test'
    subprocess.run(['gcc','-std=gnu11','-O1','-fsanitize=undefined','-fno-sanitize-recover=all',
        '-I'+str(root/'third_party/xboxrecomp/src'),'-I'+str(root/'third_party/xboxrecomp/src/kernel'),
        str(root/'tools/test_qpr2_fifo.c'),'-ffunction-sections','-fdata-sections','-Wl,--gc-sections','-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=60)
