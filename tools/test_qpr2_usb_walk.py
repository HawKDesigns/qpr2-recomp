"""The OHCI walker retires TDs in controller order and never writes an invalid NextTD into HeadP."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
r=root/'third_party/xboxrecomp/src'
with tempfile.TemporaryDirectory(prefix='qpr2-usb-walk-') as d:
    exe=Path(d)/'test'
    subprocess.run(['gcc','-std=gnu11','-O1','-fsanitize=undefined','-fno-sanitize-recover=all',
        '-ffunction-sections','-fdata-sections','-I'+str(r),'-I'+str(r/'usb'),'-I'+str(r/'kernel'),'-I'+str(r/'platform'),
        str(root/'tools/test_qpr2_usb_walk.c'),str(r/'usb/usb_gamepad.c'),'-Wl,--gc-sections','-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=30)
