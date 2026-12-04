"""Phase 0 X4 (render-stall watchdog) and X5 (per-scene method histogram).

1. The watchdog's decision logic on synthetic probe times (C, built here).
2. The watchdog thread compiles on Linux with the hooks on, and every hook
   header compiles to nothing with them off (the D3D11-shim fixtures).
3. The hooks sit where the dump needs them: around each FIFO slice, around
   each blocking readback Map the executor can wait on (start-up self-tests
   excepted), and on every return path of the guest fence wait.
4. The executor's histogram is split by scene and reported with the tags the
   research library reads (`runs stall`, `runs methods`).
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
rt = root / 'third_party/xboxrecomp'
k = rt / 'src/kernel'
checks = 0


def need(ok, what):
    global checks
    if not ok:
        raise SystemExit('FAIL: ' + what)
    checks += 1


with tempfile.TemporaryDirectory(prefix='qpr2-stall-') as d:
    exe = Path(d) / 'decide'
    subprocess.run(['gcc', '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I' + str(k), str(root / 'tools/test_qpr2_stall_watch.c'),
                    '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=30)
    # The thread itself, with the hooks on (Linux host primitives).
    subprocess.run(['gcc', '-std=gnu11', '-c', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-DNV2A_STALL_WATCH=1', '-I' + str(k), '-I' + str(rt / 'src'),
                    str(k / 'nv2a_stall_watch.c'), '-o', str(Path(d) / 'w.o')], check=True)
    # Hooks off: every inline stub compiles and warns about nothing.
    probe = Path(d) / 'off.c'
    probe.write_text('#include "nv2a_stall_watch.h"\nstatic void f(FILE *o){(void)o;}\n'
                     'int main(void){nv_stall_register(0,f);nv_stall_slice_begin(1,2);nv_stall_method(0,4);'
                     'nv_stall_stage_enter("x",1);nv_stall_stage_leave();nv_stall_slice_end();'
                     'nv_stall_fence_begin(1,2,3);nv_stall_fence_end();return 0;}\n')
    subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I' + str(k), str(probe),
                    '-o', str(Path(d) / 'off')], check=True)
need(True, 'decision, thread compile, hooks-off compile')

scan = (k / 'nv2a_pb_scan.c').read_text()
fifo = scan[scan.index('uint32_t nv2a_pb_execute_fifo('):]
fifo = fifo[:fifo.index('\n}\n')]
need(fifo.index('nv_stall_slice_begin(get,put);') < fifo.index('nv2a_pb_exec_fifo_begin()')
     < fifo.index('nv2a_pb_exec_fifo_end_continue(') < fifo.index('nv_stall_slice_end();'),
     'slice hooks bracket the executor begin/end')
need(scan.count('nv_stall_method(subch,method);') == 2, 'method published by the per-word and bulk paths')

raster = (k / 'nv2a_gpu_raster.c').read_text()
scale = (k / 'nv2a_gpu_render_scale.inc').read_text()
selftests = ('gpu_depth_handoff_selftest', 'gpu_selftest_capture')


def function_of(text, at):
    head = text.rfind('\nstatic ', 0, at)
    other = text.rfind('\nint ', 0, at)
    start = max(head, other)
    return text[start:text.index('(', start)]


for name, text in (('raster', raster), ('render scale', scale)):
    for m in re.finditer(r'ID3D11DeviceContext_Map\(g\.context,[^;]*?D3D11_MAP_READ,0,', text):
        fn = function_of(text, m.start())
        need(any(s in fn for s in selftests), f'{name}: unwatched blocking Map in{fn}')
# One definition plus ten call sites in the raster, two in render scale.
need(raster.count('gpu_map_watched(') - 1 + scale.count('gpu_map_watched(') == 12,
     'every runtime readback Map is watched')
need('nv_stall_register(NV_STALL_SLOT_GPU,gpu_stall_describe);' in raster, 'renderer describer registered')

bridge = (k / 'kernel_bridge.c').read_text()
wait = bridge[bridge.index('int xbox_KeWaitGuestFence('):]
wait = wait[:wait.index('\n}\n')]
# Two argument checks return before the loop; one success and one host
# failure return inside it, and those two must clear the probe.
need(wait.count('return 1;') == 1 and wait.count('return 0;') == 3, 'fence wait return paths as reviewed')
loop = wait[wait.index('for (;;)'):]
need(loop.count('return 0;') == 1, 'one failure return inside the loop')
need(wait.count('if (stall_watched) nv_stall_fence_end();') == 2, 'fence end on both returns after a wait')
need(wait.index('nv_stall_fence_begin(') > wait.index('if ((uint32_t)(issued-requested)>=(uint32_t)(issued-completed))'),
     'fence begin only once the fence is known pending')

exe_c = (k / 'nv2a_pb_exec.c').read_text()
need('uint32_t by_phase[PB_EXEC_PHASES]; } PbUnhandled;' in exe_c, 'histogram rides in the ranked record')
need(exe_c.count('by_phase[unhandled_phase()]') == 3, 'every note_unhandled path counts the scene')
need('[PB-METHOD-HIST] phase=%s method=%04X count=%u last=%08X' in exe_c, 'X5 line format')
need(exe_c.count('nv_stall_register(NV_STALL_SLOT_EXEC,pb_exec_stall_describe);') == 2,
     'executor describer in both builds')
# The last scene played reaches the log: at exit, and the current scene every
# minute (the first build printed a scene only when it was left).
need(exe_c.count('nv_stall_register(NV_STALL_SLOT_EXIT,pb_exec_exit_report);') == 2,
     'exit histogram registered in both builds')
need('if(reports%12==0)unhandled_phase_print(stderr,phase,phase+1);' in exe_c, 'current scene every minute')
need('[PB-METHOD-HIST-END] methods=%d' in exe_c, 'exit marker')
watch_c = (k / 'nv2a_stall_watch.c').read_text()
need('recomp_exit_hook_add(stall_exit_report)' in watch_c, 'exit report hooked')
hook_c = (rt / 'src/platform/recomp_exit_hook.c').read_text()
need('int recomp_exit_hook_add(recomp_exit_hook_fn fn)' in hook_c and 's_extra[i]' in hook_c,
     'exit hooks can be added beside the one set')
trace_h = (rt / 'src/platform/frame_trace.h').read_text()
need(trace_h.count('xbox_frame_trace_phase(void)') == 2, 'phase accessor and its stub')

cmake = (k / 'CMakeLists.txt').read_text()
need('nv2a_stall_watch.c' in cmake and 'NV2A_STALL_WATCH=1' in cmake, 'kernel library builds the watchdog')
env = (rt / 'docs/runtime/environment-variables.md').read_text()
need('`RECOMP_STALL_WATCHDOG_MS=N`' in env and '[PB-METHOD-HIST]' in env, 'setting and tag documented')
print(f'PASS: stall watchdog and method histogram ({checks} checks)')
