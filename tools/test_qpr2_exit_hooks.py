"""recomp_exit_hook_add beside recomp_exit_hook_set (the X5 exit histogram
shares the windows' exit path with the missing-file summary)."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
p = root / 'third_party/xboxrecomp/src/platform'
with tempfile.TemporaryDirectory(prefix='qpr2-exit-hooks-') as d:
    exe = Path(d) / 'test'
    subprocess.run(['gcc', '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I' + str(p), str(root / 'tools/test_qpr2_exit_hooks.c'),
                    str(p / 'recomp_exit_hook.c'), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=30)
