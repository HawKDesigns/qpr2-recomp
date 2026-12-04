"""Verify real FIFO fences can complete before GPU pixels reach guest RAM."""
from pathlib import Path
import subprocess, tempfile

root = Path(__file__).resolve().parents[1]
base = root / 'tools/test_qpr2_fence_batch.py'
source = base.read_text()
namespace = {'__file__': str(base)}
exec(compile(source[:source.index('\nwith tempfile.TemporaryDirectory(')], str(base), 'exec'), namespace)
k = namespace['k']
fixture = namespace['fixture']
fixture = fixture.replace(
    'assert(!g.active && !g.pending_count && !g.queued_count && !g.readback_failed);',
    'assert(!g.queued_count && !g.readback_failed);', 1)
fixture = fixture[:fixture.index('int main(int argc,char **argv)')] + r'''
static int scaled_software_main(unsigned scale){
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);
 setenv("RECOMP_RASTER_THREADS","1",1);
 char scale_value[2]={(char)('0'+scale),0};setenv("RECOMP_RENDER_SCALE",scale_value,1);
 native_supported=1;coverage_tier=3;
 assert(nv_gpu_available() && g.scaled.scale==scale);
 setup(1);
 s_gpu.pitch=640*4;s_gpu.clip_w=640;s_gpu.clip_h=480;s_gpu.control0=1u<<12;
 float *depth=zbuf_current(0);
 uint8_t *address=ram+0x80050000;
 uint32_t *frame=(uint32_t*)address;
 NvGpuState state={0};
 state.width=640;state.height=480;state.bpp=4;state.pitch=s_gpu.pitch;state.format=s_gpu.format;
 state.color_mask=s_gpu.color_mask;state.depth_available=state.depth_mask=1;state.control0=s_gpu.control0;
 NvGpuTri background=triangle(16);NvGpuTextureSource sources[4]={{0}};
 assert(nv_gpu_draw(&state,&background,1,address,depth,NV_ZBUF_W,sources)==1);
 gpu_finish();
 GpuScaledSnapshot *saved=gpu_scaled_find(address);
 assert(saved && saved->color_valid && saved->depth_valid && saved->gpu.buffer);
 /* The snapshot is on the GPU; its CPU copy is what software draws use. */
 assert(gpu_scaled_cpu_pixels(saved)==saved->pixels && saved->cpu_owner);
 unsigned width=640*scale,center=scale/2;
 size_t neighbor=scale;
 for(unsigned y=0;y<scale;y++)for(unsigned x=0;x<scale;x++)
  saved->pixels[y*width+x]=(GpuSurface){0xFFAACC40,0x42c80000};
 saved->pixels[center*width+center]=(GpuSurface){0xFF1122FF,0x41200000};
 saved->pixels[neighbor]=(GpuSurface){0xFF345678,0x42c80000};
 frame[0]=0xFF1122FF;depth[0]=10;

 /* The fixed-function software path blends a particle over the existing
  * subpixels even though the guest's saturated blue sample is unchanged. */
 s_gpu.blend_enable=1;s_gpu.blend_sfactor=1;s_gpu.blend_dfactor=1;
 s_gpu.color_mask=1;
 float a[2]={0,0},b[2]={1.1f,0},c[2]={0,1.1f};
 raster_triangle(a,b,c,0x00000040,NULL);
 assert(frame[0]==0xFF1122FF && !s_scaled_cpu.scale);
 assert(snapshot_presented_frame(s_gpu.color_offset,s_gpu.pitch,4,1) && s_completed_scale==scale);
 assert(s_completed_scaled[0]==0xFFAACC80 && s_completed_scaled[neighbor]==0xFF345678);
 assert(saved->pixels[0].depth_bits==0x42c80000);

 /* Force the transformed batch through software with color masked off.
  * A same-value guest depth write must still update covered subpixels. */
 s_gpu.color_mask=0;
 Nv2aVshOutput va={0},vb={0},vc={0};
 va.pos[2]=vb.pos[2]=vc.pos[2]=10;
 va.pos[3]=vb.pos[3]=vc.pos[3]=1;vb.pos[0]=vc.pos[1]=1.1f;
 s_xf_batch_active=1;
 raster_xf_triangle(&va,&vb,&vc);
 assert(s_xf_job_count==1);
 /* Reject the GPU submission by sampling the backbuffer itself. */
 s_gpu.texs[0]=(Texture){.offset=0x80050000,.valid=1,.width=640,.height=480,.pitch=2560,.color=0x12};
 s_xf_jobs[0].tri.textured=1;
 xf_flush_jobs();s_xf_batch_active=0;
 assert(depth[0]==10 && saved->pixels[0].depth_bits==0x41200000 && !s_scaled_cpu.scale);
 assert(saved->pixels[neighbor].depth_bits==0x42c80000);
 assert(snapshot_presented_frame(s_gpu.color_offset,s_gpu.pitch,4,1) && s_completed_scale==scale);
 assert(s_completed_scaled[0]==0xFFAACC80 && s_completed_scaled[neighbor]==0xFF345678);
 printf("PASS: %ux software particle blending and depth-only batches preserve scaled presentation\n",scale);
 return 0;
}

/* RECOMP_GPU_COMPLETION_ASYNC: a completion-only fence is released once its
 * commands are submitted. Everything that reads GPU results must still see
 * them, in order, and a blocking marker must still bound the run. */
static int async_main(void){
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);
 setenv("RECOMP_GPU_COMPLETION_TOKEN","1",1);
 setenv("RECOMP_GPU_COMPLETION_ASYNC","1",1);setenv("RECOMP_GPU_COMPLETION_ASYNC_MAX","2",1);
 setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","0",1);
 native_supported=1;coverage_tier=3;assert(nv_gpu_available() && g.native && g.completion.enabled);
 assert(g.completion.async_enabled && g.completion.async_limit==2);
 MEM(0x130000)=0x110000;
 assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 setup(1);draw();execute();
 unsigned flushes=context_flushes;
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,7);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==7 && g.active && g.completion.unpublished);
 assert(g.completion.waits==0 && g.completion.async_releases==1 && g.completion.async_forced==0);
 assert(context_flushes==flushes+1 && g.readbacks==0 && MEM(0x80050000)==0);
 nv2a_pb_exec_guest_access(0x80050000,4);
 assert(!g.active && !g.completion.unpublished && MEM(0x80050000)==0xFFFFFFFF);
 assert(g.completion.access_drains==1 && g.readbacks==1);
 puts("PASS: async fence releases with no marker Map; CPU target read still publishes exact pixels");
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,8);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==8 && g.active && MEM(0x80050000)==0);
 assert(g.completion.waits==0 && g.completion.async_releases==2);
 gpu_finish_named("flip");
 assert(!g.active && MEM(0x80050000)==0xFFFFFFFF && s_gpu.zpass_count);
 puts("PASS: flip after an async fence drains deferred pixels and visibility counters");
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,9);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==9 && g.completion.waits==1 && g.completion.async_forced==1);
 assert(g.completion.async_releases==2 && g.active && MEM(0x80050000)==0);
 puts("PASS: the third consecutive completion takes the blocking marker (limit 2)");
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,10);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==10 && g.completion.waits==1 && g.completion.async_releases==3);
 s_gpu.zpass_count=0;gpu_finish_named("visibility-report");
 assert(g.active && s_gpu.zpass_count && !MEM(0x80050000));
 gpu_finish_named("fixture-cleanup");
 puts("PASS: visibility report after an async fence reads the retained counters");
 /* Fence 10 was the first release since the forced marker, so fence 11 is
  * the second; the one after it is forced, and its Map fails: no release. */
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,11);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==11 && g.completion.waits==1);
 assert(g.completion.async_releases==4 && g.completion.async_forced==1);
 gpu_finish_named("fixture-cleanup");
 setup(1);draw();execute();
 fflush(NULL);pid_t child=fork();assert(child>=0);
 if(!child){nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,99);
  fail_next_map=1;nv2a_pb_exec_fifo_end();_exit(9);}
 int status;assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==4);
 assert(!MEM(0x80070000));          /* setup() cleared it; fence 99 never landed */
 gpu_finish_named("fixture-cleanup");
 puts("PASS: a failed forced marker Map still cannot release a guest fence");
 return 0;
}
/* RECOMP_GPU_REPORT_ASYNC: GET_REPORT copies the counters with no wait; the
 * executor writes the report when they arrive, with the same value as the
 * synchronous report, before any later completion and in report order. */
static void run_stream(void){
 for(unsigned i=0;i<used;i+=2)nv2a_pb_exec_method(0,stream[i]&0x1FFC,stream[i+1]);
 used=0;
}
static uint32_t report_run(int async){
 char value[2]={async?'1':'0',0};setenv("RECOMP_GPU_REPORT_ASYNC",value,1);s_report_async=-1;
 g.report_async.enabled=async;
 setup(1);MEM(0x80072008)=MEM(0x80072018)=0xFFFFFFFF;MEM(0x8007200C)=MEM(0x8007201C)=0xFFFFFFFF;
 uint64_t issued=g.report_async.issued;
 nv2a_pb_exec_fifo_begin();
 method(0x17C8,0);draw();method(0x17D0,0x72000);run_stream();
 if(async)/* Issued, not yet written: the slot still reads incomplete. */
  assert(g.report_async.issued==issued+1 && s_async_count==1 && MEM(0x8007200C)==0xFFFFFFFF);
 /* A second report of the same count includes the first's pixels. */
 s_gpu.depth_func=0x207;draw();run_stream();method(0x17D0,0x72010);run_stream();
 /* Issuing it polled the first, whose copy (on this mock) is complete. */
 if(async)assert(g.report_async.issued==issued+2 && s_async_count==1 && !MEM(0x8007200C) && MEM(0x8007201C)==0xFFFFFFFF);
 nv2a_pb_exec_fifo_end();
 /* The slice end reads counters that are ready. */
 assert(!s_async_count && !MEM(0x8007200C) && !MEM(0x8007201C));
 uint32_t first=MEM(0x80072008),second=MEM(0x80072018);
 assert(first && second==2*first);
 gpu_finish_named("fixture-cleanup");
 return first;
}
static int report_async_main(void){
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);
 setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","0",1);
 native_supported=1;coverage_tier=3;assert(nv_gpu_available() && g.native && g.report_only_enabled);
 MEM(0x130000)=0x110000;assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 uint32_t sync=report_run(0),async=report_run(1);
 assert(sync==async && g.report_async.read_ready>=2);
 puts("PASS: asynchronous visibility reports write the synchronous counts later, in order, accumulating within a count");
 /* A completion released after an outstanding report writes the report
  * first; the idle FIFO waits for a report that is 2 ms old. */
 setup(1);nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x17C8,0);draw();
 run_stream();
 MEM(0x8007200C)=0xFFFFFFFF;nv2a_pb_exec_method(0,0x17D0,0x72000);assert(s_async_count==1);
 nv2a_pb_exec_method(0,0x1D70,77);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==77 && !s_async_count && !MEM(0x8007200C) && MEM(0x80072008)==async);
 setup(1);nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x17C8,0);draw();
 run_stream();
 MEM(0x8007200C)=0xFFFFFFFF;nv2a_pb_exec_method(0,0x17D0,0x72000);assert(s_async_count==1);
 nv2a_pb_exec_fifo_end();assert(!s_async_count);
 /* Again, with the slice-end poll seeing nothing ready. */
 nv2a_pb_exec_fifo_begin();draw();run_stream();MEM(0x8007200C)=0xFFFFFFFF;
 nv2a_pb_exec_method(0,0x17D0,0x72000);assert(s_async_count==1);
 s_fifo_scope=0;s_async_reports[s_async_head].issued_ms=render_wall_ms()-5;
 nv2a_pb_exec_fifo_idle();
 assert(!s_async_count && !MEM(0x8007200C) && g.report_async.read_waited>=1);
 gpu_finish_named("fixture-cleanup");
 puts("PASS: an outstanding report is written before a later fence and when the idle FIFO has waited 2 ms");
 return 0;
}
int main(void){
 ram=mmap(NULL,0x84000000ull,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);
 assert(ram!=MAP_FAILED);g_memory_offset=(ptrdiff_t)ram;
 if(getenv("FIXTURE_SCALE"))return scaled_software_main((unsigned)atoi(getenv("FIXTURE_SCALE")));
 if(getenv("FIXTURE_ASYNC"))return async_main();
 if(getenv("FIXTURE_REPORT"))return report_async_main();
 assert(!getenv("RECOMP_GPU_COMPLETION_ASYNC"));
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);
 setenv("RECOMP_GPU_COMPLETION_TOKEN","1",1);
 setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","0",1);
 native_supported=1;coverage_tier=3;assert(nv_gpu_available() && g.native && g.completion.enabled);
 assert(!g.completion.async_enabled);           /* off unless requested */
 MEM(0x130000)=0x110000;
 assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,7);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==7 && g.active && g.completion.unpublished);
 assert(g.completion.waits==1 && g.readbacks==0 && MEM(0x80050000)==0);
 assert(!g.completion.async_releases && !g.completion.async_forced);
 nv2a_pb_exec_guest_access(0x80050000,4);
 assert(!g.active && !g.completion.unpublished && MEM(0x80050000)==0xFFFFFFFF);
 assert(g.completion.access_drains==1 && g.readbacks==1);
 puts("PASS: fence releases after GPU marker, CPU target read publishes exact pixels later");
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,8);nv2a_pb_exec_fifo_end();
 assert(g.active && MEM(0x80050000)==0);
 gpu_finish_named("flip");
 assert(!g.active && MEM(0x80050000)==0xFFFFFFFF && s_gpu.zpass_count);
 puts("PASS: flip drains deferred pixels and visibility counters");
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,9);nv2a_pb_exec_fifo_end();
 NvGpuState next=g.target;uint32_t other_color[256]={0};float other_depth[256]={0};
 assert(gpu_target(&next,(uint8_t*)other_color,other_depth,16)==1);
 assert(g.pending_count==1 && MEM(0x80050000)==0);
 NvGpuCount counts;assert(nv_gpu_sync_named(&counts,"fixture-target-switch")==1);
 assert(!g.pending_count && MEM(0x80050000)==0xFFFFFFFF && counts.zpass);
 puts("PASS: post-fence target switch retains ordered previous pixels and counters");
 setup(1);draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,10);nv2a_pb_exec_fifo_end();
 assert(g.active && !s_gpu.zpass_count && !MEM(0x80050000));
 gpu_finish_named("visibility-report");
 assert(g.active && s_gpu.zpass_count && !MEM(0x80050000));
 assert(nv_gpu_reset_report()==1);
 s_gpu.zpass_count=0;gpu_finish_named("visibility-report");assert(!s_gpu.zpass_count);
 gpu_finish_named("fixture-cleanup");
 puts("PASS: visibility report reads retained counters and ordered reset discards them");
 setup(1);draw();execute();assert(g.active);
 fflush(NULL);pid_t child=fork();assert(child>=0);
 if(!child){nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,99);
  fail_next_map=1;nv2a_pb_exec_fifo_end();_exit(9);}
 int status;assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==4);
 assert(!MEM(0x80070000));
 gpu_finish_named("fixture-cleanup");
 puts("PASS: failed marker Map cannot release a guest fence");
 g.completion.reuse_enabled=1;
 setup(1);draw();execute();
 uint64_t waits=g.completion.waits;
 for(unsigned value=11;value<=12;value++){
  nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,value);nv2a_pb_exec_fifo_end();
  assert(MEM(0x80070000)==value);
 }
 assert(g.completion.waits==waits+1 && g.completion.reused==1 && g.completion.unpublished);
 assert(MEM(0x80050000)==0);
 assert(nv_gpu_clear_depth(g.host_depth,g.depth_stride,42)==1);
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,13);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==13 && g.completion.waits==waits+2 && g.completion.reused==1);
 draw();execute();
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,14);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==14 && g.completion.waits==waits+3 && g.completion.reused==1);
 gpu_finish_named("flip");
 assert(MEM(0x80050000)==0xFFFFFFFF);
 nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,15);nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==15 && g.completion.waits==waits+4 && g.completion.reused==1);
 setup(1);draw();execute();
 fflush(NULL);child=fork();assert(child>=0);
 if(!child){
  nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,99);
  fail_next_map=1;nv2a_pb_exec_fifo_end();_exit(9);
 }
 assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==4);
 assert(!MEM(0x80070000));
 puts("PASS: consecutive fences reuse a confirmed marker; clears, draws and transfers require a fresh completion");
 return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='qpr2-completion-token-') as folder:
    temp = Path(folder)
    for name in ['windows.h', 'd3d11.h', 'd3d11_3.h', 'd3dcompiler.h', 'dxgi.h']:
        (temp/name).write_text('/* fixture API */\n')
    includes = ''.join('#include "'+str(k/name)+'"\n' for name in
                       ['nv2a_gpu_raster.c','nv2a_pb_exec.c','nv2a_pb_scan.c'])
    code = ''.join(namespace[name] for name in ['api','shim','fences','reader','wait_shim','wait_body'])
    code += includes + namespace['mock'] + namespace['ack_shim'] + fixture
    src = temp/'test.c'; exe = temp/'test'; src.write_text(code)
    subprocess.run(['gcc','-std=gnu11','-O1','-fsanitize=undefined,float-cast-overflow',
                    '-fno-sanitize-recover=all','-Werror=implicit-function-declaration',
                    '-Werror=incompatible-pointer-types','-ffunction-sections','-fdata-sections',
                    '-I'+str(temp),'-I'+str(root/'tools'),'-I'+str(k),
                    '-I'+str(root/'third_party/xboxrecomp/src'),str(src),
                    str(k/'nv2a_gpu_tiles.c'),str(k/'nv2a_vsh_interp.c'),
                    str(k/'nv2a_combiner.c'),'-Wl,--gc-sections','-pthread','-lm','-o',str(exe)],check=True)
    import os
    baseline = {key: value for key, value in os.environ.items() if not key.startswith('RECOMP_')}
    subprocess.run([str(exe)],cwd=temp,check=True,timeout=90,env=baseline)
    subprocess.run([str(exe)],cwd=temp,check=True,timeout=90,env=dict(baseline, FIXTURE_ASYNC='1'))
    subprocess.run([str(exe)],cwd=temp,check=True,timeout=90,env=dict(baseline, FIXTURE_REPORT='1'))
    for scale in ('2','3','4'):
        subprocess.run([str(exe)],cwd=temp,check=True,timeout=90,env=dict(baseline, FIXTURE_SCALE=scale))
