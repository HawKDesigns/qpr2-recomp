"""F2/F3/F8/F11/Alt+Enter from the key state, and the F2 panel on the
shared-GPU-frame presenter (December 1: F2 showed nothing).

Two faults, both in the Win32 presenter, which cannot run here, so this
checks the source:

1. F2, F3, F8, F11 and Alt+Enter acted only on WM_KEYDOWN, which stopped
   reaching the window on November 20 (the phase marks moved to the key
   state then). They are now polled the same way, on the window thread,
   and their messages are swallowed so a key that arrives both ways acts
   once.
2. The F2 panel was drawn only into CPU frames (fb_show). Frames the
   renderer shares with the window on the GPU never got it. It is now a
   presenter overlay, so opening it does not pull frames back to the CPU.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
v = root / 'third_party/xboxrecomp/src/video'
fb = (v / 'fb_present.c').read_text()
gp = (v / 'gpu_present.c').read_text()
gh = (v / 'gpu_present.h').read_text()
checks = 0


def need(ok, what):
    global checks
    if not ok:
        raise SystemExit('FAIL: ' + what)
    checks += 1


def body(text, head):
    start = text.rindex(head)          # the definition, not a forward declaration
    return text[start:text.index('\n}\n', start)]


poll = body(fb, 'static void fb_poll_window_keys(HWND h)')
for key in ('VK_F2', 'VK_F3', 'VK_F8', 'VK_F11', 'VK_RETURN', 'VK_MENU'):
    need(f'GetAsyncKeyState({key})' in poll, f'{key} polled')
need('owner == GetCurrentProcessId()' in poll, 'only while the game window is in front')
need('pressed[i] = now[i] && !down[i];' in poll, 'edge-triggered: one action per press')
need('InterlockedExchange(&s_stats_open, !open);' in poll, 'F2 toggles the panel')
need('nv_gpu_capture_request();' in poll and 'fb_toggle_fullscreen(h);' in poll, 'F8 and F11 act')
need('XBOX_TRACE_PAUSE' in poll and 'xbox_frame_trace_enabled()' in poll, 'F3 pauses the trace when recording')

loop = body(fb, 'static DWORD WINAPI fb_thread(LPVOID unused)')
need(loop.index('fb_poll_phase_keys();') < loop.index('fb_poll_window_keys(hwnd);'),
     'polled each presenter iteration, on the window thread')

proc = body(fb, 'static LRESULT CALLBACK fb_wndproc(HWND h, UINT m, WPARAM w, LPARAM l)')
need('fb_toggle_fullscreen' not in proc, 'the window procedure no longer toggles fullscreen')
need('nv_gpu_capture_request' not in proc, 'nor captures')
need('s_stats_open' not in proc and 'XBOX_TRACE_PAUSE' not in proc, 'nor opens the panel or pauses')
for key in ('VK_F11', 'VK_F2', 'VK_F3', 'VK_RETURN'):
    need(re.search(rf'w == {key}[^\n]*\)\s*\n\s*return 0;', proc) is not None, f'{key} messages swallowed')
need('if(w==0x77) return 0;' in proc, 'F8 message swallowed')

need('static int fb_render_stats(HDC target)' in fb, 'panel rendering split from the CPU blit')
shared = loop[loop.index('if (!fb_pinned && gpu_present_active()'):loop.index('int drawn = gpu_present_shared(')]
need('fb_render_stats(hdc)' in shared and 'gpu_present_overlay(s_stats_pixels' in shared,
     'shared GPU frames get the panel as an overlay')
cpu = loop[loop.index('fb_copy_presented_frame(&s_rgb'):]
need('gpu_present_overlay(NULL' in cpu[:400], 'CPU frames carry the panel themselves; overlay off')
need('gpu_present_overlay(NULL, 0, 0, 0, 0, 0, 0);' in poll, 'closing the panel removes the overlay')

need('void gpu_present_overlay(' in gh, 'overlay declared')
draw = body(gp, 'static int present_draw(ID3D11ShaderResourceView *source')
need(draw.index('ID3D11DeviceContext_Draw(s_ctx, 3, 0);') < draw.index('if (s_ovl_on && s_ovl_srv)')
     < draw.index('IDXGISwapChain_Present'), 'overlay drawn after the frame, before Present')
need('s_ovl_box[2] * (float)pic.width' in draw, 'overlay scales with the picture')
shut = body(gp, 'void gpu_present_shutdown(void)')
need('ID3D11Texture2D_Release(s_ovl)' in shut, 'overlay released at shutdown')
print(f'PASS: window keys from the key state; F2 panel on both presenters ({checks} checks)')
