"""The manual-driving helper's input validation, live-file format and frame sheet."""
from pathlib import Path
import argparse
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qpr2_drive as drive

RUNTIME_PAD = Path(__file__).resolve().parents[2] / "third_party/xboxrecomp/src/usb/usb_gamepad.c"


class DriveTest(unittest.TestCase):
    def test_accepts_runtime_button_names_and_rejects_typos(self):
        self.assertEqual(drive.check_spec("A:400"), "a:400")
        self.assertEqual(drive.check_spec("lup+a"), "lup+a")
        self.assertEqual(drive.check_spec("p2-start"), "p2-start")
        for bad in ("jump", "a:", "a::4", "a+", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                drive.check_spec(bad)

    @unittest.skipUnless(RUNTIME_PAD.exists(), "requires the pinned runtime source")
    def test_button_list_matches_the_runtime(self):
        text = RUNTIME_PAD.read_text(encoding="utf-8", errors="replace")
        block = text[text.index("pad_button_bits"):text.index("pad_script_parse")]
        import re
        names = set(re.findall(r'\{"([a-z]+)",', block))
        self.assertEqual(names, drive.BUTTONS)

    def test_press_appends_complete_lines(self):
        with tempfile.TemporaryDirectory() as name:
            live = Path(name) / "pad.txt"
            live.write_text("start\n", encoding="ascii")
            drive.press(live, ["a:400", "down"])
            self.assertEqual(live.read_text(encoding="ascii"), "start\na:400\ndown\n")

    def test_sheet_tiles_the_newest_frames(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for index in range(6):
                Image.new("RGB", (640, 480), (index * 40, 0, 0)).save(folder / f"f{index:05}.bmp")
            target = drive.sheet(folder, 4, None)
            image = Image.open(target)
            self.assertEqual(image.size, (1280, 240))
            self.assertEqual(image.getpixel((10, 10))[0], 80)     # f00002 is the oldest of four


if __name__ == "__main__":
    unittest.main()
