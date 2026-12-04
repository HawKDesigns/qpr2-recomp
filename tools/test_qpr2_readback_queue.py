"""Production D3D/FIFO dependency tests for queued native target copies.

This uses a strict D3D API shim and shared scalar pixels, not a Windows GPU.
"""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
fence_test = root / "tools/test_qpr2_fence_batch.py"
source = fence_test.read_text()
ns = {"__file__": str(fence_test)}
# Reuse fixture declarations; omit its compiler/runner block.
exec(compile(source[:source.index("with tempfile.TemporaryDirectory(")], str(fence_test), "exec"), ns)
api = ns["api"]
api = api.replace("static HRESULT ID3D11Device_CreateBuffer(", "static unsigned queued_maps, all_maps, copy_calls, fail_queued_map_at, fail_staging_bytes, fail_shared_bytes, snapshot_copies;\nstatic int corrupt_queued_copy;\nstatic int fixture_is_queued(ID3D11Resource*);\nstatic HRESULT ID3D11Device_CreateBuffer(", 1)
api = api.replace("(void)d;++buffer_creates;", "(void)d;++buffer_creates;if(fail_staging_bytes && s->Usage==D3D11_USAGE_STAGING && s->ByteWidth==fail_staging_bytes)return -1;if(fail_shared_bytes && s->ByteWidth==fail_shared_bytes && s->BindFlags==(D3D11_BIND_SHADER_RESOURCE|D3D11_BIND_UNORDERED_ACCESS))return -1;", 1)
api = api.replace("(void)c;assert(dst->desc.ByteWidth==src->desc.ByteWidth);", "(void)c;if(dst->desc.Usage==D3D11_USAGE_STAGING)++copy_calls;else if(dst->desc.StructureByteStride==8)++snapshot_copies;assert(dst->desc.ByteWidth==src->desc.ByteWidth);", 1)
api = api.replace("memcpy(dst->data,src->data,src->desc.ByteWidth);", "memcpy(dst->data,src->data,src->desc.ByteWidth);if(corrupt_queued_copy && fixture_is_queued(dst))dst->data[0]^=0x80;", 1)
api = api.replace("(void)c;if(fail_next_map)", "(void)c;++all_maps;if(fixture_is_queued(b) && ++queued_maps==fail_queued_map_at)return -1;if(fail_next_map)", 1)
fixture = r'''
static int fixture_is_queued(ID3D11Resource *buffer){
 for(unsigned i=0;i<NV_GPU_PENDING_READBACKS;i++)if(buffer==g.pending[i].surface || buffer==g.pending[i].stats)return 1;
 return 0;
}
static uint32_t colors_at(unsigned i){return 0x80090000u+i*0x10000u;}
static float queue_depths[8][256];
static NvGpuState queue_state;
static NvGpuTri queue_tri;
static NvGpuTextureSource empty_sources[4];
static void reset_queue(void){
 NvGpuCount ignored;assert(nv_gpu_sync(&ignored)==1);
 memset(&queue_state,0,sizeof queue_state);queue_state.width=queue_state.height=16;
 queue_state.pitch=64;queue_state.bpp=4;queue_state.format=0x128;queue_state.color_mask=0x01010101;
 queue_state.depth_available=queue_state.depth_test=queue_state.depth_mask=queue_state.zpass_enable=1;queue_state.depth_func=0x203;
 queue_tri=triangle(16);
 for(unsigned i=0;i<8;i++){memset(ram+colors_at(i),0,1024);for(unsigned at=0;at<256;at++)queue_depths[i][at]=100;}
 all_maps=queued_maps=copy_calls=snapshot_copies=0;
}
static void draw_target(unsigned i){assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(i),queue_depths[i],16,empty_sources)==1);}
static void tint(uint32_t argb){
 for(unsigned k=0;k<3;k++){queue_tri.v[k].d0[0]=((argb>>16)&255)/255.0f;queue_tri.v[k].d0[1]=((argb>>8)&255)/255.0f;queue_tri.v[k].d0[2]=(argb&255)/255.0f;queue_tri.v[k].d0[3]=(argb>>24)/255.0f;}
}
static int palette_decode(void *opaque,uint32_t face,uint32_t x,uint32_t y,uint32_t *out){
 (void)face;const uint8_t *indices=opaque;*out=MEM(colors_at(0)+indices[y*16+x]*4);return 1;
}
static void check_readonly_depth(NvGpuCount *count){
 /* These cases check the shared-depth drain itself; the depth handoff that
  * replaces it is compared against it separately. */
 int handoff=g.handoff.enabled;g.handoff.enabled=0;
 for(unsigned fast=0;fast<2;fast++)for(unsigned bpp=2;bpp<=4;bpp+=2){
  reset_queue();g.fast_pending_access=fast;
  queue_state.depth_mask=0;queue_state.bpp=bpp;queue_state.pitch=16*bpp;
  queue_state.format=bpp==2?0x121:0x128;
  tint(0xFFFF0000);draw_target(0);
  assert(nv_gpu_submit()==1 && !g.readonly_depth.written);
  tint(0xFF00FF00);
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[0],16,empty_sources)==1);
  assert(!all_maps && g.pending_count==1 && !g.pending[0].publish_depth && !MEM(colors_at(0)));
  /* CPU depth changes between submission and publication must survive the
   * old snapshot. A subsequent GPU depth write still takes precedence. */
  queue_depths[0][0]=50;
  assert(gpu_pending_drain() && queue_depths[0][0]==50);
  assert(MEM(colors_at(0))==(bpp==2?0xF800F800:0xFFFF0000));
  queue_state.depth_mask=1;
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[0],16,empty_sources)==1);
  queue_state.depth_mask=0;all_maps=0;
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(2),queue_depths[0],16,empty_sources)==1);
  assert(all_maps==2 && !g.pending_count && queue_depths[0][0]==10);
  assert(nv_gpu_sync(count)==1 && queue_depths[0][0]==10);
 }
 reset_queue();queue_state.depth_mask=0;draw_target(0);
 assert(gpu_clear(0,0,16,16,2,0,40)==1);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[0],16,empty_sources)==1);
 assert(all_maps==2 && !g.pending_count && queue_depths[0][0]==40);
 assert(nv_gpu_sync(count)==1);
 reset_queue();queue_state.depth_mask=0;
 float *alias_depth=(float*)(ram+colors_at(0));
 for(unsigned i=0;i<256;i++)alias_depth[i]=100;
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),alias_depth,16,empty_sources)==1);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),alias_depth,16,empty_sources)==1);
 assert(all_maps==2 && !g.pending_count && alias_depth[0]==100);
 assert(nv_gpu_sync(count)==1 && g.readonly_depth.shared_binds==4);
 /* An exact resume can inherit depth written by the retired snapshot. */
 reset_queue();draw_target(0);draw_target(1);queue_state.depth_mask=0;draw_target(0);
 assert(g.resume.active && g.resume.retire_pixels && g.readonly_depth.written && !all_maps);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(2),queue_depths[0],16,empty_sources)==1);
 assert(all_maps && !g.pending_count && queue_depths[0][0]==10);
 assert(nv_gpu_sync(count)==1);
 g.handoff.enabled=handoff;
}
static void check_depth_clear_retirement(void){
 NvGpuCount count, reference_count;
 float depth[16*24], expected[16*24];
 for(unsigned opt_in=0;opt_in<2;opt_in++){
  reset_queue();
  g.depth_clear.enabled=opt_in;
  for(unsigned i=0;i<16*24;i++)depth[i]=100;
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),depth,24,empty_sources)==1);
  draw_target(1);
  assert(g.pending_count==1 && g.pending[0].publish_depth && !all_maps);
  /* A smaller clear cannot retire the full older extent. */
  assert(nv_gpu_retire_depth_on_clear(depth,24,8,100)==0);
  assert(g.pending[0].publish_depth && g.pending[0].baseline_valid);
  assert(nv_gpu_retire_depth_on_clear(depth,24,16,100)==(int)opt_in);
  if(!opt_in)assert(gpu_pending_drain());
  else assert(g.pending_count==1 && !g.pending[0].publish_depth && !g.pending[0].baseline_valid &&
              g.pending[0].has_stats && !all_maps);
  for(unsigned i=0;i<16*24;i++)depth[i]=100;
  /* Switch to a different extent/layout over the same depth cache. Verify
   * the old color survives and the later depth is clipped to the new extent. */
  queue_state.width=queue_state.height=8;queue_state.pitch=32;queue_state.format=0x03030228;
  queue_tri=triangle(8);tint(0xFF123456);
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(2),depth,24,empty_sources)==1);
  if(opt_in)assert(g.pending_count==2 && !all_maps);
  assert(nv_gpu_sync(&count)==1 && count.zpass>0);
  assert(MEM(colors_at(0))==0xFFFFFFFF && MEM(colors_at(2))==0xFF123456);
  assert(depth[0]==10 && depth[8]==100 && depth[8*24]==100);
  if(!opt_in){memcpy(expected,depth,sizeof expected);reference_count=count;}
  else {
   assert(!memcmp(expected,depth,sizeof expected));
   assert(count.zpass==reference_count.zpass && count.depth_fail==reference_count.depth_fail &&
          count.pixels==reference_count.pixels);
  }
 }
 reset_queue();g.depth_clear.enabled=1;
 float *alias=(float*)(ram+colors_at(0));
 for(unsigned i=0;i<256;i++)alias[i]=100;
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,(uint8_t*)alias,alias,16,empty_sources)==1);
 draw_target(1);
 assert(!nv_gpu_retire_depth_on_clear(alias,16,16,100) && g.pending[0].publish_depth);
 assert(nv_gpu_sync(&count)==1);
 reset_queue();
 draw_target(0);draw_target(1);
 /* The active and pending target can share the cache after an exact resume
  * or a prior full clear. Exercise the active GPU clear before retirement. */
 g.host_depth=queue_depths[0];
 assert(nv_gpu_retire_depth_on_clear(queue_depths[0],16,16,42)==1 && !all_maps);
 for(unsigned i=0;i<256;i++)queue_depths[0][i]=42;
 assert(nv_gpu_sync(&count)==1 && queue_depths[0][0]==42);
 assert(MEM(colors_at(0))==0xFFFFFFFF && MEM(colors_at(1))==0xFFFFFFFF && count.zpass>0);
 /* Drive the actual guest CLEAR_SURFACE path and a guest fence. The active
  * target uses a separate depth cache. Its color and the older color are
  * visible at the same fence boundary as before. */
 setup(1);reset_queue();release_count=0;
 MEM(0x130000)=0x110000;
 assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 float *guest_depth=zbuf_current(1);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),guest_depth,NV_ZBUF_W,empty_sources)==1);
 draw_target(1);
 nv2a_pb_exec_method(0,NV097_CLEAR_SURFACE,1);
 assert(g.pending_count==1 && !g.pending[0].publish_depth && !all_maps && guest_depth[0]==0);
 nv2a_pb_exec_fifo_begin();
 nv2a_pb_exec_method(0,0x1D70,91);
 assert(MEM(0x80070000)==0);
 nv2a_pb_exec_fifo_end();
 assert(MEM(0x80070000)==91 && guest_depth[0]==0);
 assert(MEM(colors_at(0))==0xFFFFFFFF && MEM(colors_at(1))==0xFFFFFFFF);
 puts("PASS: full-depth clear retires only superseded depth; different extents match baseline; color, visibility and aliases are preserved");
}
/* RECOMP_GPU_MIRRORED_DEPTH_CLEAR: the Dunes1 render-to-texture sequence.
 * Target A writes depth, the guest clears Z (GPU clear of A plus the CPU
 * clear of the whole cache), A draws color with depth test ALWAYS and writes
 * off, then target B binds over the same cache. With the mirror A's readback
 * publishes color only, so binding B maps nothing; without it, B drains A.
 * Final color, depth and visibility must match bit for bit. Clears that
 * cannot be mirrored (a pending depth publication into the cache) keep the
 * drain. */
static void mirror_sequence(unsigned mirror,unsigned *maps_at_bind,uint32_t *colors,float *depth,NvGpuCount *count){
 setup(1);reset_queue();g.depth_mirror.enabled=mirror;
 float *guest_depth=zbuf_current(1);
 for(unsigned i=0;i<NV_ZBUF_W*16;i++)guest_depth[i]=100;
 tint(0xFF102030);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),guest_depth,NV_ZBUF_W,empty_sources)==1);
 nv2a_pb_exec_method(0,NV097_CLEAR_SURFACE,1);       /* Z only */
 assert(g.readonly_depth.written==!mirror && guest_depth[0]==guest_depth[NV_ZBUF_W*NV_ZBUF_H-1]);
 queue_state.depth_mask=0;queue_state.depth_func=0x207;tint(0xFF405060);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),guest_depth,NV_ZBUF_W,empty_sources)==1);
 queue_state.depth_mask=1;tint(0xFF708090);all_maps=0;
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),guest_depth,NV_ZBUF_W,empty_sources)==1);
 *maps_at_bind=all_maps;
 if(mirror)assert(g.pending_count==1 && !g.pending[0].publish_depth && g.depth_mirror.clears==1);
 else assert(!g.pending_count);
 assert(nv_gpu_sync(count)==1);
 colors[0]=MEM(colors_at(0));colors[1]=MEM(colors_at(1));
 for(unsigned y=0;y<16;y++)memcpy(depth+y*16,guest_depth+(size_t)y*NV_ZBUF_W,16*sizeof(float));
}
static void check_depth_mirror(void){
 unsigned maps[2];uint32_t colors[2][2];float depth[2][256];NvGpuCount counts[2];
 g.handoff.enabled=0;   /* compares the mirror with the plain shared-depth drain */
 for(unsigned mirror=0;mirror<2;mirror++)mirror_sequence(mirror,&maps[mirror],colors[mirror],depth[mirror],&counts[mirror]);
 assert(maps[0]>0 && maps[1]==0);
 assert(!memcmp(colors[0],colors[1],sizeof colors[0]) && colors[1][0]==0xFF405060 && colors[1][1]==0xFF708090);
 assert(!memcmp(depth[0],depth[1],sizeof depth[0]));
 assert(counts[0].zpass==counts[1].zpass && counts[0].pixels==counts[1].pixels &&
        counts[0].depth_fail==counts[1].depth_fail);
 /* A pending depth publication into the same cache blocks the mirror. */
 setup(1);reset_queue();g.depth_mirror.enabled=1;g.depth_clear.enabled=0;
 float *guest_depth=zbuf_current(1);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),guest_depth,NV_ZBUF_W,empty_sources)==1);
 queue_state.width=queue_state.height=8;queue_state.pitch=32;queue_tri=triangle(8);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),guest_depth,NV_ZBUF_W,empty_sources)==1);
 assert(!g.pending_count);                            /* shared cache: drained */
 queue_state.width=queue_state.height=16;queue_state.pitch=64;queue_tri=triangle(16);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(2),queue_depths[2],16,empty_sources)==1);
 assert(g.pending_count==1 && g.pending[0].publish_depth && g.pending[0].host_depth==guest_depth);
 /* Pretend the active target shares the cache (as after a resume) so that
  * only the pending publication can reject the mirror. */
 g.host_depth=guest_depth;g.depth_stride=NV_ZBUF_W;g.readonly_depth.written=1;
 uint64_t rejected=g.depth_mirror.rejected;
 gpu_depth_mirror_after_clear(guest_depth,NV_ZBUF_W,NV_ZBUF_H);
 assert(g.depth_mirror.rejected==rejected+1 && g.readonly_depth.written);
 g.pending[0].publish_depth=0;
 gpu_depth_mirror_after_clear(guest_depth,NV_ZBUF_W,NV_ZBUF_H);
 assert(g.depth_mirror.rejected==rejected+1 && !g.readonly_depth.written);
 g.pending[0].publish_depth=1;g.host_depth=queue_depths[2];g.depth_stride=16;
 NvGpuCount ignored;assert(nv_gpu_sync(&ignored)==1);
 /* Color clear retirement: only a full-channel clear covering the queued
  * version's dirty rectangle in the identical layout retires it. */
 reset_queue();g.depth_mirror.enabled=1;queue_state.depth_mask=0;
 draw_target(0);draw_target(1);
 assert(g.pending_count==1 && g.pending[0].publish_surface && !g.pending[0].publish_depth);
 NvGpuState other=queue_state;other.pitch=128;
 assert(nv_gpu_retire_color_on_clear(&queue_state,ram+colors_at(0),0,0,8,16,NULL)==0);
 assert(nv_gpu_retire_color_on_clear(&other,ram+colors_at(0),0,0,16,16,NULL)==0);
 assert(g.pending[0].publish_surface);
 assert(nv_gpu_retire_color_on_clear(&queue_state,ram+colors_at(0),0,0,16,16,NULL)==1);
 assert(!g.pending[0].publish_surface && !g.pending[0].serial && g.pending_count==1);
 MEM(colors_at(0))=0x12345678;           /* the CPU clear the caller performs */
 assert(nv_gpu_sync(&ignored)==1 && MEM(colors_at(0))==0x12345678);
 /* A queued depth publication needs the Z clear of that same cache. */
 reset_queue();g.depth_mirror.enabled=1;draw_target(0);draw_target(1);
 assert(g.pending[0].publish_depth);
 assert(nv_gpu_retire_color_on_clear(&queue_state,ram+colors_at(0),0,0,16,16,NULL)==0);
 assert(nv_gpu_retire_color_on_clear(&queue_state,ram+colors_at(0),0,0,16,16,queue_depths[1])==0);
 assert(nv_gpu_retire_color_on_clear(&queue_state,ram+colors_at(0),0,0,16,16,queue_depths[0])==1);
 assert(nv_gpu_sync(&ignored)==1);
 puts("PASS: mirrored depth clear skips the target-switch drain with identical color, depth and visibility; pending depth publications still block it; color clears retire only fully overwritten versions");
}
/* The Dunes1 race frame from a November 19 method trace, through the real
 * executor: 256x256 pass A (clear, depth ALWAYS, no writes), 640x480 pass
 * (clear, depth writes), 256x256 pass B (no clear, depth ALWAYS with
 * writes), the main 640x480 pass (clear, depth writes), a 128x128 pass on
 * its own depth buffer and the 640x480 HUD. Both 256 passes and the 640
 * passes share one depth buffer. Reports drains by origin, resumes and
 * Maps per frame, and the completed bytes for comparison. */
enum{F_C640=0x200000,F_C256A=0x600000,F_C256B=0x680000,F_C128=0x700000,F_ZMAIN=0x2DC000,F_Z128=0x710000};
static void frame_surface(uint32_t color,uint32_t zeta,unsigned w,unsigned h,unsigned pitch){
 method(NV097_SET_SURFACE_CLIP_HORIZONTAL,w<<16);method(NV097_SET_SURFACE_CLIP_VERTICAL,h<<16);
 method(NV097_SET_SURFACE_PITCH,pitch|(pitch<<16));method(NV097_SET_SURFACE_COLOR_OFFSET,color);
 method(0x0214,zeta);method(NV097_SET_SURFACE_FORMAT,0x128);
}
static void frame_depth(uint32_t func,uint32_t mask){method(0x030C,1);method(0x0354,func);method(0x035C,mask);}
static void frame_clear(uint32_t color){method(0x1D8C,0xFFFFFF00);method(NV097_SET_COLOR_CLEAR_VALUE,color);method(NV097_CLEAR_SURFACE,0xF3);}
static void dunes_frame(unsigned frames,unsigned mirror,unsigned retire,uint64_t *drains,uint64_t *restores,uint32_t *digest){
 setup(1);g.depth_mirror.enabled=mirror;g.depth_clear.enabled=retire;
 uint64_t base[6]={0},rest=g.resume.restores;
 for(unsigned o=0;o<6;o++)for(unsigned s=0;s<4;s++)base[o]+=g.dependency_source[o][s].drains;
 for(unsigned f=0;f<frames;f++){
  frame_surface(F_C256A,F_ZMAIN,256,256,1024);frame_clear(0);frame_depth(0x207,0);draw();draw();
  frame_surface(F_C640,F_ZMAIN,640,480,2560);frame_clear(0);frame_depth(0x203,1);draw();draw();
  frame_surface(F_C256B,F_ZMAIN,256,256,1024);frame_depth(0x207,1);draw();
  frame_surface(F_C640,F_ZMAIN,640,480,2560);frame_clear(0xFF4C4C4C);frame_depth(0x203,1);draw();draw();draw();
  frame_surface(F_C128,F_Z128,128,128,512);frame_clear(0);frame_depth(0x203,1);draw();
  frame_surface(F_C640,F_ZMAIN,640,480,2560);frame_depth(0x207,0);draw();
  execute();
 }
 NvGpuCount ignored;assert(nv_gpu_sync(&ignored)==1);
 for(unsigned o=0;o<6;o++){uint64_t n=0;for(unsigned s=0;s<4;s++)n+=g.dependency_source[o][s].drains;drains[o]=n-base[o];}
 *restores=g.resume.restores-rest;
 uint32_t h=2166136261u;const uint8_t *bytes[4]={ram+0x80000000u+F_C640,ram+0x80000000u+F_C256A,ram+0x80000000u+F_C256B,ram+0x80000000u+F_C128};
 const size_t lengths[4]={2560u*480,1024u*256,1024u*256,512u*128};
 for(unsigned i=0;i<4;i++)for(size_t k=0;k<lengths[i];k++)h=(h^bytes[i][k])*16777619u;
 s_gpu.zeta_offset=F_ZMAIN;const float *z=zbuf_current(0);assert(z);
 for(size_t k=0;k<(size_t)NV_ZBUF_W*480;k++){uint32_t v;memcpy(&v,z+k,4);h=(h^v)*16777619u;}
 *digest=h;
}
static void check_dunes_frame(void){
 static const char *names[6]={"guest-access","guest-read","target-color","target-depth","texture-raw","texture-palette"};
 uint64_t drains[2][6],restores[2];uint32_t digest[2];
 for(unsigned retire=0;retire<2;retire++){
 for(unsigned mirror=0;mirror<2;mirror++){
  dunes_frame(6,mirror,retire,drains[mirror],&restores[mirror],&digest[mirror]);
  printf("[DUNES-FRAME] depth_clear_retire=%u mirror=%u restores=%llu",retire,mirror,(unsigned long long)restores[mirror]);
  for(unsigned o=0;o<6;o++)if(drains[mirror][o])printf(" %s=%llu",names[o],(unsigned long long)drains[mirror][o]);
  printf(" digest=%08X\n",digest[mirror]);fflush(stdout);
 }
 assert(digest[0]==digest[1]);
 uint64_t total[2]={0,0};for(unsigned m=0;m<2;m++)for(unsigned o=0;o<6;o++)total[m]+=drains[m][o];
 /* The replay's six frames: about four drains per frame without the
  * switch, one with it, and the exact resume of the main target kept. */
 assert(total[1]*3<=total[0] && restores[1]>=restores[0]);
 }
 puts("PASS: Dunes1 frame replay matches with and without the mirrored depth clear");
}
int main(int argc,char **argv){
 const char *mode=argc>1?argv[1]:"default";
 ram=mmap(NULL,0x84000000ull,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);assert(ram!=MAP_FAILED);g_memory_offset=(ptrdiff_t)ram;
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);setenv("RECOMP_GPU_FENCE_BATCH","1",1);setenv("RECOMP_GPU_SLICE_PIPELINE","0",1);
 setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS",(!strcmp(mode,"quiet") || !strcmp(mode,"report-queued"))?"0":"1",1);
 setenv("RECOMP_GPU_READONLY_DEPTH",(!strcmp(mode,"readonly-depth") || !strcmp(mode,"depth-mirror") || !strncmp(mode,"dunes-frame",11))?"1":"0",1);
 const int rotate=!strcmp(mode,"rotation") || !strcmp(mode,"rotation-eager");
 setenv("RECOMP_GPU_ROTATE_SURFACES",rotate?"1":"0",1);
 if(!strcmp(mode,"rotation-eager"))setenv("RECOMP_GPU_DEFER_READBACK","0",1);
 if(!strcmp(mode,"disabled"))setenv("RECOMP_GPU_READBACK_QUEUE","0",1);else unsetenv("RECOMP_GPU_READBACK_QUEUE");
 /* The modes below were written for a four-target queue drained whole at
  * capacity; drain-oldest checks the default eight-deep, oldest-half drain. */
 if(!strcmp(mode,"drain-oldest")){setenv("RECOMP_GPU_PENDING_DEPTH","4",1);setenv("RECOMP_GPU_PENDING_DRAIN_OLDEST","1",1);}
 else if(!strcmp(mode,"dunes-frame-deep")){unsetenv("RECOMP_GPU_PENDING_DEPTH");unsetenv("RECOMP_GPU_PENDING_DRAIN_OLDEST");mode="dunes-frame";}
 else{setenv("RECOMP_GPU_PENDING_DEPTH","4",1);setenv("RECOMP_GPU_PENDING_DRAIN_OLDEST","0",1);}
 if(!strcmp(mode,"gate-corrupt"))corrupt_queued_copy=1;
 if(!strcmp(mode,"gate-map"))fail_queued_map_at=1;
 native_supported=1;coverage_tier=3;
 int ready=nv_gpu_available();
 if(!strcmp(mode,"gate-map")){assert(!ready && s_startup==3 && !g.pending_count && !g.host_color && !g.host_depth);puts("PASS: queued startup Map failure prevents hardware readiness and drops all private stack destinations");return 0;}
 assert(ready && g.native);
 if(!strcmp(mode,"gate-corrupt")){assert(!g.readback_queue && !g.pending_count);puts("PASS: corrupted queued startup copies reject only this optimization and retain validated synchronous hardware");return 0;}
 if(!strcmp(mode,"depth-clear-retire")){check_depth_clear_retirement();return 0;}
 if(!strcmp(mode,"depth-mirror")){check_depth_mirror();return 0;}
 if(!strcmp(mode,"dunes-frame")){check_dunes_frame();return 0;}
 reset_queue();
 if(!strcmp(mode,"flip-pipeline")){
  /* A pipelined flip publishes only what the previous flip queued and queues
   * the current target without a Map; a guest read of the newer frame still
   * drains exactly; turned off, the caller synchronizes as before. */
  assert(g.readback_queue && g.flip_pipeline.enabled);
  NvGpuCount count;
  tint(0xFF102030);draw_target(0);
  assert(nv_gpu_flip_queue(&count)==1 && !all_maps && g.pending_count==1 && g.pending[0].flip_mark && !g.active);
  assert(!MEM(colors_at(0)));
  tint(0xFF405060);draw_target(2);tint(0xFF708090);draw_target(1);
  assert(g.pending_count==2 && !all_maps);
  assert(nv_gpu_flip_queue(&count)==1);
  assert(MEM(colors_at(0))==0xFF102030 && !MEM(colors_at(2)) && !MEM(colors_at(1)));
  assert(g.pending_count==2 && !g.pending[0].flip_mark && g.pending[1].flip_mark && g.flip_pipeline.drained==1);
  unsigned maps=all_maps;assert(maps>0);
  assert(nv_gpu_guest_access(colors_at(1),4)==1);
  assert(!g.pending_count && MEM(colors_at(2))==0xFF405060 && MEM(colors_at(1))==0xFF708090);
  /* Nothing queued since: the next flip has nothing to publish or mark. */
  maps=all_maps;assert(nv_gpu_flip_queue(&count)==1 && !g.pending_count && all_maps==maps);
  /* A frame queued at one flip is published by the next. */
  tint(0xFFABCDEF);draw_target(3);assert(nv_gpu_flip_queue(&count)==1 && g.pending_count==1);
  assert(nv_gpu_flip_queue(&count)==1 && !g.pending_count && MEM(colors_at(3))==0xFFABCDEF);
  g.flip_pipeline.enabled=0;tint(0xFF010203);draw_target(4);
  assert(nv_gpu_flip_queue(&count)==0 && g.active && g.pending_count==0);
  assert(nv_gpu_sync(&count)==1 && MEM(colors_at(4))==0xFF010203);
  printf("PASS: pipelined flips publish the previous frame only (%llu flips, %llu drained), queue the current one without a Map, keep guest reads exact, and fall back when off\n",
    (unsigned long long)g.flip_pipeline.flips,(unsigned long long)g.flip_pipeline.drained);return 0;
 }
 if(!strcmp(mode,"report-queued")){
  /* A visibility report reads counters only: a queued frame without saved
   * counters stays queued and the report takes the counter-only path;
   * queued targets with counters publish first, in order. */
  NvGpuCount count;assert(g.report_shader && g.report_only_enabled && !g.native_diagnostics);
  queue_state.zpass_enable=0;tint(0xFF102030);draw_target(0);
  assert(nv_gpu_flip_queue(&count)==1 && g.pending_count==1 && !g.pending[0].has_stats);
  queue_state.zpass_enable=1;tint(0xFF405060);draw_target(1);
  uint64_t reports=g.report_only;
  assert(nv_gpu_sync_report(&count)==1 && g.report_only==reports+1 && count.zpass>0);
  assert(g.pending_count==1 && g.active && !MEM(colors_at(0)) && !MEM(colors_at(1)) && !g.report_drains);
  /* Counters saved with a queued target are part of the next report. */
  draw_target(1);tint(0xFF708090);draw_target(2);
  assert(g.pending_count==2 && !g.pending[0].has_stats && g.pending[1].has_stats);
  assert(nv_gpu_sync_report(&count)==1 && g.report_drains==1 && !g.pending_count && g.active);
  assert(MEM(colors_at(0))==0xFF102030 && MEM(colors_at(1))==0xFF405060 && !MEM(colors_at(2)) && count.zpass>0);
  assert(nv_gpu_sync(&count)==1 && MEM(colors_at(2))==0xFF708090);
  puts("PASS: reports with a queued frame read counters only; queued counters publish first in order");return 0;
 }
 if(!strcmp(mode,"prefix-drain")){
  /* A dependency publishes the queued versions through the last one that
   * overlaps it; newer versions of other memory stay queued, their copies
   * started. RECOMP_GPU_PREFIX_DRAIN=0 (second run) publishes everything. */
  int all=getenv("QPR2_FIXTURE_DRAIN_ALL")!=NULL;assert(g.prefix_drain==!all);
  tint(0xFF102030);draw_target(0);tint(0xFF405060);draw_target(1);tint(0xFF708090);draw_target(2);tint(0xFFA0B0C0);draw_target(3);
  assert(g.pending_count==3 && !all_maps);
  assert(nv_gpu_guest_access(colors_at(1),4)==1);
  assert(MEM(colors_at(0))==0xFF102030 && MEM(colors_at(1))==0xFF405060);
  if(all)assert(!g.pending_count && MEM(colors_at(2))==0xFF708090);
  else {
   assert(g.pending_count==1 && !MEM(colors_at(2)) && !g.pending[0].surface_copy_pending);
   assert(nv_gpu_guest_access(colors_at(2),4)==1 && !g.pending_count && MEM(colors_at(2))==0xFF708090);
  }
  NvGpuCount count;assert(nv_gpu_sync(&count)==1 && MEM(colors_at(3))==0xFFA0B0C0);
  printf("PASS: dependency drains publish %s\n",all?"every queued version when off":"only through the last overlapping version, in order");return 0;
 }
 if(!strcmp(mode,"access-cache")){
  /* A guest access clear of every queued/current target caches its 64 KiB
   * block; queueing a target inside that block must invalidate it. */
  assert(g.readback_queue && g.access_cache);
  tint(0xFF102030);draw_target(0);tint(0xFF405060);draw_target(1);
  assert(g.pending_count==1);
  uint64_t fills=g.access_cache_fills,hits=g.access_cache_hits;
  assert(nv_gpu_guest_access(colors_at(5),4)==1 && g.access_cache_fills==fills+1);
  assert(nv_gpu_guest_access(colors_at(5)+64,4)==1 && g.access_cache_hits==hits+1);
  assert(!MEM(colors_at(5)) && g.pending_count==1);
  tint(0xFF708090);draw_target(5);tint(0xFFA0B0C0);draw_target(6);
  assert(g.pending_count==3 && !MEM(colors_at(5)));
  hits=g.access_cache_hits;
  assert(nv_gpu_guest_access(colors_at(5)+64,4)==1 && g.access_cache_hits==hits);
  assert(!g.pending_count && MEM(colors_at(5))==0xFF708090 && MEM(colors_at(0))==0xFF102030);
  /* A block overlapping the current target is never cached. */
  fills=g.access_cache_fills;
  assert(nv_gpu_guest_access(colors_at(6)+4096,4)==1 && g.access_cache_fills==fills);
  NvGpuCount count;assert(nv_gpu_sync(&count)==1);
  puts("PASS: clear guest accesses are cached per 64 KiB block; a queued target in the block invalidates it and drains; the current target's block is never cached");return 0;
 }
 if(!strcmp(mode,"drain-oldest")){
  /* Five targets into a four-deep queue: the fifth publishes only the two
   * oldest (surface + counters each) and keeps two queued behind it. */
  assert(g.readback_queue && g.pending_limit==4 && g.pending_drain_oldest);
  for(unsigned i=0;i<5;i++){tint(0xFF112233+i*0x10101);draw_target(i);assert(all_maps==0 && g.pending_count==i);}
  tint(0xFF667788);draw_target(5);
  assert(all_maps==4 && g.pending_count==3 && g.pending_partial_drains==1);
  assert(MEM(colors_at(0))==0xFF112233 && MEM(colors_at(1))==0xFF112233+0x10101 && !MEM(colors_at(2)) && !MEM(colors_at(3)));
  NvGpuCount count;assert(nv_gpu_sync(&count)==1 && !g.pending_count);
  for(unsigned i=0;i<6;i++)assert(MEM(colors_at(i))==(i==5?0xFF667788:0xFF112233+i*0x10101) && queue_depths[i][0]==10);
  puts("PASS: a full queue publishes its oldest half in order and keeps the newer targets queued; a later sync publishes the rest");return 0;
 }
 if(!strcmp(mode,"disabled")){assert(!g.readback_queue);draw_target(0);draw_target(1);assert(all_maps==2 && !g.pending_count && MEM(colors_at(0))==0xFFFFFFFF);puts("PASS: explicit opt-out retains synchronous target-switch completion");return 0;}
 assert(g.readback_queue);
 for(unsigned i=0;i<5;i++){
  tint(0xFF112233+i*0x10101);draw_target(i);
  assert(all_maps==0 && g.pending_count==i && !MEM(colors_at(0)));
 }
 assert(g.bridge.rotations==(rotate?4u:0u));
 assert(snapshot_copies==(rotate?0u:4u));
 if(rotate){
  assert(g.bridge.snapshot_bytes_avoided==4u*16*16*8);
  assert(g.surface.readback && g.surface.srv && g.surface.uav);
  for(unsigned i=0;i<4;i++){
   assert(g.pending[i].snapshot.buffer!=g.surface.buffer);
   assert(!g.pending[i].snapshot.readback);
  }
 }
 assert(copy_calls==(g.deferred_readback.enabled && g.bridge.enabled?4u:8u));tint(0xFF667788);draw_target(5);
 assert(all_maps==8 && g.pending_count==1 && MEM(colors_at(0))==0xFF112233);
 NvGpuCount count;assert(nv_gpu_sync(&count)==1 && !g.pending_count);
 if(!strcmp(mode,"readonly-depth")){
  check_readonly_depth(&count);
  puts("PASS: depth-read-only binds defer color publication while GPU depth writes, depth clears and overlapping destinations still drain");return 0;
 }
 for(unsigned i=0;i<6;i++)assert(MEM(colors_at(i))==(i==5?0xFF667788:0xFF112233+i*0x10101) && queue_depths[i][0]==10);
 if(rotate){
  /* Fail allocation of a replacement surface for a new target size. The
   * previously accepted pixels still reach RAM via the copy fallback. */
  reset_queue();queue_state.width=queue_state.height=8;queue_state.pitch=32;
  queue_tri=triangle(8);
  draw_target(0);
  assert(g.surface.srv);
  fail_shared_bytes=8*8*8;
  draw_target(1);
  fail_shared_bytes=0;
  assert(!g.bridge.rotate_surfaces && g.bridge.enabled && g.readback_queue);
  assert(g.pending_count==1 && g.pending[0].snapshot.buffer!=g.surface.buffer);
  assert(nv_gpu_sync(&count)==1 && MEM(colors_at(0))==0xFFFFFFFF && MEM(colors_at(1))==0xFFFFFFFF);
  puts("PASS: rotated and copied snapshots preserve pixels when allocation falls back");
  return 0;
 }
 assert(count.zpass>0 && (g.native_diagnostics?count.pixels>0:!count.pixels));
 puts("PASS: five independent targets retain exact snapshots with zero Maps; bounded queue drains on capacity; immutable snapshots and visibility counts survive GPU-buffer reuse");
 /* Dirty bounds, 16-bit conversion, Morton layouts and row padding. */
 for(unsigned layout=0;layout<4;layout++){
  reset_queue();unsigned bpp=(layout&1)?2:4;
  queue_state.bpp=bpp;queue_state.pitch=16*bpp+((layout&2)?0:8);
  queue_state.format=(layout&2)?((bpp==2)?0x04040221:0x04040228):((bpp==2)?0x121:0x128);
  queue_tri.minx=4;queue_tri.maxx=12;queue_tri.miny=3;queue_tri.maxy=10;
  uint8_t expected_bytes[1280];float padded_depth[16*20],expected_depth[16*20];
  memset(ram+colors_at(0),0xA5,sizeof expected_bytes);memcpy(expected_bytes,ram+colors_at(0),sizeof expected_bytes);
  for(unsigned y=0;y<16;y++)for(unsigned x=0;x<20;x++)padded_depth[y*20+x]=expected_depth[y*20+x]=x<16?100:-123;
  for(unsigned y=0;y<16;y++)for(unsigned x=0;x<16;x++){
   size_t at=gpu_color_at(&queue_state,x,y);uint32_t original;
   if(bpp==4)memcpy(&original,expected_bytes+at,4);
   else {uint16_t v;memcpy(&v,expected_bytes+at,2);original=0xFF000000u|((v&0xF800u)<<8)|((v&0x07E0u)<<5)|((v&31u)<<3);}
   NvGpuPixel px=gpu_pixel(queue_state,queue_tri,(int)x,(int)y,original,100);expected_depth[y*20+x]=px.depth;
   if(bpp==4)memcpy(expected_bytes+at,&px.color,4);
   else {uint32_t v=px.color;uint16_t packed=(uint16_t)(((v>>8)&0xF800)|((v>>5)&0x07E0)|((v>>3)&31));memcpy(expected_bytes+at,&packed,2);}
  }
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0),padded_depth,20,empty_sources)==1);
  draw_target(1);assert(g.pending_count==1 && !all_maps);
  assert(nv_gpu_sync(&count)==1);
  assert(!memcmp(expected_bytes,ram+colors_at(0),sizeof expected_bytes) && !memcmp(expected_depth,padded_depth,sizeof expected_depth));
 }
 puts("PASS: queued output preserves exact linear/swizzled 16/32-bit color, dirty rectangles, color padding and strided depth padding");
 /* Shared depth and shifted color aliases must synchronize before upload. */
 /* With the depth handoff the shared depth is seeded on the GPU from the
  * queued snapshot instead: nothing publishes until the sync, and the
  * results equal the drain's exactly. */
 int handoff=g.handoff.enabled;uint32_t drained[256];float drained_depth[256];NvGpuCount drained_count;
 g.handoff.enabled=0;
 reset_queue();draw_target(0);
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[0],16,empty_sources)==1);
 assert(all_maps==2 && !g.pending_count && MEM(colors_at(0))==0xFFFFFFFF && queue_depths[0][0]==10);
 assert(nv_gpu_sync(&count)==1);
 memcpy(drained,ram+colors_at(1),sizeof drained);memcpy(drained_depth,queue_depths[0],sizeof drained_depth);drained_count=count;
 if(handoff){
  g.handoff.enabled=1;uint64_t uses=g.handoff.uses;
  reset_queue();draw_target(0);
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[0],16,empty_sources)==1);
  assert(!all_maps && g.pending_count==1 && !MEM(colors_at(0)) && queue_depths[0][0]==100 && g.handoff.uses==uses+1);
  assert(nv_gpu_sync(&count)==1 && MEM(colors_at(0))==0xFFFFFFFF);
  assert(!memcmp(drained,ram+colors_at(1),sizeof drained) && !memcmp(drained_depth,queue_depths[0],sizeof drained_depth));
  assert(count.pixels==drained_count.pixels && count.zpass==drained_count.zpass && count.depth_fail==drained_count.depth_fail);
  puts("PASS: a target sharing a queued target's depth seeds it from the GPU snapshot with results identical to the drain");
 }
 reset_queue();draw_target(0);queue_state.color_mask=0;
 assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(0)+4,queue_depths[1],16,empty_sources)==1);
 assert(all_maps==2 && !g.pending_count && nv_gpu_sync(&count)==1 && MEM(colors_at(0)+4)==0xFFFFFFFF);
 puts("PASS: shared depth and partially overlapping color targets drain before reading completed CPU mirrors");
 /* Raw and palette sampling of the previous target cannot see stale pixels. */
 for(unsigned palette=0;palette<2;palette++){
  reset_queue();draw_target(0);queue_tri.textured=1;
  queue_state.tex[0].width=queue_state.tex[0].height=16;queue_state.tex[0].valid=1;
  queue_state.tex[0].format=palette?0x0B:0x12;queue_state.tex[0].addr_u=queue_state.tex[0].addr_v=3;
  uint8_t indices[256]={0};NvGpuTextureSource sources[4]={0};
  sources[0].raw=palette?indices:ram+colors_at(0);sources[0].bytes=palette?256:1024;
  sources[0].opaque=palette?(void*)indices:ram+colors_at(0);sources[0].decode=palette?palette_decode:decode;
  if(palette){sources[0].palette=ram+colors_at(0);sources[0].palette_bytes=1024;}
  assert(nv_gpu_draw(&queue_state,&queue_tri,1,ram+colors_at(1),queue_depths[1],16,sources)==1);
  assert(all_maps==2 && MEM(colors_at(0))==0xFFFFFFFF && !g.pending_count);
  assert(nv_gpu_sync(&count)==1 && MEM(colors_at(1))==0xFFFFFFFF);
 }
 puts("PASS: render-target raw/palette texture dependencies drain before cache validation and decoding");
 /* CPU consumers use the actual executor barrier, including tiled aliases. */
 for(unsigned alias=0;alias<2;alias++){
  reset_queue();draw_target(0);draw_target(1);assert(g.pending_count==1 && !MEM(colors_at(0)));
  nv2a_pb_exec_guest_access(colors_at(0)+(alias?0x70000000ull:0),4);
  assert(!g.pending_count && all_maps==2 && MEM(colors_at(0))==0xFFFFFFFF);
 }
 reset_queue();tint(0x41800000);draw_target(0);draw_target(1);
 s_gpu.attr[0].offset=colors_at(0);s_gpu.attr[0].type=2;s_gpu.attr[0].size=4;s_gpu.attr[0].stride=16;
 float attributes[4];fetch_attr(&s_gpu.attr[0],0,attributes);
 assert(attributes[0]==16 && all_maps==2 && !g.pending_count);
 MEM(0x130000)=0x110000;MEM(0x110030)=0x80070000;assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 reset_queue();tint(0x00041D70);draw_target(0);draw_target(1);MEM(0x80070000)=0;
 s_gpu.semaphore_context=8;s_gpu.semaphore_offset=0;memset(&s_fifo,0,sizeof s_fifo);
 uint32_t at=colors_at(0);assert(nv2a_pb_execute_fifo(at,at+8,at,at+16)==at+8);
 assert(MEM(0x80070000)==0x00041D70 && !g.pending_count && !s_pending_fence_count);
 puts("PASS: actual command decoder and vertex fetch observe completed target bytes; tiled guest aliases cannot bypass dependency drains");
 reset_queue();draw_target(0);draw_target(1);
 assert(!nv_gpu_cpu_write_disjoint(ram+colors_at(0),4));
 assert(!nv_gpu_cpu_write_disjoint((void*)((uintptr_t)ram+colors_at(0)+0x70000000ull),4));
 assert(nv_gpu_cpu_write_disjoint(ram+0x801F0000,4));
 assert(nv_gpu_reset_report()==1 && !g.pending_count && !g.completed.zpass);
 uint32_t expected_zpass=0;
 for(int y=0;y<16;y++)for(int x=0;x<16;x++)expected_zpass+=gpu_pixel(queue_state,queue_tri,x,y,0,10).zpass;
 draw_target(1);assert(nv_gpu_sync(&count)==1 && count.zpass==expected_zpass);
 puts("PASS: CPU clear disjointness includes queued outputs; report reset discards all pre-reset queued visibility counts");
 /* Allocation failure before enqueue safely returns to existing sync copies. */
 reset_queue();uint32_t large[24*24]={0};float zlarge[24*24];for(unsigned i=0;i<24*24;i++)zlarge[i]=100;
 NvGpuState large_state=queue_state;large_state.width=large_state.height=24;large_state.pitch=96;NvGpuTri big=triangle(24);
 assert(nv_gpu_draw(&large_state,&big,1,(uint8_t*)large,zlarge,24,empty_sources)==1);
 fail_staging_bytes=24*24*8;draw_target(0);fail_staging_bytes=0;
 assert(large[0]==0xFFFFFFFF && !g.pending_count && !g.readback_failed && !g.readback_queue && nv_gpu_sync(&count)==1);
 g.readback_queue=1; /* Re-enable the already validated path for fault injection. */
 puts("PASS: staging allocation failure before enqueue retains accepted rendering through synchronous fallback");
 /* A later queued Map failure must not publish even the first guest fence. */
 for(unsigned failed_map=1;failed_map<=3;failed_map+=2){
  setup(1);reset_queue();release_count=0;draw_target(0);draw_target(1);draw_target(2);
  nv2a_pb_exec_fifo_begin();nv2a_pb_exec_method(0,0x1D70,91);
  assert(!MEM(0x80070000) && g.pending_count==2 && s_pending_fence_count==1);
  fflush(NULL);pid_t child=fork();assert(child>=0);
  if(!child){queued_maps=0;fail_queued_map_at=failed_map;nv2a_pb_exec_fifo_end();_exit(9);}
  int status;assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==4 && !MEM(0x80070000));
  nv2a_pb_exec_fifo_end();assert(MEM(0x80070000)==91 && !g.pending_count);
 }
 puts("PASS: first/later queued readback failure exits before any guest completion publication; ordered success drains every target before release");
}
'''
head = ns["fixture"].split("int main(int argc,char **argv)")[0]
with tempfile.TemporaryDirectory(prefix="qpr2-readback-queue-") as folder:
    tmp = Path(folder)
    for name in ["windows.h", "d3d11.h", "d3d11_3.h", "d3dcompiler.h", "dxgi.h"]:
        (tmp / name).write_text("/* fixture API */\n")
    kernel = root / "third_party/xboxrecomp/src/kernel"
    includes = "".join('#include "' + str(kernel / n) + '"\n' for n in ["nv2a_gpu_raster.c", "nv2a_pb_exec.c", "nv2a_pb_scan.c"])
    code = api + ns["shim"] + ns["fences"] + ns["reader"] + ns["wait_shim"] + ns["wait_body"] + includes + ns["mock"] + ns["ack_shim"] + head + fixture
    (tmp / "test.c").write_text(code)
    exe = tmp / "test"
    subprocess.run(["gcc", "-std=gnu11", "-O1", "-fsanitize=undefined,float-cast-overflow", "-fno-sanitize-recover=all", "-Werror=implicit-function-declaration", "-Werror=incompatible-pointer-types", "-ffunction-sections", "-fdata-sections", "-I" + str(tmp), "-I" + str(root / "tools"), "-I" + str(kernel), "-I" + str(root / "third_party/xboxrecomp/src"), str(tmp / "test.c"), str(kernel / "nv2a_gpu_tiles.c"), str(kernel / "nv2a_vsh_interp.c"), str(kernel / "nv2a_combiner.c"), "-Wl,--gc-sections", "-pthread", "-lm", "-o", str(exe)], check=True)
    for mode in ["default", "quiet", "disabled", "gate-corrupt", "gate-map", "readonly-depth", "rotation", "rotation-eager", "depth-clear-retire", "depth-mirror", "dunes-frame", "dunes-frame-deep", "drain-oldest", "access-cache", "flip-pipeline", "report-queued", "prefix-drain"]:
        print("RUN readback queue " + mode, flush=True)
        subprocess.run([str(exe), mode], cwd=tmp, check=True, timeout=90)
    import os
    env = dict(os.environ, RECOMP_GPU_PREFIX_DRAIN="0", QPR2_FIXTURE_DRAIN_ALL="1")
    print("RUN readback queue prefix-drain off", flush=True)
    subprocess.run([str(exe), "prefix-drain"], cwd=tmp, check=True, timeout=90, env=env)
    print("PASS: all 18 readback queue modes passed")
