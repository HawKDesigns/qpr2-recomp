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
    /* The window procedure consumes the phase keys while recording (the
     * presenter's key-state poll marks them), so none reach the key table
     * and bare F10 never opens the window menu. */
    (void)phases;
    for(unsigned i=0;i<sizeof keys/sizeof *keys;i++) {
        assert(dispatch(WM_KEYDOWN,keys[i],0)==0);
        assert(dispatch(WM_KEYDOWN,keys[i],repeat)==0);
        assert(dispatch(WM_KEYUP,keys[i],repeat)==0 && marks==0);
    }
    for(unsigned press=0;press<2;press++) {
        assert(dispatch(WM_SYSKEYDOWN,VK_F10,0)==0);
        assert(dispatch(WM_SYSKEYDOWN,VK_F10,repeat)==0);
        assert(dispatch(WM_SYSKEYUP,VK_F10,repeat)==0);
        assert(marks==0 && !delegated);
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
    puts("PASS: phase keys are consumed, including bare system F10 press/repeat/release, and Alt shortcuts are preserved");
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
            self.assertIn("PASS: phase keys are consumed", result.stdout)

    def test_key_state_poll_marks_each_press_once_while_in_front(self):
        source = (RUNTIME / "src/video/fb_present.c").read_text()
        start = source.index("static void fb_poll_phase_keys(void)")
        end = source.index("\n}\n", start) + len("\n}\n")
        poll = source[start:end]
        fixture = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#define XBOX_FRAME_TELEMETRY 1
#include "platform/frame_trace.h"
typedef void *HWND; typedef unsigned long DWORD; typedef short SHORT;
#define VK_F1 0x70
#define VK_F4 0x73
#define VK_F5 0x74
#define VK_F6 0x75
#define VK_F7 0x76
#define VK_F10 0x79
static int foreground=1, held[256];
static unsigned marks; static enum XboxTracePhase last_phase;
static HWND GetForegroundWindow(void){return (HWND)1;}
static DWORD GetWindowThreadProcessId(HWND h,DWORD *pid){(void)h;*pid=foreground?42:7;return 1;}
static DWORD GetCurrentProcessId(void){return 42;}
static SHORT GetAsyncKeyState(int vk){return held[vk]?(SHORT)0x8000:0;}
int xbox_frame_trace_enabled(void){return 1;}
void xbox_frame_trace_note(enum XboxTraceProducer source,enum XboxTraceEvent type,unsigned frame,
    unsigned phase,unsigned manual,unsigned unused)
{
    assert(source==XBOX_TRACE_WINDOW && type==XBOX_TRACE_PHASE && !frame && manual==1 && !unused);
    last_phase=phase;++marks;
}
''' + poll + r'''
int main(void)
{
    held[VK_F5]=1;fb_poll_phase_keys();fb_poll_phase_keys();
    assert(marks==1 && last_phase==XBOX_PHASE_COUNTDOWN);          /* held: one mark */
    held[VK_F5]=0;fb_poll_phase_keys();held[VK_F10]=1;fb_poll_phase_keys();
    assert(marks==2 && last_phase==XBOX_PHASE_ATV_MENU);
    held[VK_F10]=0;foreground=0;held[VK_F7]=1;fb_poll_phase_keys();
    assert(marks==2);                                               /* another app in front */
    foreground=1;fb_poll_phase_keys();
    assert(marks==3 && last_phase==XBOX_PHASE_BEHIND);
    puts("PASS: key-state poll marks one phase per press, only while the game is in front");
}
'''
        with tempfile.TemporaryDirectory(prefix="qpr2-phase-poll-") as directory:
            temp = Path(directory)
            code, exe = temp / "poll.c", temp / "poll"
            code.write_text(fixture)
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(RUNTIME / "src"),
                            str(code), "-o", str(exe)], check=True)
            result = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=10)
            self.assertIn("PASS: key-state poll", result.stdout)


if __name__ == "__main__":
    unittest.main()
