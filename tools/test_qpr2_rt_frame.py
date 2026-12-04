"""Traced shadows on a frame in the order QPR2 draws one (RECOMP_RT_SHADOWS).

A race frame draws its 3D scene on the 640x480 scanout, then leaves it for
the 128x128 and 256x256 HUD targets, and only then comes back for the HUD.
The first Windows runs with shadows on declined every frame: the shadow pass
waited for the HUD's first draw, by which time the scanout was no longer the
bound target. This runs the real raw-geometry path and RT host code through
the D3D11 shim of test_qpr2_gpu_geometry.py. The shim's capture kernel
mirrors nv2a_gpu_rt.hlsl kernel 0 and its trace, filter and apply kernels
are the shared C kernels (qpr2_rt_mock_kernels.inc), so the startup
comparison runs as on Windows.
"""
from pathlib import Path
import subprocess, tempfile, sys

root = Path(__file__).resolve().parents[1]
k = root / 'third_party/xboxrecomp/src/kernel'
geometry = root / 'tools/test_qpr2_gpu_geometry.py'
ns = {'__file__': str(geometry), '__name__': 'qpr2_rt_frame_prelude'}
src = geometry.read_text()
exec(compile(src[:src.index("main=r'''")], str(geometry), 'exec'), ns)
api, fixture = ns['api'], ns['fixture']


def sub(text, old, new):
    assert text.count(old) == 1, old[:80]
    return text.replace(old, new)


# Seven SRVs and eight UAVs (the RT kernels' bindings).
api = sub(api, 'static ID3D11ShaderResourceView *bound_srv[5];', 'static ID3D11ShaderResourceView *bound_srv[8];')
api = sub(api, 'assert(!start && n==5);memcpy(bound_srv,v,sizeof bound_srv);',
          'assert(!start && (n==5 || n==8));memset(bound_srv,0,sizeof bound_srv);for(unsigned i=0;i<n;i++)bound_srv[i]=v[i];')
api = sub(api, 'static ID3D11UnorderedAccessView *bound_uav[4];', 'static ID3D11UnorderedAccessView *bound_uav[8];')
api = sub(api, 'assert(!start && n==3 && !counts);memcpy(bound_uav,v,3*sizeof(*v));',
          'assert(!start && (n==3 || n==8) && !counts);memset(bound_uav,0,sizeof bound_uav);for(unsigned i=0;i<n;i++)bound_uav[i]=v[i];')
api = sub(api, 'static ID3D11ComputeShader shader,geometry_transform,geometry_prepare;',
          'static ID3D11ComputeShader shader,geometry_transform,geometry_prepare,rt_kernels[11];\n'
          'static unsigned rt_dispatches[11],rt_shadow_width,rt_shadow_height,rt_shadow_count,rt_shadow_static,rt_shadow_dynamic,rt_trace_width;static int rt_mark;')
api = sub(api, 'assert(!strcmp(a,"qpr2_gpu_geometry") || n>20000 ||',
          'assert(!strcmp(a,"qpr2_gpu_geometry") || (!strcmp(a,"qpr2_rt_shadow") && n>2000) || n>20000 ||')
api = sub(api, 'if(!strcmp(a,"qpr2_gpu_geometry")){', (root / 'tools/qpr2_rt_mock_compile.inc').read_text() + ' }else if(!strcmp(a,"qpr2_gpu_geometry")){')
api = sub(api, 'assert(n>0);if(n>16 && !memcmp(p,"//raw-",6)){',
          'assert(n>0);if(n>16 && !memcmp(p,"//rt-kernel-",12)){*out=&rt_kernels[((const char*)p)[12]-48];return 0;}if(n>16 && !memcmp(p,"//raw-",6)){')
shaders = 's==&shader || s==&report_shader || s==&clear_shader || s==&geometry_transform || s==&geometry_prepare'
assert shaders in api
api = api.replace(shaders, shaders + ' || (s>=&rt_kernels[0] && s<=&rt_kernels[10])')
fixture = sub(fixture, 'assert(z==1 && (y==1 || bound_compute==&clear_shader));',
              'assert(z==1 && (y==1 || bound_compute==&clear_shader || (bound_compute>=&rt_kernels[6] && bound_compute<=&rt_kernels[8])));')
fixture = sub(fixture, ' if(bound_compute==&geometry_transform || bound_compute==&geometry_prepare){',
              (root / 'tools/qpr2_rt_mock_kernels.inc').read_text() + ' if(bound_compute==&geometry_transform || bound_compute==&geometry_prepare){')

main = r'''
static int hook_calls,hook_width,hook_apply;
static NvRtFrame frame;
static void frame_hook(void){++hook_calls;hook_width=(int)g.target.width;
 if(hook_apply){int r=nv_gpu_rt_apply(&frame);assert(r==1);}else nv_gpu_rt_discard();}
/* Up to four meshes: the quad nudged per mesh, so each has its own key
 * (the world registry tells meshes apart by content). */
static float scene_mesh[4][4][4];
static void scene(const NvGpuState*st,NvRawInput*in,uint32_t*color,float*depth,unsigned draws,int capture){
 in->rt_capture=capture;
 for(unsigned i=0;i<draws;i++){
  NvRawInput q=*in;
  if(capture){memcpy(scene_mesh[i],in->stream[0].data,sizeof scene_mesh[i]);scene_mesh[i][0][0]+=1.0f+(float)i;scene_mesh[i][3][1]-=2.0f*(float)i;
   q.stream[0]=(NvRawStream){(const uint8_t*)scene_mesh[i],sizeof scene_mesh[i],16,2,4};}
  assert(nv_gpu_draw_raw(st,&q,(uint8_t*)color,depth,st->width,NULL)==1);
 }
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);setenv("RECOMP_GPU_GEOMETRY","1",1);
 setenv("RECOMP_GPU_DIAGNOSTIC_COUNTERS","1",1);native_supported=1;coverage_tier=3;
 setenv("RECOMP_RT_SHADOWS","2",1);
 const char*scale_env=getenv("RECOMP_RENDER_SCALE");unsigned scale=scale_env?(unsigned)atoi(scale_env):1u;
 assert(nv_gpu_available() && nv_gpu_geometry_available());
 assert(nv_gpu_rt_mode()==2 && rt.ready && rt_dispatches[6]==1 && rt_dispatches[7]==2 && rt_dispatches[8]==1 && !rt.selftest_mismatch);
 puts("PASS: the startup comparison passes through the shim (capture as kernel 0; trace, filter passes and apply as the shared C kernels)");
 rt_mark=1;
 static uint32_t scan[640*480],hud[128*128];static float scan_z[640*480],hud_z[128*128];
 for(unsigned i=0;i<640*480;i++){scan[i]=0xFF204060;scan_z[i]=100;}
 for(unsigned i=0;i<128*128;i++){hud[i]=0;hud_z[i]=100;}
 float vertices[4][4]={{2,2,20,1},{300,3,20,1},{4,400,20,1},{500,450,20,1}},constants[192][4]={{0}};
 for(unsigned j=0;j<4;j++)constants[96+j][j]=1;
 for(unsigned j=0;j<4;j++)constants[58][j]=constants[101][j]=1;
 constants[186][1]=1;constants[186][3]=1;
 uint32_t indices[6]={0,1,2,2,1,3};
 NvRawInput in={0};in.indices=indices;in.count=6;in.vertices=4;in.primitive=5;in.inputs=0x3d;in.position_kind=1;in.constants=constants;in.bounds_reject_enabled=1;
 in.stream[0]=(NvRawStream){(const uint8_t*)vertices,sizeof vertices,16,2,4};in.params.su=in.params.sv=1;
 NvRawInput hud_in=in;hud_in.params.right=hud_in.params.bottom=128;in.params.right=640;in.params.bottom=480;
 NvGpuState a={0};a.width=640;a.height=480;a.pitch=640*4;a.bpp=4;a.format=0x128;a.color_mask=0x01010101;
 a.depth_available=a.depth_test=a.depth_mask=1;a.depth_func=0x203;
 NvGpuState b=a;b.width=b.height=128;b.pitch=128*4;
 frame.a=1;frame.b=0;frame.p00=frame.p11=1;for(int j=0;j<3;j++){frame.scale[j]=1;frame.sun[j]=1;frame.ambient[j]=0.5f;}frame.sun_dir[2]=1;
 NvGpuCount count;

 /* QPR2's order: the scene on the scanout, then the HUD targets. The hook
  * runs while the scanout is still bound; its stored version is shaded.
  * The first frame of the level: its largest draw's space is the world and
  * everything is traced from this frame's capture. */
 nv_gpu_rt_set_frame_hook(frame_hook);hook_apply=1;
 scene(&a,&in,scan,scan_z,3,1);
 assert(!hook_calls && !rt.applied);
 scene(&b,&hud_in,hud,hud_z,1,0);
 assert(hook_calls==1 && hook_width==640 && rt.applied==1 && rt.on_leave==1 && !rt.declined);
 assert(rt_shadow_width==640*scale && rt_shadow_height==480*scale && rt_shadow_count==6 && rt_shadow_dynamic==6);
 assert(rtw.bootstraps==1 && rtw.cand_count[rtw.cand_now^1u]==3);
 if(scale>1)assert(g.scaled.scale==scale);
 assert(nv_gpu_sync(&count)==1);
 for(unsigned i=0;i<640*480;i++)assert(scan[i]==0xFF00FF00u);
 printf("PASS: render scale %u: a frame that leaves the scanout for a HUD target before its HUD is shaded on the %ux%u scanout, from all 6 captured triangles, and the shaded pixels reach guest memory\n",scale,640*scale,480*scale);

 /* Without the hook (as the runtime was), the same frame is declined. */
 rt.applied=rt.declined=rt.on_leave=rt.declined_target=0;hook_calls=0;rt_dispatches[8]=0;
 nv_gpu_rt_set_frame_hook(NULL);
 scene(&a,&in,scan,scan_z,3,1);scene(&b,&hud_in,hud,hud_z,1,0);
 assert(nv_gpu_rt_apply(&frame)==0 && rt.declined==1 && rt.declined_target==1 && !rt_dispatches[8]);
 assert(!rt.frame_draws);
 puts("PASS: without the hook the HUD-time apply finds the HUD target bound and declines (declined target=1), as every frame of the run did");

 /* A frame whose HUD comes straight after the scene: the HUD trigger
  * applies. The three meshes are where they were: the camera is solved
  * from them and the registry knows them as static, but without the bake
  * (the default) nothing is kept: all six triangles are this frame's. */
 nv_gpu_rt_set_frame_hook(frame_hook);rt.applied=0;
 scene(&a,&in,scan,scan_z,3,1);
 assert(nv_gpu_rt_apply(&frame)==1 && rt.applied==1 && rt_dispatches[8]==1 && !hook_calls && rt_shadow_count==6);
 assert(rtw.camera_frames==2 && rtw.promoted==3 && rtw.alive==3 && rtw.static_bound==6 && ((uint32_t*)rt.fixed.info.buffer->data)[0]==0 && !rtw.bake);
 scene(&b,&hud_in,hud,hud_z,1,0);
 assert(!hook_calls);   /* nothing captured is left: the switch does not call the hook */
 puts("PASS: a frame applied at its HUD is not shaded twice when it later leaves the scanout");

 /* A draw entirely off screen: rejected by the frustum check (nothing
  * drawn, result 2), still transformed and captured, so it casts. */
 {
  hook_apply=1;hook_calls=0;rt.applied=0;rt.offscreen_draws=0;
  float off[4][4]={{-900,-900,20,1},{-700,-900,20,1},{-900,-700,20,1},{-700,-700,20,1}};
  NvRawInput o=in;o.stream[0]=(NvRawStream){(const uint8_t*)off,sizeof off,16,2,4};
  for(unsigned i=0;i<640*480;i++)scan[i]=0xFF204060;
  o.rt_capture=1;assert(nv_gpu_draw_raw(&a,&o,(uint8_t*)scan,scan_z,640,NULL)==2);
  scene(&a,&in,scan,scan_z,3,1);
  rt_mark=0;assert(nv_gpu_rt_apply(&frame)==1);rt_mark=1;
  assert(rt.offscreen_draws==1 && rt_shadow_count==8);   /* 6 on screen + 2 off screen */
  assert(nv_gpu_sync(&count)==1);
  o.rt_capture=0;uint64_t raw_rejected=raw.bounds_rejected;
  assert(nv_gpu_draw_raw(&a,&o,(uint8_t*)scan,scan_z,640,NULL)==2 && raw.bounds_rejected==raw_rejected+1 && rt.offscreen_draws==1);
  puts("PASS: a draw the frustum check keeps off screen is still captured (8 triangles: 6 on screen, 2 off), with result 2 (nothing drawn); without capture it is rejected as before");
 }

 /* Generated normals: the quad is flat at z = 20 in object space, so each
  * captured vertex carries the normal +-z, through the draw's rows (here
  * the identity) into C space. */
 {
  nv_gpu_rt_set_frame_hook(NULL);
  scene(&a,&in,scan,scan_z,3,1);
  assert(nv_gpu_rt_apply(&frame)==1);
  const RtTri*t=(const RtTri*)rt.frame.tris.buffer->data;
  for(unsigned i=0;i<6;i++){const float w[3]={t[i].a[3],t[i].b[3],t[i].c[3]};
   for(int v=0;v<3;v++){assert(w[v]>=1.0f);RtVec n=rt_oct_decode(w[v]);assert(fabsf(fabsf(n.z)-1)<1e-3f && fabsf(n.x)<0.02f && fabsf(n.y)<0.02f);}}
  nv_gpu_rt_set_frame_hook(frame_hook);
  puts("PASS: generated normals: each captured vertex of a flat quad carries its +-z normal into C space");
 }

 /* The level baked in world space: five meshes while the camera pans
  * (each frame's rows are D times the last, D a clip-space translation).
  * The static BVH is built; once built, a mesh casts from it with nothing
  * captured routed anew, and the one the title stops drawing still casts.
  * A mesh that moves on its own is erased and traced per frame. */
 {
  nv_gpu_rt_set_frame_hook(NULL);rtw.bake=1;rt_world_setup();rt_info_clear(&rt.fixed.info);
  float meshes[5][4][4];for(unsigned k=0;k<5;k++){memcpy(meshes[k],vertices,sizeof vertices);meshes[k][0][0]+=10.0f+k;meshes[k][3][1]-=3.0f*k;}
  float rows[192][4];memcpy(rows,constants,sizeof rows);
  uint64_t builds=rtw.builds;
  for(unsigned f=0;f<24;f++){
   rows[96][3]=0.5f*(float)f;                                   /* clip x += 0.5 a frame */
   for(unsigned k=0;k<5;k++){
    if(k==3 && f>=20)continue;                                   /* mesh 3 no longer drawn */
    float moved[192][4];memcpy(moved,rows,sizeof moved);
    if(k==4 && f>=22)moved[97][3]=1.5f*(float)(f-21);            /* mesh 4 drives off */
    NvRawInput q=in;q.stream[0]=(NvRawStream){(const uint8_t*)meshes[k],sizeof meshes[k],16,2,4};q.constants=moved;q.rt_capture=1;
    assert(nv_gpu_draw_raw(&a,&q,(uint8_t*)scan,scan_z,640,NULL)==1);
   }
   {int r=nv_gpu_rt_apply(&frame);if(r!=1){fprintf(stderr,"world frame %u: apply %d declined camera=%llu surface=%llu empty=%llu fail_streak=%u\n",f,r,(unsigned long long)rt.declined_camera,(unsigned long long)rt.declined_surface,(unsigned long long)rt.declined_empty,rtw.fail_streak);abort();}}
   if(f>=1 && f<22)assert(fabs(rtw.pv[3]-0.5*(double)f)<1e-3);
   if(f==18)assert(rtw.builds>builds && rt_shadow_static==10 && rt_shadow_dynamic==0);    /* all five baked, nothing per frame */
   if(f==21)assert(rt_shadow_static==10 && rt_shadow_dynamic==0 && rtw.alive==5);        /* mesh 3 not drawn: still cast */
  }
  /* Mesh 4 moved: erased (its static triangles collapse), traced per frame. */
  assert(rtw.erased_moved==1 && rtw.alive==4 && rtw.dynamic_count==1 && rt_shadow_dynamic==2);
  {const RtTri*st=(const RtTri*)rt.fixed.tris.buffer->data;unsigned collapsed=0;
   for(unsigned i=0;i<10;i++)collapsed+=st[i].b[0]==st[i].a[0] && st[i].c[1]==st[i].a[1] && st[i].c[2]==st[i].a[2];assert(collapsed==2);}
  /* A cut no known mesh explains (each moves its own way): no camera, so
   * the frame is traced in its own C space from its capture alone. */
  {
   uint64_t fallbacks=rtw.fallbacks;
   for(unsigned k=0;k<5;k++){
    float cut[192][4];memcpy(cut,rows,sizeof cut);cut[96][3]=40.0f*(float)k-60.0f;cut[97][3]=-25.0f*(float)k;
    NvRawInput q=in;q.stream[0]=(NvRawStream){(const uint8_t*)meshes[k],sizeof meshes[k],16,2,4};q.constants=cut;q.rt_capture=1;
    assert(nv_gpu_draw_raw(&a,&q,(uint8_t*)scan,scan_z,640,NULL)==1);
   }
   assert(nv_gpu_rt_apply(&frame)==1 && rtw.fallbacks==fallbacks+1 && rt_shadow_static==0 && rt_shadow_dynamic==10);
  }
  rtw.bake=0;nv_gpu_rt_set_frame_hook(frame_hook);rt_world_setup();rt_info_clear(&rt.fixed.info);
  puts("PASS: a frame with no camera (a cut) is traced in its own C space from its capture alone, the static set unused");
  puts("PASS: world bake: the camera is solved from the baked meshes as it pans; the static BVH casts with nothing routed per frame, a mesh no longer drawn still casts, and a mesh that drives off is erased and traced per frame");
 }

 /* The executor has nothing to apply (no sun): the hook discards the scene. */
 hook_apply=0;hook_calls=0;uint64_t discarded=rt.discarded;rt_dispatches[8]=1;
 scene(&a,&in,scan,scan_z,2,1);scene(&b,&hud_in,hud,hud_z,1,0);
 assert(hook_calls==1 && rt.discarded==discarded+1 && !rt.frame_draws && rt_dispatches[8]==1);
 puts("PASS: a scene the executor does not shade is dropped at the switch, not carried into the next frame");

 assert(nv_gpu_sync(&count)==1);
 nv_gpu_report();
 return 0;
}
'''

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='qpr2-rt-frame-') as d:
        p = Path(d); (p / 'logs').mkdir()
        import qpr2_synthetic_vsh; qpr2_synthetic_vsh.write_header(p)
        for name in ['windows.h', 'd3d11.h', 'd3d11_3.h', 'd3dcompiler.h', 'dxgi.h']:
            (p / name).write_text('/* API above */\n')
        (p / 'fixture.c').write_text(api + 'ptrdiff_t xbox_GetMemoryOffset(void){return 0;}\n#include "' +
                                     str(k / 'nv2a_gpu_raster.c') + '"\n' + fixture + main)
        subprocess.run(['gcc', '-std=gnu11', '-O1', '-ffp-contract=off', '-Werror=implicit-function-declaration',
                        '-Werror=incompatible-pointer-types', '-fsanitize=undefined,float-cast-overflow',
                        '-fno-sanitize-recover=all', '-I' + str(p), '-I' + str(root / 'tools'), '-I' + str(k),
                        '-I' + str(root / 'third_party/xboxrecomp/src'), str(p / 'fixture.c'),
                        str(k / 'nv2a_vsh_interp.c'), str(k / 'nv2a_gpu_tiles.c'), '-pthread', '-lm',
                        '-o', str(p / 'fixture')], check=True)
        import os
        for scale in sys.argv[1:] or ['1', '2', '4']:
            print('RUN rt frame, render scale ' + scale, flush=True)
            for f in (p / 'shader-cache').glob('*'):
                f.unlink()
            env = dict(os.environ)
            if scale != '1':
                env['RECOMP_RENDER_SCALE'] = scale
            subprocess.run([str(p / 'fixture')], cwd=p, timeout=900, check=True, env=env)
