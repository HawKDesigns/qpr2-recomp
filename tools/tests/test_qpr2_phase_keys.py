"""Exercise the presenter's phase-key handler with Win32 message sequences."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "third_party/xboxrecomp"


@unittest.skipUnless(shutil.which("gcc"), "gcc is required")
class PhaseKeys(unittest.TestCase):
    def test_system_f10_and_manual_marks(self):
        source = (RUNTIME / "src/video/fb_present.c").read_text()
        end = source.index("    switch (m) {", source.index("static LRESULT CALLBACK fb_wndproc"))
        start = source.rindex("    if (", 0, source.index("((w >= VK_F4", 0, end))
        handler = source[start:end]
        fixture = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#define XBOX_FRAME_TELEMETRY 1
#include "platform/frame_trace.h"
typedef intptr_t LPARAM;
#define WM_KEYDOWN 0x100
#define WM_KEYUP 0x101
#define WM_SYSKEYDOWN 0x104
#define WM_SYSKEYUP 0x105
#define VK_F1 0x70
#define VK_F4 0x73
#define VK_F5 0x74
#define VK_F6 0x75
#define VK_F7 0x76
#define VK_F10 0x79
static int tracing=1;
static unsigned marks, delegated;
static enum XboxTracePhase last_phase;
int xbox_frame_trace_enabled(void){return tracing;}
void xbox_frame_trace_note(enum XboxTraceProducer source,enum XboxTraceEvent type,unsigned frame,
    unsigned phase,unsigned manual,unsigned unused)
{
    assert(source==XBOX_TRACE_WINDOW && type==XBOX_TRACE_PHASE);
    assert(!frame && manual==1 && !unused);
    last_phase=phase;
    ++marks;
}
static int dispatch(unsigned m,unsigned w,LPARAM l)
{
''' + handler + r'''
    ++delegated;
    return 1;
}
int main(void)
{
    const LPARAM repeat=(LPARAM)1<<30, alt=(LPARAM)1<<29;
    const unsigned keys[]={VK_F1,VK_F4,VK_F5,VK_F6,VK_F7,VK_F10};
    const enum XboxTracePhase phases[]={XBOX_PHASE_RIDER_MENU,XBOX_PHASE_UNMARKED,
        XBOX_PHASE_COUNTDOWN,XBOX_PHASE_AHEAD,XBOX_PHASE_BEHIND,XBOX_PHASE_ATV_MENU};
    for(unsigned i=0;i<sizeof keys/sizeof *keys;i++) {
        unsigned before=marks;
        assert(dispatch(WM_KEYDOWN,keys[i],0)==0);
        assert(marks==before+1 && last_phase==phases[i]);
        assert(dispatch(WM_KEYDOWN,keys[i],repeat)==0);
        assert(dispatch(WM_KEYUP,keys[i],repeat)==0 && marks==before+1);
    }
    for(unsigned press=0;press<2;press++) {
        unsigned before=marks;
        assert(dispatch(WM_SYSKEYDOWN,VK_F10,0)==0);
        assert(marks==before+1 && last_phase==XBOX_PHASE_ATV_MENU);
        assert(dispatch(WM_SYSKEYDOWN,VK_F10,repeat)==0);
        assert(dispatch(WM_SYSKEYUP,VK_F10,repeat)==0);
        assert(marks==before+1 && !delegated);
    }
    unsigned before=marks;
    assert(dispatch(WM_SYSKEYDOWN,VK_F4,alt)==1);
    assert(dispatch(WM_SYSKEYUP,VK_F4,alt|repeat)==1);
    assert(dispatch(WM_SYSKEYDOWN,VK_F10,alt)==1);
    assert(dispatch(WM_SYSKEYUP,VK_F10,alt|repeat)==1);
    tracing=0;
    assert(dispatch(WM_KEYDOWN,VK_F1,0)==1);
    assert(dispatch(WM_SYSKEYDOWN,VK_F10,0)==1);
    assert(dispatch(WM_SYSKEYUP,VK_F10,repeat)==1);
    assert(marks==before && delegated==7);
    puts("PASS: phase marks consume bare system F10 press/repeat/release and preserve Alt shortcuts");
}
'''
        with tempfile.TemporaryDirectory(prefix="qpr2-phase-keys-") as directory:
            temp = Path(directory)
            code, exe = temp / "keys.c", temp / "keys"
            code.write_text(fixture)
            subprocess.run([
                "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                "-fsanitize=undefined", "-fno-sanitize-recover=all",
                "-I", str(RUNTIME / "src"), str(code), "-o", str(exe),
            ], check=True)
            result = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=10)
            self.assertIn("PASS: phase marks", result.stdout)


if __name__ == "__main__":
    unittest.main()
