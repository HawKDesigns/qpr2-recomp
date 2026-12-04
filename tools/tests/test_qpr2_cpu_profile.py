"""qpr2_cpu_profile.py sums sampled functions across report windows."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qpr2_cpu_profile as profile  # noqa: E402

LOG = """\
[CPU-SAMPLE] role=fifo-executor ordinal=1 samples=100 window_ms=5000 hz=1000 functions=3 unresolved=0 dropped=0
[CPU-SAMPLE-TOP] role=fifo-executor ordinal=1 rank=1 pct=60.0 samples=60 func=boot_only
[CPU-SAMPLE-TOP] role=fifo-executor ordinal=1 rank=2 pct=40.0 samples=40 func=gpu_flush
[CPU-SAMPLE] role=fifo-executor ordinal=1 samples=200 window_ms=5000 hz=1000 functions=3 unresolved=0 dropped=0
[CPU-SAMPLE-TOP] role=fifo-executor ordinal=1 rank=1 pct=50.0 samples=100 func=gpu_flush
[CPU-SAMPLE-TOP] role=fifo-executor ordinal=1 rank=2 pct=40.0 samples=80 func=sub_0007F390
[CPU-SAMPLE-CALLER] role=fifo-executor ordinal=1 rank=1 pct=10.0 samples=20 func=VCRUNTIME140.dll!memchr caller=qpr2_recomp.exe!zbuf_clear
[CPU-SAMPLE] role=guest-main ordinal=1 samples=50 window_ms=5000 hz=1000 functions=1 unresolved=0 dropped=0
[CPU-SAMPLE-TOP] role=guest-main ordinal=1 rank=1 pct=100.0 samples=50 func=sub_000CA76D
"""


class CpuProfileTest(unittest.TestCase):
    def test_sums_windows_and_keeps_an_other_row(self):
        result = profile.summarize(LOG.splitlines())
        executor = result["fifo-executor#1"]
        self.assertEqual(executor["samples"], 300)
        self.assertEqual(dict(executor["functions"])["gpu_flush"], 140)
        self.assertEqual(executor["other"], 20)
        self.assertEqual(result["guest-main#1"]["functions"][0], ("sub_000CA76D", 50))

    def test_sums_library_callers(self):
        result = profile.summarize(LOG.splitlines())
        callers = dict(result["fifo-executor#1"]["callers"])
        self.assertEqual(callers[("VCRUNTIME140.dll!memchr", "qpr2_recomp.exe!zbuf_clear")], 20)

    def test_skip_drops_the_first_windows_per_thread(self):
        result = profile.summarize(LOG.splitlines(), "fifo-executor", skip=1)
        executor = result["fifo-executor#1"]
        self.assertEqual(executor["samples"], 200)
        self.assertNotIn("boot_only", dict(executor["functions"]))
        self.assertNotIn("guest-main#1", result)


if __name__ == "__main__":
    unittest.main()
