"""Stream voice SSL guard: empty table entries no longer wedge streamed music;
per-thread front-end targets keep a DPC's SSL refill on the stream voice."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = root / "third_party/xboxrecomp/src"
with tempfile.TemporaryDirectory(prefix="qpr2-stream-ssl-") as d:
    exe = Path(d) / "stream_ssl"
    subprocess.run(["gcc", "-std=gnu11", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-ffunction-sections", "-fdata-sections",
                    "-Werror=implicit-function-declaration", "-I" + str(src),
                    str(root / "tools/test_qpr2_stream_ssl.c"), str(src / "apu/apu_dsp.c"),
                    str(src / "platform/win32_compat.c"), "-Wl,--gc-sections", "-lm", "-lpthread",
                    "-o", str(exe)], check=True)
    base = {k: v for k, v in os.environ.items()
            if k not in ("RECOMP_APU_SSL_GUARD", "RECOMP_APU_FE_THREAD_CONTEXT",
                         "RECOMP_APU_FE_THREAD_WINDOW_US")}
    subprocess.run([str(exe)], env=base, check=True, timeout=30)
    subprocess.run([str(exe), "off"], env=dict(base, RECOMP_APU_SSL_GUARD="0"),
                   check=True, timeout=30)
    # A long window: the barrier hand-offs must count as one sequence.
    subprocess.run([str(exe), "race"], env=dict(base, RECOMP_APU_FE_THREAD_WINDOW_US="10000000"),
                   check=True, timeout=30)
    subprocess.run([str(exe), "race-idle"], env=dict(base, RECOMP_APU_FE_THREAD_WINDOW_US="1000"),
                   check=True, timeout=30)
    subprocess.run([str(exe), "race-off"], env=dict(base, RECOMP_APU_FE_THREAD_CONTEXT="0"),
                   check=True, timeout=30)
