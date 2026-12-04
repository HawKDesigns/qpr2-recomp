"""Real PB wrapper -> raw GPU kernels -> ordered native pixels vs CPU geometry.
API mock executes portable scalar kernels, not hardware HLSL.
"""
from pathlib import Path
import subprocess,tempfile
import test_qpr2_gpu_geometry as geo
root=geo.root;k=geo.k
base=root/'tools/test_qpr2_fence_batch.py';ns={'__file__':str(base)}
s=base.read_text();exec(compile(s[:s.index('with tempfile.TemporaryDirectory(')],str(base),'exec'),ns)
api=geo.api.replace('static LONG InterlockedExchange(volatile LONG*p,LONG n){','static void completion_probe(volatile LONG*,LONG);\nstatic LONG InterlockedExchange(volatile LONG*p,LONG n){completion_probe(p,n);')
head=ns['fixture'][:ns['fixture'].index('int main(int argc,char **argv)')]
main=r'''
static void asset_setup(unsigned scene,int enable){
 setup(1);raw.ready=enable;s_gpu.pitch=128;s_gpu.clip_w=s_gpu.clip_h=32;memset(ram+0x80050000,0,32*128);
 s_gpu.prim=(unsigned[]){5,6,7,8,9,10}[scene%6];s_gpu.idx_count=12;
 s_gpu.clip_z_seen=3;s_gpu.clip_z_min=1;s_gpu.clip_z_max=80;
 s_gpu.blend_enable=1;s_gpu.blend_sfactor=0x302;s_gpu.blend_dfactor=0x303;s_gpu.blend_equation=0x8006;
 s_gpu.cull_enable=(scene/6)%2;s_gpu.front_face=(scene/12)%2?0x900:0x901;s_gpu.cull_face=0x405;
 s_gpu.fog_enable=1;s_gpu.fog_mode=0x800+(scene%5);s_gpu.fog_param[0]=.25f;s_gpu.fog_param[1]=.125f;s_gpu.fog_color=0xFF102040;
 s_gpu.rc_seen=(scene/24)%2;
 const float one[4]={1,1,1,1},zero[4]={0},fog[4]={0,1,0,1};
 nv2a_vsh_set_constant(58,one);nv2a_vsh_set_constant(59,zero);nv2a_vsh_set_constant(101,one);nv2a_vsh_set_constant(186,fog);
 for(unsigned row=0;row<4;row++){float c[4]={0};c[row]=1;nv2a_vsh_set_constant(96+row,c);}
 unsigned instructions;const uint32_t(*program)[4]=nv2a_vsh_known_program(0,&instructions);
 for(unsigned j=0;j<instructions;j++)nv2a_vsh_set_instruction(j,program[j]);
 nv2a_vsh_set_start_slot(0);nv2a_vsh_set_cxt_write(0);
 for(unsigned a=0;a<16;a++){s_gpu.attr[a].offset=0x100000+a*0x1000;s_gpu.attr[a].stride=16;s_gpu.attr[a].size=4;s_gpu.attr[a].type=2;}
 for(unsigned i=0;i<6;i++){
  float p[4]={2+(float)((i*13)%26),2+(float)((i*17)%26),20+(float)i,1};
  if(scene%8==6 && i==0)p[0]-=20; // boundary crossing must use original CPU clipping
  if(scene%8==7)p[0]-=60; // wholly outside may reject before vertex execution
  for(unsigned a=0;a<16;a++){float v[4]={.25f+i*.05f,.5f,.75f,.5f};memcpy(ram+s_gpu.attr[a].offset+i*16,a?v:p,16);}
 }
 for(unsigned i=0;i<12;i++)s_gpu.idx[i]=i%6;
}
/* A draw sampling its own color target (QPR2's full-screen effect pass):
 * the CPU path's result, pixel for pixel, with the target queued and
 * resumed on the GPU instead of read back. */
static unsigned feedback_w=32,feedback_h=32;
static void feedback_texture(int textured){
 memset(&s_gpu.texs[0],0,sizeof s_gpu.texs[0]);
 if(textured){Texture*t=&s_gpu.texs[0];t->offset=(uint32_t)dma_resolve(s_gpu.color_offset);t->width=feedback_w;t->height=feedback_h;t->pitch=feedback_w*4;t->color=0x12;t->levels=1;t->valid=1;}
}
static int feedback_main(int scale,int scanout){
 if(scanout){feedback_w=640;feedback_h=480;}
 if(scale>1){char v[2]={(char)('0'+scale),0};setenv("RECOMP_RENDER_SCALE",v,1);}
 ram=mmap(NULL,0x84000000ull,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);assert(ram!=MAP_FAILED);g_memory_offset=(ptrdiff_t)ram;
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);setenv("RECOMP_RASTER_THREADS","1",1);setenv("RECOMP_GPU_GEOMETRY","1",1);setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","1",1);
 setenv("RECOMP_GPU_RAW_GUARD_BAND","0",1);setenv("RECOMP_GPU_RAW_CLIP","0",1);
 native_supported=1;coverage_tier=3;assert(nv_gpu_available() && raw.ready);MEM(0x130000)=0x110000;assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 static uint32_t color[2][640*480];static float depth[2][1024];uint64_t queued=0;const unsigned pixels=feedback_w*feedback_h;
 for(unsigned enable=0;enable<2;enable++){
  asset_setup(0,enable);s_gpu.prim=5;s_gpu.idx_count=3;
  if(scanout){s_gpu.pitch=2560;s_gpu.clip_w=640;s_gpu.clip_h=480;memset(ram+0x80050000,0,640*480*4);}
  for(unsigned i=0;i<6;i++){float p[4];memcpy(p,ram+s_gpu.attr[0].offset+i*16,16);float uv[4]={p[0],p[1],0,1};memcpy(ram+s_gpu.attr[9].offset+i*16,uv,16);}
  nv2a_pb_exec_fifo_begin();
  feedback_texture(0);for(unsigned i=0;i<3;i++)s_gpu.idx[i]=i;raster_batch_program();       /* the scene */
  feedback_texture(1);s_gpu.depth_mask=0;for(unsigned i=0;i<3;i++)s_gpu.idx[i]=(i+1)%3;
  uint64_t before=s_decline.feedback_gpu,bridged=g.bridge.feedback_queued;
  raster_batch_program();                                                                  /* the effect pass */
  if(enable){assert(s_decline.feedback_gpu==before+1 && g.bridge.feedback_queued==bridged+1);queued=g.bridge.feedback_queued;}
  else assert(s_decline.feedback_gpu==before);
  feedback_texture(0);s_gpu.depth_mask=1;for(unsigned i=0;i<3;i++)s_gpu.idx[i]=3+i;raster_batch_program(); /* drawn after it */
  nv2a_pb_exec_fifo_end();gpu_finish_named("feedback-check");
  float*z=zbuf_current(0);memcpy(color[enable],ram+0x80050000,pixels*4);for(unsigned y=0;y<32;y++)memcpy(depth[enable]+y*32,z+y*1024,128);
 }
 unsigned changed=0;for(unsigned q=0;q<pixels;q++)changed+=color[0][q]!=0;
 for(unsigned q=0;q<pixels;q++)if(color[0][q]!=color[1][q]){fprintf(stderr,"pixel=%u cpu=%08x gpu=%08x\n",q,color[0][q],color[1][q]);abort();}
 assert(changed && !memcmp(depth[0],depth[1],sizeof depth[0]));
 printf("PASS: a draw sampling its own %ux%u color target runs on the GPU at %ux (queued=%llu, resumed=%llu, scaled resumes=%llu) and matches the CPU path pixel for pixel (%u pixels drawn)\n",feedback_w,feedback_h,scale,(unsigned long long)queued,(unsigned long long)g.resume.restores,(unsigned long long)g.scaled.resumes,changed);
 return 0;
}
int main(int argc,char**argv){
 if(argc>1 && !strcmp(argv[1],"feedback"))return feedback_main(1,0);
 if(argc>1 && !strcmp(argv[1],"feedback-scale"))return feedback_main(4,0);
 if(argc>1 && !strcmp(argv[1],"feedback-scanout"))return feedback_main(1,1);
 if(argc>1 && !strcmp(argv[1],"feedback-scanout-scale"))return feedback_main(4,1);
 const char*mode=argc>1?argv[1]:"default";setvbuf(stdout,NULL,_IONBF,0);
 /* broken-proof*: the geometry implementation was built with a depth plane
  * modelled too far in, so the proofs reject visible draws. Exact
  * verification must still draw them; without it they go missing. */
 const int broken=!strncmp(mode,"broken-proof",12),unverified=!strcmp(mode,"broken-proof-unverified");
 if(broken)setenv("RECOMP_GPU_BOUNDS_PROPERTY","0",1);
 if(unverified)setenv("RECOMP_GPU_BOUNDS_VERIFY","0",1);
 /* Boundary-crossing draws take the original CPU clipper here (no guard
  * band, no GPU clipping), so every scene compares bit for bit. */
 setenv("RECOMP_GPU_RAW_GUARD_BAND","0",1);setenv("RECOMP_GPU_RAW_CLIP","0",1);
 unsigned missing=0;
 ram=mmap(NULL,0x84000000ull,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);assert(ram!=MAP_FAILED);g_memory_offset=(ptrdiff_t)ram;
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);setenv("RECOMP_RASTER_THREADS","1",1);setenv("RECOMP_GPU_GEOMETRY","1",1);setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","1",1);
 native_supported=1;coverage_tier=3;assert(nv_gpu_available() && raw.ready);MEM(0x130000)=0x110000;assert(!xbox_Nv2aCommandFence(0x130000,0x30,8,32));
 uint32_t color[1024];float depth[1024];
 for(unsigned scene=0;scene<72;scene++){
  uint32_t zpass=0;
  for(unsigned enable=0;enable<2;enable++){
   asset_setup(scene,enable);
   nv2a_pb_exec_fifo_begin();raster_batch_program();nv2a_pb_exec_fifo_end();gpu_finish_named("geometry-render-check");
   float*z=zbuf_current(0);
   if(!enable){memcpy(color,ram+0x80050000,sizeof color);for(unsigned y=0;y<32;y++)memcpy(depth+y*32,z+y*1024,128);zpass=s_gpu.zpass_count;}
   else {if(unverified){missing+=memcmp(color,ram+0x80050000,sizeof color)!=0;continue;}
    if(memcmp(color,ram+0x80050000,sizeof color)){fprintf(stderr,"scene=%u rawdraws=%llu fallback=%llu\n",scene,(unsigned long long)raw.draws_queued,(unsigned long long)raw.boundary_fallbacks);for(unsigned q=0;q<1024;q++)if(color[q]!=((uint32_t*)(ram+0x80050000))[q]){fprintf(stderr,"pixel=%u cpu=%08x raw=%08x\n",q,color[q],((uint32_t*)(ram+0x80050000))[q]);break;}abort();}for(unsigned y=0;y<32;y++)assert(!memcmp(depth+y*32,z+y*1024,128));assert(zpass==s_gpu.zpass_count);}
  }
 }
 if(unverified){
  assert(missing);
  printf("PASS: with verification off, the mis-modelled depth proof drops visible draws in %u of 72 scenes (the missing-polygon failure this fixture guards)\n",missing);
  return 0;
 }
 if(broken){
  assert(s_bounds.checked && s_bounds.mismatched && s_bounds.arm[RAW_ARM_BOX_Z]+s_bounds.arm[RAW_ARM_POINT_Z]==s_bounds.mismatched && s_bounds.confirmed);
  printf("PASS: exact verification draws every visible draw a mis-modelled depth proof rejected (checked=%llu mismatched=%llu confirmed=%llu); pixels/depth match the CPU path\n",
   (unsigned long long)s_bounds.checked,(unsigned long long)s_bounds.mismatched,(unsigned long long)s_bounds.confirmed);
  return 0;
 }
 assert(raw.draws_queued && raw.boundary_fallbacks && raw.bounds_rejected);
 assert(s_bounds.checked && s_bounds.confirmed==s_bounds.checked && !s_bounds.mismatched);
 printf("PASS: 72 actual renderer-wrapper scenes match CPU geometry pixels/depth/visibility: six topologies, culling, fog/combiners, inside/boundary/outside, live constant snapshots; raw_draws=%llu fallback=%llu rejected=%llu\n",(unsigned long long)raw.draws_queued,(unsigned long long)raw.boundary_fallbacks,(unsigned long long)raw.bounds_rejected);

 asset_setup(0,1);nv2a_pb_exec_fifo_begin();raster_batch_program();
 assert(raw.count && g.queued_count);nv2a_pb_exec_method(0,0x1D70,99);assert(s_pending_fence_count==1 && !MEM(0x80070000));
 fflush(NULL);pid_t pid=fork();assert(pid>=0);
 if(!pid){fail_next_map=1;nv2a_pb_exec_fifo_end();_exit(9);}
 int status;assert(waitpid(pid,&status,0)==pid && WIFEXITED(status) && WEXITSTATUS(status)==4 && !MEM(0x80070000));
 nv2a_pb_exec_fifo_end();assert(MEM(0x80070000)==99);
 puts("PASS: accepted batched raw geometry readback failure cannot publish a false guest fence; successful completion publishes afterward");
 return 0;
}
'''
if __name__=='__main__':
 import sys
 with tempfile.TemporaryDirectory(prefix='qpr2-gpu-geometry-render-') as d:
  p=Path(d);(p/'logs').mkdir()
  import qpr2_synthetic_vsh;qpr2_synthetic_vsh.write_header(p)  # known programs without game files
  for name in ['windows.h','d3d11.h','d3d11_3.h','d3dcompiler.h','dxgi.h']:(p/name).write_text('/* fixture */\n')
  def build(exe,raster):
   includes=''.join('#include "'+str(n)+'"\n' for n in [raster,k/'nv2a_pb_exec.c',k/'nv2a_pb_scan.c'])
   (p/(exe+'.c')).write_text(api+ns['shim']+ns['fences']+ns['reader']+ns['wait_shim']+ns['wait_body']+includes+geo.fixture+ns['ack_shim']+head+main)
   subprocess.run(['gcc','-std=gnu11','-O1','-ffp-contract=off','-fsanitize=undefined,float-cast-overflow','-fno-sanitize-recover=all','-Werror=implicit-function-declaration','-Werror=incompatible-pointer-types','-ffunction-sections','-fdata-sections','-I'+str(p),'-I'+str(root/'tools'),'-I'+str(k),'-I'+str(root/'third_party/xboxrecomp/src'),str(p/(exe+'.c')),str(k/'nv2a_vsh_interp.c'),str(k/'nv2a_gpu_tiles.c'),str(k/'nv2a_combiner.c'),'-Wl,--gc-sections','-pthread','-lm','-o',str(p/exe)],check=True)
  modes=sys.argv[1:] or ['default','feedback','feedback-scale','feedback-scanout','feedback-scanout-scale','broken-proof','broken-proof-unverified']
  build('fixture',k/'nv2a_gpu_raster.c')
  if any(m.startswith('broken') for m in modes):
   broken=p/'broken';broken.mkdir()
   (broken/'nv2a_gpu_raster.c').write_text((k/'nv2a_gpu_raster.c').read_text())
   impl=(k/'nv2a_gpu_geometry_impl.inc').read_text()
   bad='if(in->zclip && (screen[2].hi<(double)in->zmin-1 ||'
   assert impl.count(bad)==1
   (broken/'nv2a_gpu_geometry_impl.inc').write_text(impl.replace(bad,'if(in->zclip && (screen[2].hi<(double)in->zmin+1e6 ||'))
   build('fixture-broken',broken/'nv2a_gpu_raster.c')
  for mode in modes:
   print('RUN geometry-render '+mode,flush=True)
   subprocess.run([str(p/('fixture-broken' if mode.startswith('broken') else 'fixture')),mode],cwd=p,check=True,timeout=300)
