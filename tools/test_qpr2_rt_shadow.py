"""Ray-traced sun shadows: the shared kernels' C reference against brute force.

1. Random scenes (clustered, coplanar, duplicate-centroid and degenerate
   triangles included): the linear BVH's any-hit result equals testing
   every triangle, for many rays.
2. The first hit (the surface under a pixel) and any-hit-but-one against
   brute force.
3. A synthetic frame: a ground plane seen through QPR2's projection
   (clip.z = a*w + b, viewport c58/c59) and a floating occluder, through
   the trace (several rays into the sun's cone), the depth-aware filter and
   the upsampling apply: the ground under the occluder keeps ambient /
   (ambient + sun * N.L), a penumbra around it, nothing else changes; no
   self-shadowing on bare ground; depth normals where no triangle is
   captured; a caster behind the camera (negative w) shades the ground.
4. The split into the static and dynamic sets traces as one set would; the
   route carries captured C-space triangles and their normals into world
   space.
5. The world registry (nv2a_gpu_rt_world.inc) over a moving camera: the
   level baked once, the ATV erased and traced per frame once it moves,
   resets and back flips moving nothing, hit and smashed objects erased.
6. The HLSL kernels parse (glslangValidator's HLSL front end), when present.
No game files or GPU.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
k = root / 'third_party/xboxrecomp/src/kernel'

fixture = r'''
#include <assert.h>
#include <stdio.h>
#include "nv2a_gpu_rt_reference.h"
#include "nv2a_gpu_rt_capture.h"
static uint32_t rng=0x2545F491u;
static float uniform(float lo,float hi){rng=rng*1664525u+1013904223u;return lo+(hi-lo)*(float)(rng>>8)/16777216.0f;}
static int brute(const RtTri *t,uint32_t n,RtVec o,RtVec d,float tmin,float tmax)
{for(uint32_t i=0;i<n;i++)if(rt_tri_hit(o,d,t[i],tmin,tmax))return 1;return 0;}
static void random_scenes(void)
{
    static RtTri tris[4096];unsigned rays=0,hits=0;
    for(unsigned scene=0;scene<60;scene++){
        uint32_t n=1+(uint32_t)uniform(0,scene%3==0?8:4000);
        for(uint32_t i=0;i<n;i++){
            float cx=uniform(-50,50),cy=uniform(-50,50),cz=uniform(1,200),s=uniform(0.05f,8);
            if(scene%5==1){cx=floorf(cx/10)*10;cy=floorf(cy/10)*10;cz=floorf(cz/10)*10;}    /* shared centroids */
            if(scene%5==2)cz=40;                                                              /* coplanar */
            RtTri *t=&tris[i];
            float p[3][3];for(int v=0;v<3;v++){p[v][0]=cx+uniform(-s,s);p[v][1]=cy+uniform(-s,s);p[v][2]=cz+uniform(-s,s);}
            if(i%97==5){p[2][0]=p[1][0];p[2][1]=p[1][1];p[2][2]=p[1][2];}                    /* degenerate */
            for(int c=0;c<3;c++){t->a[c]=p[0][c];t->b[c]=p[1][c];t->c[c]=p[2][c];}t->a[3]=t->b[3]=t->c[3]=0;
        }
        RtReference r;assert(rt_reference_build(&r,tris,n));
        /* Every node box contains its subtree; every triangle is one leaf. */
        unsigned *seen=calloc(n,sizeof *seen);
        for(uint32_t i=0;i<n;i++){const RtNode *leaf=&r.nodes[n-1+i];assert(leaf->leaf<n);++seen[leaf->leaf];}
        for(uint32_t i=0;i<n;i++)assert(seen[i]==1);free(seen);
        for(unsigned ray=0;ray<400;ray++){
            RtVec o=rt_vec(uniform(-60,60),uniform(-60,60),uniform(0,220));
            RtVec d=rt_vec(uniform(-1,1),uniform(-1,1),uniform(-1,1));
            if(ray%7==0)d=rt_vec(0,0,1);if(ray%11==0)d=rt_vec(1,0,0);
            float tmin=uniform(0,0.5f),tmax=ray%3?1e30f:uniform(1,80);
            int expect=brute(tris,n,o,d,tmin,tmax),got=rt_reference_hit(&r,o,d,tmin,tmax);
            if(expect!=got){fprintf(stderr,"scene=%u n=%u ray=%u expect=%d got=%d\n",scene,n,ray,expect,got);abort();}
            ++rays;hits+=got;
        }
        rt_reference_free(&r);
    }
    printf("PASS: BVH any-hit equals brute force over %u rays in 60 random scenes (%u hits; clustered, coplanar, shared-centroid and degenerate triangles)\n",rays,hits);
}
/* The first hit and the skip variant against brute force. */
static void closest_hits(void)
{
    static RtTri tris[2048];unsigned rays=0,hits=0;
    for(unsigned scene=0;scene<30;scene++){
        uint32_t n=1+(uint32_t)uniform(0,scene%4==0?6:2000);
        for(uint32_t i=0;i<n;i++){
            float cx=uniform(-30,30),cy=uniform(-30,30),cz=uniform(1,100),sz=uniform(0.1f,6);RtTri *t=&tris[i];
            float q[3][3];for(int v=0;v<3;v++){q[v][0]=cx+uniform(-sz,sz);q[v][1]=cy+uniform(-sz,sz);q[v][2]=cz+uniform(-sz,sz);}
            for(int c=0;c<3;c++){t->a[c]=q[0][c];t->b[c]=q[1][c];t->c[c]=q[2][c];}t->a[3]=t->b[3]=t->c[3]=0;
        }
        RtReference r;assert(rt_reference_build(&r,tris,n));rt_reference_bind(0,&r);rtc_words=NULL;
        for(unsigned ray=0;ray<300;ray++){
            RtVec o=rt_vec(uniform(-40,40),uniform(-40,40),uniform(0,110)),d=rt_vec(uniform(-1,1),uniform(-1,1),uniform(-1,1));
            float tmax=ray%2?1e30f:uniform(1,60),best=tmax;uint32_t want=RT_NONE;
            for(uint32_t i=0;i<n;i++){float h=rt_tri_t(o,d,tris[i],0.0f,tmax);if(h>=0 && (h<best || (h==best && i<want))){best=h;want=i;}}
            float got_t;uint32_t got=rt_closest_hit(0u,o,d,0.0f,tmax,&got_t);
            if(got!=want && !(want!=RT_NONE && got!=RT_NONE && got_t==best)){fprintf(stderr,"closest scene=%u ray=%u want=%u got=%u\n",scene,ray,want,got);abort();}
            if(want!=RT_NONE){assert(got_t==best);++hits;
                /* Without the first triangle: the brute force over the rest. */
                int other=0;for(uint32_t i=0;i<n;i++)if(i!=want && rt_tri_hit(o,d,tris[i],0.0f,tmax)){other=1;break;}
                assert(rt_any_hit_skip(0u,o,d,0.0f,tmax,want)==other);}
            ++rays;
        }
        rt_reference_free(&r);
    }
    printf("PASS: BVH closest hit and any-hit-but-one equal brute force over %u rays in 30 scenes (%u hits)\n",rays,hits);
}
/* Ground point under a synthetic pixel (view space), 0 when it is not ground. */
static int ground_point(const RtShadowParams *p,unsigned x,unsigned y,RtVec *hit)
{
    float gx=rt_sample_coord(x,p->scale),gy=rt_sample_coord(y,p->scale);
    RtVec ray=rt_vec((gx-p->offset_x)/p->scale_x/1.33f,(gy-p->offset_y)/p->scale_y/1.77f,1);
    if(!(ray.y<0))return 0;
    *hit=rt_mul(ray,-3/ray.y);return 1;
}
/* How much of the sun a shaded ground pixel lost: 0 unchanged, 1 down to
 * ambient / (ambient + sun) (a third of green, N.L = 1). */
static float lost(uint32_t before,uint32_t after){float g0=(float)((before>>8)&255),g=(float)((after>>8)&255);return (g0-g)/(g0-g0/3);}
static void shade(const RtTri *tris,uint32_t n,const RtShadowParams *p,const uint32_t (*in)[2],uint32_t (*out)[2])
{
    RtReference r;assert(rt_reference_build(&r,tris,n));uint32_t words[RT_PARAM_WORDS];rt_reference_param_words(p,262144,262144,words);
    assert(rt_reference_frame(&r,NULL,words,in,out,NULL));rt_reference_free(&r);
}
static void synthetic_frame(unsigned scale)
{
    const unsigned W=RT_SYNTHETIC_W*scale,H=RT_SYNTHETIC_H*scale;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*out)[2]=calloc((size_t)W*H,sizeof *out);RtTri tris[4];RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);
    shade(tris,4,&p,(const uint32_t (*)[2])surface,out);
    unsigned core=0,partial=0,ground=0,far_changed=0,occluder_changed=0;float core_min=1;
    for(unsigned y=0;y<H;y++)for(unsigned x=0;x<W;x++){
        uint32_t before=surface[y*W+x][0],after=out[y*W+x][0];
        if(before==0xFF4040C0u){occluder_changed+=after!=before;continue;}
        if(before!=0xFF60A040u){assert(after==before);continue;}
        ++ground;RtVec hit;assert(ground_point(&p,x,y,&hit));
        float l=lost(before,after);
        if(fabsf(hit.x)<0.5f && hit.z>18.5f && hit.z<21.5f){++core;if(l<core_min)core_min=l;}
        else if(fabsf(hit.x)>4 || hit.z<14 || hit.z>26)far_changed+=after!=before;
        else partial+=l>0.02f && l<0.98f;
    }
    if(!(core>0 && core_min>=0.9f && !far_changed && !occluder_changed)){fprintf(stderr,"scale %u core=%u core_min=%.3f far_changed=%u occluder_changed=%u partial=%u\n",scale,core,core_min,far_changed,occluder_changed,partial);abort();}
    /* The GPU parameter words round-trip the floats the shader reads. */
    uint32_t words[RT_PARAM_WORDS],info[RT_INFO_WORDS];rt_reference_param_words(&p,262144,262144,words);float f;memcpy(&f,&words[22],4);assert(f==p.bias && words[3]==W);
    memcpy(&f,&words[23],4);assert(f==p.cone && words[34]==p.trace_scale && words[32]==RT_SYNTHETIC_W*p.trace_scale && words[35]==p.rays);
    rt_reference_info(tris,4,info);assert(info[0]==4 && info[1]<=info[4] && info[3]<=info[6] && !info[7] && !info[8]);
    printf("PASS: %ux synthetic frame (trace scale %u, %u rays): the ground under the occluder loses >= %.0f%% of the sun, %u penumbra pixels in between, nothing 2 units outside or on the occluder changes\n",
           scale,p.trace_scale,p.rays,core_min*100,partial);
    /* No acne: the same ground and occluder with the sun along the ground's
     * normal and nothing above them change nothing. */
    RtTri ground_only[2]={tris[0],tris[1]};
    shade(ground_only,2,&p,(const uint32_t (*)[2])surface,out);
    unsigned changed=0;for(unsigned i=0;i<W*H;i++)if(surface[i][0]!=0xFF4040C0u)changed+=out[i][0]!=surface[i][0];
    assert(!changed);
    /* No captured triangle under the pixels (the ground drawn by a draw the
     * capture leaves out): depth-derivative normals, the same shadow core. */
    RtTri occluder_only[2]={tris[2],tris[3]};
    shade(occluder_only,2,&p,(const uint32_t (*)[2])surface,out);
    float fallback_min=1;unsigned fallback_core=0;
    for(unsigned y=0;y<H;y++)for(unsigned x=0;x<W;x++){
        if(surface[y*W+x][0]!=0xFF60A040u)continue;RtVec hit;ground_point(&p,x,y,&hit);
        if(fabsf(hit.x)<0.5f && hit.z>18.5f && hit.z<21.5f){++fallback_core;float l=lost(surface[y*W+x][0],out[y*W+x][0]);if(l<fallback_min)fallback_min=l;}
    }
    assert(fallback_core && fallback_min>=0.9f);
    printf("PASS: %ux: no self-shadowing on a bare ground plane; with no captured triangle under the ground, depth normals still give the full shadow core\n",scale);
    free(surface);free(out);
}
/* A caster behind the camera: a square 2 units up and 1 to 5 units behind
 * it (w < 0 in clip space), the sun low behind the camera; the ground in
 * front gets its shadow where the analytic projection puts it. */
static void behind_camera(void)
{
    const unsigned scale=2,W=RT_SYNTHETIC_W*scale,H=RT_SYNTHETIC_H*scale;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*out)[2]=calloc((size_t)W*H,sizeof *out);RtTri tris[4];RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);
    for(unsigned i=0;i<W*H;i++)if(surface[i][0]==0xFF4040C0u){
        /* The synthetic occluder's pixels become ground (re-rendered below). */
        unsigned x=i%W,y=i/W;RtVec hit;float z;
        if(ground_point(&p,x,y,&hit)){z=(1.0008f*hit.z-0.5004f)/hit.z*16777215.0f;memcpy(&surface[i][1],&z,4);surface[i][0]=0xFF60A040u;}
    }
    RtVec sun=rt_normalize(rt_vec(0,1,-2));                      /* up 1, back 2 */
    p.sun_dir[0]=sun.x;p.sun_dir[1]=sun.y;p.sun_dir[2]=sun.z;     /* world (the synthetic frame's view space) */
    rt_synthetic_tri(&tris[2],rt_vec(-3,2,-5),rt_vec(3,2,-5),rt_vec(3,2,-1));
    rt_synthetic_tri(&tris[3],rt_vec(-3,2,-5),rt_vec(3,2,-1),rt_vec(-3,2,-1));
    shade(tris,4,&p,(const uint32_t (*)[2])surface,out);
    unsigned inside=0,shadowed=0,wrong=0;
    for(unsigned y=0;y<H;y++)for(unsigned x=0;x<W;x++){
        if(surface[y*W+x][0]!=0xFF60A040u)continue;RtVec hit;assert(ground_point(&p,x,y,&hit));
        /* Toward the sun (0,1,-2) from the ground at y=-3: y=2 after 5 up, 10 back. */
        float bx=hit.x,bz=hit.z-10;
        int in=fabsf(bx)<3 && bz>-5 && bz<-1,clear=fabsf(bx)>4.5f || bz<-6.5f || bz>0.5f;
        /* N.L = 1/sqrt(5): full shadow keeps ambient / (ambient + sun * N.L). */
        float keep=0.3f/(0.3f+0.6f*0.4472136f),g0=(float)((surface[y*W+x][0]>>8)&255),g=(float)((out[y*W+x][0]>>8)&255);
        float l=(g0-g)/(g0*(1-keep));
        if(in && fabsf(bx)<2 && bz>-4 && bz<-2){++inside;shadowed+=l>=0.9f;}
        if(clear && out[y*W+x][0]!=surface[y*W+x][0])++wrong;
    }
    if(!(inside>20 && shadowed==inside && !wrong)){fprintf(stderr,"behind inside=%u shadowed=%u wrong=%u\n",inside,shadowed,wrong);abort();}
    printf("PASS: a caster behind the camera (negative w) shades the %u ground pixels its shadow covers in front of the camera, and nothing else\n",inside);
    free(surface);free(out);
}
/* The GPU's bitonic schedule sorts like qsort, including past the
 * 1024-key local blocks (global passes), with the padding last. */
static void gpu_sort_schedule(void)
{
    for(uint32_t padded=1024;padded<=65536;padded*=4){
        RtKey *a=malloc(padded*sizeof *a),*b=malloc(padded*sizeof *b);uint32_t n=padded-padded/7;
        for(uint32_t i=0;i<padded;i++){a[i].code=i<n?(uint32_t)uniform(0,64)*(i%3?1u:4096u):0xFFFFFFFFu;a[i].index=i<n?i:0xFFFFFFFFu;}
        memcpy(b,a,padded*sizeof *a);
        rt_reference_gpu_sort(a,padded);qsort(b,padded,sizeof *b,rt_reference_compare);
        for(uint32_t i=0;i<padded;i++)assert(a[i].code==b[i].code && a[i].index==b[i].index);
        free(a);free(b);
    }
    printf("PASS: the GPU bitonic schedule (1024-key blocks, global passes, block merges) sorts 1024 to 65536 keys exactly as qsort, padding last\n");
}
/* The startup self-test's scene: the synthetic frame plus filler that no
 * sun ray reaches gives the same shadows through a 5004-triangle tree. */
static void selftest_scene(void)
{
    const unsigned scale=3,W=RT_SYNTHETIC_W*scale,H=RT_SYNTHETIC_H*scale,count=4+RT_SYNTHETIC_FILLER;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*a)[2]=calloc((size_t)W*H,sizeof *a),(*b)[2]=calloc((size_t)W*H,sizeof *b);
    RtTri *tris=malloc(count*sizeof *tris);RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);rt_reference_filler(tris+4,RT_SYNTHETIC_FILLER);
    shade(tris,4,&p,(const uint32_t (*)[2])surface,a);shade(tris,count,&p,(const uint32_t (*)[2])surface,b);
    unsigned shadowed=0;
    for(unsigned i=0;i<W*H;i++){assert(a[i][0]==b[i][0] && a[i][1]==surface[i][1]);shadowed+=a[i][0]!=surface[i][0];}
    assert(shadowed>100);
    printf("PASS: the startup self-test scene (synthetic frame plus %u filler triangles) shades %u pixels exactly as the 4-triangle scene\n",RT_SYNTHETIC_FILLER,shadowed);
    free(tris);free(surface);free(a);free(b);
}
/* Which draws cast (the executor's capture filter): world draws through
 * the frame's projection and viewport, whatever their model matrix; not
 * the HUD, orthographic draws or draws with another projection. */
static void capture_filter(void)
{
    /* QPR2's race projection: P00 1.33, P11 1.77, clip.z = 1.00288 w - 2.01904. */
    static float c[192][4];memset(c,0,sizeof c);
    const float P00=1.33f,P11=1.77f,A=1.00288f,B=-2.01904f;
    c[96][0]=P00;c[97][1]=P11;c[98][2]=A;c[98][3]=B;c[99][2]=1;
    c[58][0]=320;c[58][1]=-240;c[58][2]=16777215;c[59][0]=320;c[59][1]=240;
    const float fs[3]={320,-240,16777215},fo[3]={320,240,0};float near_w;
    assert(nv_rt_classify(1,(const float (*)[4])c,A,B,fs,fo,&near_w)==NV_RT_CAST);
    assert(fabsf(near_w-1.25f*(-B/A))<1e-4f);
    /* Model matrices: a rotation and translation, then a scale uneven
     * across the axes (QPR2's scaled models and LODs: 44% of the cast draws
     * of a race read as another camera when P00 came from row lengths). */
    float m[192][4];memcpy(m,c,sizeof m);
    for(int r=96;r<100;r++){float x=m[r][0],z=m[r][2];m[r][0]=0.6f*x-0.8f*z;m[r][2]=0.8f*x+0.6f*z;m[r][3]+=m[r][1]*5;}
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_CAST);
    for(int r=96;r<100;r++){m[r][0]*=2.5f;m[r][1]*=0.4f;m[r][2]*=1.3f;}
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_CAST);
    assert(nv_rt_classify(2,(const float (*)[4])c,A,B,fs,fo,&near_w)==NV_RT_NOT_WORLD);           /* pre-transformed HUD */
    memcpy(m,c,sizeof m);m[99][2]=0;m[99][3]=1;m[98][2]=0.001f;m[98][3]=0.5f;
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_NOT_PERSPECTIVE);      /* orthographic map */
    memcpy(m,c,sizeof m);m[98][2]=1.01f;m[98][3]=-0.1f;
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_OTHER_CAMERA);         /* a 3D HUD element's projection */
    memcpy(m,c,sizeof m);m[58][0]=64;m[59][0]=560;
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_OTHER_VIEWPORT);       /* a small viewport */
    memcpy(m,c,sizeof m);m[58][2]=16777215*0.1f;
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_OTHER_VIEWPORT);       /* a depth range of its own (a 3D HUD object) */
    memcpy(m,c,sizeof m);m[59][2]=16777215*0.9f;
    assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_OTHER_VIEWPORT);
    /* A projected shadow: the model squashed onto the ground plane y = 0
     * along the light (M = I - L n^T / (n.L) for n = up): rows coplanar. */
    {
        const float L[3]={0.6f,-0.7f,0.3f};float M[3][3];
        for(int i=0;i<3;i++)for(int j=0;j<3;j++)M[i][j]=(i==j)-L[i]*(j==1)/L[1];
        memcpy(m,c,sizeof m);
        for(int r=96;r<100;r++){float v[3]={c[r][0],c[r][1],c[r][2]};for(int j=0;j<3;j++)m[r][j]=v[0]*M[0][j]+v[1]*M[1][j]+v[2]*M[2][j];}
        assert(nv_rt_classify(1,(const float (*)[4])m,A,B,fs,fo,&near_w)==NV_RT_FLAT);
    }
    printf("PASS: capture filter: world draws through the frame's projection cast whatever their model matrix (unevenly scaled models included); pre-transformed, orthographic, other-projection, other-viewport (a depth range of its own included) and flattened (projected-shadow) draws do not\n");
}
/* The smooth normals' N.L: a ground quad whose vertex normals (world,
 * octahedral in the w slots) tilt from 60 degrees at x = -60 to upright at
 * x = 60, all of it under a caster above the camera, keeps ambient /
 * (ambient + sun * N.L) of the interpolated normal at each point -- one
 * smooth ramp across both triangles, where the face normal (upright) would
 * give one flat shade. */
static void smooth_ndotl(void)
{
    const unsigned scale=2,W=RT_SYNTHETIC_W*scale,H=RT_SYNTHETIC_H*scale;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*out)[2]=calloc((size_t)W*H,sizeof *out);RtTri tris[4];RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);
    for(unsigned i=0;i<W*H;i++)if(surface[i][0]==0xFF4040C0u){
        unsigned x=i%W,y=i/W;RtVec hit;float z;
        if(ground_point(&p,x,y,&hit)){z=(1.0008f*hit.z-0.5004f)/hit.z*16777215.0f;memcpy(&surface[i][1],&z,4);surface[i][0]=0xFF60A040u;}
    }
    const float tilt=1.04719755f;
    RtVec left=rt_vec(sinf(tilt),cosf(tilt),0),right=rt_vec(0,1,0);
    float el=rt_oct_encode(left),er=rt_oct_encode(right);
    tris[0].a[3]=el;tris[0].b[3]=er;tris[0].c[3]=er;
    tris[1].a[3]=el;tris[1].b[3]=er;tris[1].c[3]=el;
    rt_synthetic_tri(&tris[2],rt_vec(-80,2,0.5f),rt_vec(80,2,0.5f),rt_vec(80,2,300));
    rt_synthetic_tri(&tris[3],rt_vec(-80,2,0.5f),rt_vec(80,2,300),rt_vec(-80,2,300));
    shade(tris,4,&p,(const uint32_t (*)[2])surface,out);
    RtVec dl=rt_oct_decode(el),dr=rt_oct_decode(er);
    unsigned checked=0,off=0;int worst=0;
    for(unsigned y=0;y<H;y++)for(unsigned x=0;x<W;x++){
        if(surface[y*W+x][0]!=0xFF60A040u)continue;RtVec hit;assert(ground_point(&p,x,y,&hit));
        /* Within 60 units (past that one trace row spans several units of
         * grazing ground and the upsample takes another row's value). */
        if(fabsf(hit.x)>50 || hit.z>60)continue;
        float t=(hit.x+60)/120;RtVec nc=rt_add(rt_mul(dl,1-t),rt_mul(dr,t));
        RtVec nv=rt_normalize(nc);
        float n=nv.y,keep=0.3f/(0.3f+0.6f*n);
        int want=(int)(0xA0*keep+0.5f),got=(int)((out[y*W+x][0]>>8)&255),d=abs(want-got);
        if(d>worst)worst=d;off+=d>3;++checked;
    }
    if(!(checked>500 && off*200<=checked && worst<=6)){fprintf(stderr,"smooth checked=%u off=%u worst=%d\n",checked,off,worst);abort();}
    /* The octahedral code: unit vectors back within half a degree. */
    float worst_angle=0;
    for(unsigned i=0;i<20000;i++){
        float u=uniform(-1,1),v=uniform(-1,1),w=uniform(-1,1);RtVec n=rt_normalize(rt_vec(u,v,w));
        float e=rt_oct_encode(n);assert(e>=1.0f && e<2.0f);
        float c=rt_dot(rt_oct_decode(e),n),ang=acosf(fminf(1,c));if(ang>worst_angle)worst_angle=ang;
    }
    assert(worst_angle<0.5f*3.14159f/180);
    printf("PASS: smooth normals' N.L: %u fully shadowed ground pixels follow the interpolated normal across both triangles (%u off by more than 3 of 255, worst %d); octahedral normals within %.2f degrees\n",
           checked,off,worst,worst_angle*180/3.14159f);
    free(surface);free(out);
}
/* The two sets: ground (and filler) static, the occluder dynamic, trace
 * exactly as one set holding everything; either set alone or empty works. */
static void split_sets(void)
{
    const unsigned scale=2,W=RT_SYNTHETIC_W*scale,H=RT_SYNTHETIC_H*scale,count=4+RT_SYNTHETIC_FILLER;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*a)[2]=calloc((size_t)W*H,sizeof *a),(*b)[2]=calloc((size_t)W*H,sizeof *b);
    RtTri *tris=malloc(count*sizeof *tris),*fixed=malloc(count*sizeof *tris);RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);rt_reference_filler(tris+4,RT_SYNTHETIC_FILLER);
    fixed[0]=tris[0];fixed[1]=tris[1];memcpy(fixed+2,tris+4,RT_SYNTHETIC_FILLER*sizeof *tris);
    uint32_t words[RT_PARAM_WORDS];rt_reference_param_words(&p,262144,262144,words);
    RtReference all,st,dy;assert(rt_reference_build(&all,tris,count) && rt_reference_build(&st,fixed,count-2) && rt_reference_build(&dy,tris+2,2));
    assert(rt_reference_frame(&all,NULL,words,(const uint32_t (*)[2])surface,a,NULL));
    assert(rt_reference_frame(&st,&dy,words,(const uint32_t (*)[2])surface,b,NULL));
    unsigned shadowed=0;for(unsigned i=0;i<W*H;i++){assert(a[i][0]==b[i][0]);shadowed+=a[i][0]!=surface[i][0];}
    assert(shadowed>100);
    assert(rt_reference_frame(NULL,&all,words,(const uint32_t (*)[2])surface,b,NULL));
    for(unsigned i=0;i<W*H;i++)assert(a[i][0]==b[i][0]);
    /* Nothing in either set: depth normals, nothing shadowed. */
    assert(rt_reference_frame(NULL,NULL,words,(const uint32_t (*)[2])surface,b,NULL));
    for(unsigned i=0;i<W*H;i++)assert(b[i][0]==surface[i][0]);
    printf("PASS: static ground + dynamic occluder shade %u pixels exactly as one set, or the dynamic set alone; empty sets shade nothing\n",shadowed);
    rt_reference_free(&all);rt_reference_free(&st);rt_reference_free(&dy);free(tris);free(fixed);free(surface);free(a);free(b);
}
/* The route: a world triangle drawn through a turned, moved camera,
 * captured in C space (clip x, y, w) with its normal carried by the draw's
 * rows, comes back to its world points and normal. */
static void route(void)
{
    const double P00=1.33,P11=1.77,A=1.00288,B=-2.01904;
    double yaw=0.7,pitch=-0.25,c=cos(yaw),s_=sin(yaw),cp=cos(pitch),sp=sin(pitch);
    /* V: world -> view (rotation by yaw then pitch, eye at (30, 5, -12)). */
    double R[9]={c,0,-s_, s_*sp,cp,c*sp, s_*cp,-sp,c*cp},eye[3]={30,5,-12},V[16],Pm[16]={P00,0,0,0, 0,P11,0,0, 0,0,A,B, 0,0,1,0},PV[16];
    for(int i=0;i<3;i++){for(int k=0;k<3;k++)V[i*4+k]=R[i*3+k];V[i*4+3]=-(R[i*3]*eye[0]+R[i*3+1]*eye[1]+R[i*3+2]*eye[2]);}
    V[12]=V[13]=V[14]=0;V[15]=1;
    for(int i=0;i<4;i++)for(int j=0;j<4;j++){double t=0;for(int k=0;k<4;k++)t+=Pm[i*4+k]*V[k*4+j];PV[i*4+j]=t;}
    /* PV^-1 by Gauss-Jordan. */
    double m[4][8];for(int i=0;i<4;i++)for(int j=0;j<4;j++){m[i][j]=PV[i*4+j];m[i][4+j]=i==j;}
    for(int col=0;col<4;col++){int piv=col;for(int r=col+1;r<4;r++)if(fabs(m[r][col])>fabs(m[piv][col]))piv=r;
        for(int j=0;j<8;j++){double t=m[col][j];m[col][j]=m[piv][j];m[piv][j]=t;}
        double inv=1/m[col][col];for(int j=0;j<8;j++)m[col][j]*=inv;
        for(int r=0;r<4;r++)if(r!=col){double f=m[r][col];for(int j=0;j<8;j++)m[r][j]-=f*m[col][j];}}
    RtShadowParams p;memset(&p,0,sizeof p);p.scale=1;p.a=(float)A;p.b=(float)B;
    for(int i=0;i<16;i++){p.pv[i]=(float)PV[i];p.ipv[i]=(float)m[i/4][4+i%4];}
    uint32_t words[RT_PARAM_WORDS];rt_reference_param_words(&p,1,1,words);rtc_words=words;
    float worst=0,worst_n=0;
    for(unsigned t=0;t<500;t++){
        RtTri ct;memset(&ct,0,sizeof ct);RtVec world[3];
        float cx=uniform(-60,90),cy=uniform(-5,10),cz=uniform(-40,80);
        for(int v=0;v<3;v++){world[v]=rt_vec(cx+uniform(-4,4),cy+uniform(-4,4),cz+uniform(-4,4));
            double X[4]={world[v].x,world[v].y,world[v].z,1},q[4];for(int i=0;i<4;i++){q[i]=0;for(int k=0;k<4;k++)q[i]+=PV[i*4+k]*X[k];}
            float *dst=v==0?ct.a:(v==1?ct.b:ct.c);dst[0]=(float)q[0];dst[1]=(float)q[1];dst[2]=(float)q[3];}
        if(fabsf(ct.a[2])<0.5f || fabsf(ct.b[2])<0.5f || fabsf(ct.c[2])<0.5f)continue;
        RtVec n=rt_normalize(rt_vec(uniform(-1,1),uniform(-1,1),uniform(-1,1)));
        RtVec r0=rt_vec((float)PV[0],(float)PV[1],(float)PV[2]),r1=rt_vec((float)PV[4],(float)PV[5],(float)PV[6]),r3=rt_vec((float)PV[12],(float)PV[13],(float)PV[14]);
        ct.a[3]=ct.b[3]=ct.c[3]=rt_oct_encode(rt_normal_to_c(n,r0,r1,r3));ct.d[0]=7;
        RtTri w=rt_route(ct);
        float back[3][3]={{w.a[0],w.a[1],w.a[2]},{w.b[0],w.b[1],w.b[2]},{w.c[0],w.c[1],w.c[2]}};
        for(int v=0;v<3;v++){RtVec d=rt_sub(rt_vec(back[v][0],back[v][1],back[v][2]),world[v]);float e=sqrtf(rt_dot(d,d));if(e>worst)worst=e;}
        float ang=acosf(fminf(1,rt_dot(rt_oct_decode(w.a[3]),n)));if(ang>worst_n)worst_n=ang;
        assert(w.d[0]==7);
    }
    assert(worst<0.02f && worst_n<1.0f*3.14159f/180);
    RtTri none;memset(&none,0,sizeof none);none.a[2]=none.b[2]=none.c[2]=5;none.a[3]=none.b[3]=none.c[3]=-1;assert(rt_route(none).a[3]<0);
    printf("PASS: route: captured C-space triangles come back to their world points (worst %.4f units) and normals (worst %.2f degrees)\n",worst,worst_n*180/3.14159f);
}
/* A vertex-lit surface (d[2] = 1: its light baked into its colours) turned
 * from the sun is shaded by the unlit share (parameter 20); with the share
 * 0, or a surface the title lights itself, it is left alone. Debug mode 3
 * tints a shadow by its caster's category (d[1]). */
static void unlit_and_categories(void)
{
    const unsigned scale=1,W=RT_SYNTHETIC_W,H=RT_SYNTHETIC_H;
    uint32_t (*surface)[2]=calloc((size_t)W*H,sizeof *surface),(*out)[2]=calloc((size_t)W*H,sizeof *out);RtTri tris[4];RtShadowParams p;
    rt_reference_synthetic(scale,tris,surface,&p);p.radius=0;
    /* The sun below the horizon side: from under the ground (it faces away). */
    p.sun_dir[0]=0;p.sun_dir[1]=-1;p.sun_dir[2]=0;
    RtTri ground[2]={tris[0],tris[1]};
    shade(ground,2,&p,(const uint32_t (*)[2])surface,out);
    /* (The occluder's pixels have no triangle here: depth normals at its
     * edges may face the low sun and catch the ground's shadow.) */
    unsigned changed=0;for(unsigned i=0;i<W*H;i++)if(surface[i][0]==0xFF60A040u)changed+=out[i][0]!=surface[i][0];
    assert(!changed);                                            /* lit by the title: its own business */
    ground[0].d[2]=ground[1].d[2]=1;p.unlit=0.5f;
    shade(ground,2,&p,(const uint32_t (*)[2])surface,out);
    unsigned shaded=0,wrong=0;
    for(unsigned i=0;i<W*H;i++){
        if(surface[i][0]!=0xFF60A040u){wrong+=out[i][0]!=surface[i][0] && surface[i][0]!=0xFF4040C0u;continue;}
        /* keep = ambient / (ambient + sun * 0.5) = 0.3 / 0.6 */
        int want=(int)(0xA0*0.5f+0.5f),got=(int)((out[i][0]>>8)&255);shaded+=abs(want-got)<=2;
    }
    assert(shaded>500 && !wrong);
    p.unlit=0;shade(ground,2,&p,(const uint32_t (*)[2])surface,out);
    changed=0;for(unsigned i=0;i<W*H;i++)if(surface[i][0]==0xFF60A040u)changed+=out[i][0]!=surface[i][0];assert(!changed);
    /* Mode 3: the occluder's shadow tinted by its category (3, moving: blue). */
    rt_reference_synthetic(scale,tris,surface,&p);p.radius=0;p.mode=3;
    tris[2].d[1]=tris[3].d[1]=3;
    shade(tris,4,&p,(const uint32_t (*)[2])surface,out);
    unsigned blue=0,other=0;
    for(unsigned i=0;i<W*H;i++)if(out[i][0]!=surface[i][0]){
        uint32_t c=out[i][0],c0=surface[i][0];int r=(int)((c>>16)&255),b=(int)(c&255),r0=(int)((c0>>16)&255),b0=(int)(c0&255);
        if(b>b0 && r<=r0)++blue;else ++other;               /* toward (40, 90, 255) */
    }
    assert(blue>10 && !other);
    printf("PASS: a vertex-lit surface turned from the sun keeps the unlit share (%u ground pixels at half light), a title-lit one is left alone; debug mode 3 tints a shadow by its caster's category (%u blue)\n",shaded,blue);
    free(surface);free(out);
}
/* The portable count of leading zeros (MSVC has no __builtin_clz). */
static void leading_zeros(void)
{
    assert(rt_clz(0)==32);
    uint32_t r=1;
    for(unsigned i=0;i<200000;i++){r=r*1664525u+1013904223u;uint32_t x=r>>(i%32);if(x)assert(rt_clz(x)==(uint32_t)__builtin_clz(x));}
    printf("PASS: portable rt_clz equals __builtin_clz over 200000 values\n");
}
int main(void){capture_filter();smooth_ndotl();split_sets();route();unlit_and_categories();leading_zeros();random_scenes();closest_hits();synthetic_frame(1);synthetic_frame(2);synthetic_frame(3);behind_camera();gpu_sort_schedule();selftest_scene();return 0;}
'''

# The world registry over a scripted race (its renderer inputs stubbed).
world_fixture = r'''
/* The world registry (nv2a_gpu_rt_world.inc) against a scripted level. */
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
/* The renderer's pieces the world registry reads. */
typedef struct {uint64_t key;unsigned triangles;float lo[4],hi[4];} NvRawMesh;
typedef struct {float constants[192][4];} NvRawDraw;
typedef struct {float a,b,p00,p11;float scale[3],offset[3];float sun_dir[3],sun[3],ambient[3];} NvRtFrame;
static struct {NvRawMesh mesh[128];} raw;
static struct {int selftest;} g;
#define NV_RT_STATIC_CAPACITY 1048576u
#include "nv2a_gpu_rt_world.inc"
#define A 1.00288
#define B -2.01904
#define NSTATIC 48
enum {ATV=100,SIGN=101,CRATE=102};
typedef struct {unsigned mesh;double m[16];int drawn;} Obj;
static Obj objs[128];static unsigned nobj;
static double P[16]={1.33,0,0,0, 0,1.77,0,0, 0,0,A,B, 0,0,1,0};
static void translate(double m[16],double x,double y,double z,double yaw)
{
    double c=cos(yaw),s=sin(yaw);double t[16]={c,0,s,x, 0,1,0,y, -s,0,c,z, 0,0,0,1};memcpy(m,t,sizeof t);
}
/* The view of a camera at eye looking along f, rolled by roll. */
static void view(double v[16],const double eye[3],const double f_in[3],double roll)
{
    double f[3],n=sqrt(f_in[0]*f_in[0]+f_in[1]*f_in[1]+f_in[2]*f_in[2]);for(int k=0;k<3;k++)f[k]=f_in[k]/n;
    double up[3]={0,1,0},r[3]={up[1]*f[2]-up[2]*f[1],up[2]*f[0]-up[0]*f[2],up[0]*f[1]-up[1]*f[0]};
    n=sqrt(r[0]*r[0]+r[1]*r[1]+r[2]*r[2]);for(int k=0;k<3;k++)r[k]/=n;
    double u[3]={f[1]*r[2]-f[2]*r[1],f[2]*r[0]-f[0]*r[2],f[0]*r[1]-f[1]*r[0]};
    double c=cos(roll),s=sin(roll),rr[3],uu[3];for(int k=0;k<3;k++){rr[k]=c*r[k]+s*u[k];uu[k]=-s*r[k]+c*u[k];}
    double t[16]={rr[0],rr[1],rr[2],-(rr[0]*eye[0]+rr[1]*eye[1]+rr[2]*eye[2]),
                  uu[0],uu[1],uu[2],-(uu[0]*eye[0]+uu[1]*eye[1]+uu[2]*eye[2]),
                  f[0],f[1],f[2],-(f[0]*eye[0]+f[1]*eye[1]+f[2]*eye[2]),0,0,0,1};
    memcpy(v,t,sizeof t);
}
static const double sun_world[3]={0.36,0.8,0.48};
static unsigned ids[128];
/* One frame: every drawn object through PV, then the registry. */
static int frame(const double pv[16])
{
    for(unsigned i=0;i<nobj;i++){
        ids[i]=RT_FRAME_DRAWS;
        if(!objs[i].drawn)continue;
        double r[16];rt_mat_mul(pv,objs[i].m,r);NvRawDraw d;memset(&d,0,sizeof d);
        for(int a=0;a<4;a++)for(int k=0;k<4;k++)d.constants[96+a][k]=(float)r[a*4+k];
        ids[i]=rt_world_note(&raw.mesh[objs[i].mesh],&d);
    }
    NvRtFrame f;memset(&f,0,sizeof f);f.a=(float)A;f.b=(float)B;f.scale[0]=320;f.scale[1]=-240;f.scale[2]=16777215;
    /* The frame's sun in C space (x, y, w rows of PV). */
    double c[3];for(int k=0;k<3;k++){int row=k==2?3:k;c[k]=pv[row*4]*sun_world[0]+pv[row*4+1]*sun_world[1]+pv[row*4+2]*sun_world[2];}
    double n=sqrt(c[0]*c[0]+c[1]*c[1]+c[2]*c[2]);for(int k=0;k<3;k++)f.sun_dir[k]=(float)(c[k]/n);
    int ok=rt_world_frame(&f);
    if(ok){rtw.reset_static=0;if(rtw.rebuild)rt_world_built();}
    return ok;
}
/* A draw's status without its category bits (2-5); raw_status_of keeps them. */
static uint32_t raw_status_of(unsigned i){return ids[i]<RT_FRAME_DRAWS?rtw.status[ids[i]]:0xFFFFFFFFu;}
static uint32_t status_of(unsigned i){uint32_t s=raw_status_of(i);return s==0xFFFFFFFFu?s:(s&~0x3Cu);}
/* The registry's world is the space of whatever it bootstrapped from: T
 * maps this test's world into it. */
static double T[16];
static int entry_alive_at(uint64_t key,const double m_test[16])
{
    double m[16];rt_mat_mul(T,m_test,m);
    for(unsigned e=0;e<rtw.entries;e++)if(rtw.entry[e].alive && rtw.entry[e].key==key && rt_mat_distance(rtw.entry[e].m,m)<0.5)return 1;
    return 0;
}
int main(void)
{
    setvbuf(stdout,NULL,_IONBF,0);
    rtw.enabled=1;rtw.bake=1;rt_world_setup();
    uint32_t rng=12345;
    /* The level: 40 unique landscape and scenery meshes, 8 copies of one
     * crate, a sign; the player's ATV. */
    for(unsigned i=0;i<NSTATIC+3;i++){
        NvRawMesh *m=&raw.mesh[i];m->key=0x1000+i;m->triangles=200+i;
        for(int k=0;k<3;k++){m->lo[k]=-2;m->hi[k]=2;}m->lo[3]=m->hi[3]=1;
    }
    raw.mesh[40].key=0xC4A7E;raw.mesh[NSTATIC].key=0xA7F;raw.mesh[NSTATIC+1].key=0x5160;
    for(unsigned i=0;i<NSTATIC;i++){
        Obj *o=&objs[nobj++];o->mesh=i<40?i:40;o->drawn=1;
        rng=rng*1664525u+1013904223u;double x=(double)(rng>>8)/16777216.0*120-60;
        rng=rng*1664525u+1013904223u;double z=(double)(rng>>8)/16777216.0*300;
        rng=rng*1664525u+1013904223u;double yaw=(double)(rng>>8)/16777216.0*6.28;
        if(i<8){x=(i%4)*60.0-90;z=(i/4)*150.0;yaw=0;}           /* landscape at the origin's grid */
        translate(o->m,x,-1,z,yaw);
    }
    unsigned atv=nobj++,sign=nobj++;
    objs[atv].mesh=NSTATIC;objs[atv].drawn=1;objs[sign].mesh=NSTATIC+1;objs[sign].drawn=1;
    translate(objs[sign].m,4,0,90,0);
    double atv_pos[3]={0,0,10},pv[16],v[16];
    unsigned frames=0;
    /* The countdown: everything still for 30 frames. */
    for(;frames<30;frames++){
        translate(objs[atv].m,atv_pos[0],atv_pos[1],atv_pos[2],0);
        double eye[3]={atv_pos[0],atv_pos[1]+2,atv_pos[2]-6},fw[3]={0,-0.2,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
        assert(frame(pv));
    }
    assert(rtw.builds>=1);
    {   /* T from mesh 0's entry. */
        int e0=-1;for(unsigned e=0;e<rtw.entries;e++)if(rtw.entry[e].key==raw.mesh[0].key)e0=(int)e;
        assert(e0>=0);double inv[16];assert(rt_mat_inverse(objs[0].m,inv));rt_mat_mul(rtw.entry[e0].m,inv,T);
    }
    for(unsigned i=0;i<NSTATIC;i++)assert(status_of(i)==0u);
    assert(status_of(sign)==0u && status_of(atv)==0u);             /* the still ATV is baked for now */
    /* The race: the ATV drives off (0.4 units a frame) with the chase camera. */
    unsigned atv_static_after=0;
    for(;frames<200;frames++){
        atv_pos[2]+=0.4;atv_pos[0]=3*sin(frames*0.02);
        translate(objs[atv].m,atv_pos[0],atv_pos[1],atv_pos[2],0.3*sin(frames*0.02));
        double eye[3]={atv_pos[0],atv_pos[1]+2,atv_pos[2]-6},fw[3]={0,-0.2,1};view(v,eye,fw,0.0);rt_mat_mul(P,v,pv);
        assert(frame(pv));
        assert(status_of(atv)==1u);                                  /* traced from this frame only (a rigid chase camera locks it, low on the screen: it still casts) */
        atv_static_after+=entry_alive_at(raw.mesh[NSTATIC].key,objs[atv].m);
        for(unsigned i=0;i<NSTATIC;i++)assert(status_of(i)==0u);
    }
    assert(!atv_static_after && rt_key_dynamic(raw.mesh[NSTATIC].key));
    {unsigned alive_atv=0;for(unsigned e=0;e<rtw.entries;e++)alive_atv+=rtw.entry[e].alive && rtw.entry[e].key==raw.mesh[NSTATIC].key;assert(!alive_atv);}
    printf("PASS: world bake: %u static meshes baked during the countdown; the ATV, baked while still, is erased the frame it moves and traced per frame after; no static mesh ever re-captured (builds=%llu)\n",NSTATIC+1,(unsigned long long)rtw.builds);
    /* A reset: the ATV teleports 40 units back, the camera cuts and zooms
     * out; then a back flip (the camera rolls); the static set is unchanged. */
    unsigned entries=rtw.entries,promoted=(unsigned)rtw.promoted;
    for(unsigned k=0;k<60;k++,frames++){
        if(k==0){atv_pos[2]-=40;atv_pos[0]=-5;}
        translate(objs[atv].m,atv_pos[0],atv_pos[1]+(k<30?0:2*sin(k*0.2)),atv_pos[2],k*0.1);
        double eye[3]={atv_pos[0]+(k<10?8:0),atv_pos[1]+(k<10?9:2),atv_pos[2]-(k<10?14:6)},fw[3]={0,k<10?-0.6:-0.2,1};
        view(v,eye,fw,k>=30?(k-30)*0.21:0);rt_mat_mul(P,v,pv);
        assert(frame(pv));
        for(unsigned i=0;i<NSTATIC;i++)assert(status_of(i)==0u);
        assert(status_of(atv)==1u);
    }
    assert(rtw.entries==entries && rtw.promoted==promoted && !rtw.erased_gone);
    for(unsigned i=0;i<NSTATIC;i++)assert(entry_alive_at(raw.mesh[objs[i].mesh].key,objs[i].m));
    printf("PASS: world bake: a reset (teleport, camera cut and zoom) and a back flip (camera roll) move no static mesh and bake no new copy\n");
    /* The sun, world space, averaged: the level's. */
    {float s[3];rt_world_sun(s);double w[3];for(int k=0;k<3;k++)w[k]=T[k*4]*sun_world[0]+T[k*4+1]*sun_world[1]+T[k*4+2]*sun_world[2];
     double d=s[0]*w[0]+s[1]*w[1]+s[2]*w[2];
     double n=sqrt(sun_world[0]*sun_world[0]+sun_world[1]*sun_world[1]+sun_world[2]*sun_world[2]);assert(d/n>0.99999);}
    /* The sign is hit: it flies off (moved), erased, traced per frame. */
    {
        double eye[3]={atv_pos[0],atv_pos[1]+2,atv_pos[2]-6},fw[3]={0,-0.2,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
        for(unsigned k=0;k<10;k++,frames++){
            translate(objs[sign].m,4+k*0.5,k*0.3,90+k*0.2,k*0.4);
            assert(frame(pv));
            if(k)assert(status_of(sign)==1u);
        }
        assert(rtw.erased_moved>=2 && !entry_alive_at(raw.mesh[NSTATIC+1].key,objs[sign].m));
        /* A crate ahead is smashed: no longer drawn while in view: erased after 8 frames. */
        unsigned crate=0;
        for(unsigned i=40;i<NSTATIC;i++){
            double c[4];for(int r=0;r<4;r++)c[r]=pv[r*4]*objs[i].m[3]+pv[r*4+1]*objs[i].m[7]+pv[r*4+2]*objs[i].m[11]+pv[r*4+3];
            if(c[3]>15 && c[3]<150 && fabs(c[0])<0.5*c[3] && fabs(c[1])<0.5*c[3]){crate=i;break;}
        }
        if(!crate){translate(objs[41].m,atv_pos[0]+1,-1,atv_pos[2]+30,0);crate=41;
            for(unsigned k=0;k<3;k++,frames++)assert(frame(pv));}     /* a crate placed ahead, baked */
        assert(entry_alive_at(raw.mesh[40].key,objs[crate].m));
        objs[crate].drawn=0;
        unsigned killed_at=0;
        for(unsigned k=1;k<=12 && !killed_at;k++,frames++){assert(frame(pv));if(!entry_alive_at(raw.mesh[40].key,objs[crate].m))killed_at=k;}
        assert(killed_at==8);
        /* The other crates (the same mesh) stay baked. */
        unsigned others=0;for(unsigned i=40;i<NSTATIC;i++)if(i!=crate)others+=entry_alive_at(raw.mesh[40].key,objs[i].m);
        assert(others==NSTATIC-41);
        printf("PASS: world bake: a hit sign is erased and traced per frame as it flies; a smashed crate (no longer drawn in view) is erased after 8 frames, its 7 copies stay\n");
    }
    /* Out of view: the title stops drawing half the level (behind the
     * camera); it stays baked. */
    {
        double eye[3]={0,30,150},fw[3]={0,-0.3,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
        for(unsigned i=0;i<NSTATIC;i++){double c[4];for(int r=0;r<4;r++)c[r]=pv[r*4]*objs[i].m[3]+pv[r*4+1]*objs[i].m[7]+pv[r*4+2]*objs[i].m[11]+pv[r*4+3];
            if(c[3]<0)objs[i].drawn=0;}
        unsigned gone=(unsigned)rtw.erased_gone;
        for(unsigned k=0;k<40;k++,frames++)assert(frame(pv));
        assert(rtw.erased_gone==gone);
        unsigned kept=0;for(unsigned i=0;i<NSTATIC;i++)if(!objs[i].drawn)kept+=entry_alive_at(raw.mesh[objs[i].mesh].key,objs[i].m);
        assert(kept>0);
        printf("PASS: world bake: %u meshes the title stops drawing behind the camera stay baked\n",kept);
    }
    /* A new level: nothing drawn is known; the world starts over within 10 frames. */
    {
        for(unsigned i=0;i<nobj;i++)objs[i].drawn=0;
        for(unsigned i=0;i<16;i++){raw.mesh[60+i].key=0x9000+i;raw.mesh[60+i].triangles=100;for(int k=0;k<3;k++){raw.mesh[60+i].lo[k]=-1;raw.mesh[60+i].hi[k]=1;}
            Obj *o=&objs[nobj+i];o->mesh=60+i;o->drawn=1;translate(o->m,i*5.0-40,0,40+i*3.0,0);}
        nobj+=16;
        uint64_t resets=rtw.resets;
        double eye[3]={0,3,0},fw[3]={0,-0.1,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
        unsigned shaded=0;for(unsigned k=0;k<14;k++,frames++)shaded+=frame(pv);
        assert(rtw.resets==resets+1 && shaded>0 && !rt_key_dynamic(raw.mesh[NSTATIC].key));
        printf("PASS: world bake: a new level (nothing drawn is known) starts the world over\n");
    }
    /* A HUD object locked to the view (the direction arrow: its clip-space
     * origin fixed while the camera moves, its rotation turning) casts
     * nothing; it does when RECOMP_RT_SHADOW_VIEW_LOCKED keeps it. Status
     * bits 2-5 carry each draw's category. */
    {
        raw.mesh[90].key=0xA770;raw.mesh[90].triangles=24;for(int k=0;k<3;k++){raw.mesh[90].lo[k]=-1;raw.mesh[90].hi[k]=1;}
        unsigned arrow=nobj++;objs[arrow].mesh=90;objs[arrow].drawn=1;
        unsigned locked_frames=0,static_cat=0;
        for(unsigned k=0;k<12;k++,frames++){
            double eye[3]={k*0.7,3,k*1.3},fw[3]={0.1*k,-0.1,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
            /* The arrow: 6 units ahead and 2 up of the camera, turning. */
            double local[16],inv[16];translate(local,0,2,6,k*0.3);assert(rt_mat_inverse(v,inv));rt_mat_mul(inv,local,objs[arrow].m);
            assert(frame(pv));
            if(status_of(arrow)==0u)++locked_frames;
            for(unsigned i=60;i<76;i++)if(objs[i].drawn)static_cat+=((raw_status_of(i)>>2)&15u)==1u;
        }
        assert(locked_frames>=8 && rtw.view_locked_high>=8 && static_cat>40);
        rtw.keep_view_locked=1;
        for(unsigned k=12;k<16;k++,frames++){
            double eye[3]={k*0.7,3,k*1.3},fw[3]={0.1*k,-0.1,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
            double local[16],inv[16];translate(local,0,2,6,k*0.3);assert(rt_mat_inverse(v,inv));rt_mat_mul(inv,local,objs[arrow].m);
            assert(frame(pv));
            assert((raw_status_of(arrow)&1u) && ((raw_status_of(arrow)>>2)&15u)==5u);
        }
        rtw.keep_view_locked=0;objs[arrow].drawn=0;
        printf("PASS: a mesh locked to the view (a 3D HUD arrow) casts nothing after 3 frames (%u of 12), and casts as category 5 when kept; known statics carry category 1\n",locked_frames);
    }
    /* Without the bake (the default): the camera and the sun as before,
     * but every draw traced from its frame and nothing rebuilt or erased. */
    {
        rtw.bake=0;
        double eye[3]={0,3,0},fw[3]={0,-0.1,1};view(v,eye,fw,0);rt_mat_mul(P,v,pv);
        uint64_t builds=rtw.builds;
        for(unsigned k=0;k<30;k++,frames++){
            assert(frame(pv));
            for(unsigned i=0;i<nobj;i++)if(objs[i].drawn)assert(status_of(i)==1u);
            assert(!rtw.rebuild && !rtw.erase);
        }
        assert(rtw.builds==builds && rtw.alive>0);
        printf("PASS: without the bake every draw is traced from its own frame (the registry still finds the camera); nothing is rebuilt or erased\n");
    }
    return 0;
}
'''

if __name__ == '__main__':
    # The Windows build uses MSVC: no GCC built-ins in the shared and host files.
    for name in ['nv2a_gpu_rt.inc', 'nv2a_gpu_rt_reference.h', 'nv2a_gpu_rt_host.inc', 'nv2a_gpu_rt_capture.h', 'nv2a_gpu_rt_world.inc']:
        text = (k / name).read_text()
        code = '\n'.join(line.split('/*')[0] for line in text.splitlines())
        assert '__builtin_' not in code and '__attribute__' not in code, name
    print('PASS: the ray-tracing C sources use no GCC built-ins (MSVC builds them)')
    with tempfile.TemporaryDirectory(prefix='qpr2-rt-shadow-') as d:
        p = Path(d)
        (p / 'fixture.c').write_text(fixture)
        subprocess.run(['gcc', '-std=gnu11', '-O1', '-ffp-contract=off', '-fsanitize=undefined,address', '-fno-sanitize-recover=all',
                        '-Wall', '-Wno-unused-function', '-I' + str(k), str(p / 'fixture.c'), '-lm', '-o', str(p / 'fixture')], check=True)
        subprocess.run([str(p / 'fixture')], check=True, timeout=300)
        (p / 'world.c').write_text(world_fixture)
        subprocess.run(['gcc', '-std=gnu11', '-O1', '-ffp-contract=off', '-fsanitize=undefined,address', '-fno-sanitize-recover=all',
                        '-Wall', '-Wno-unused-function', '-I' + str(k), str(p / 'world.c'), '-lm', '-o', str(p / 'world')], check=True)
        subprocess.run([str(p / 'world')], check=True, timeout=300)
        glslang = shutil.which('glslangValidator')
        source = k / 'nv2a_gpu_rt.hlsl'
        if glslang and source.exists():
            import sys
            sys.path.insert(0, str(root / 'tools'))
            from qpr2_shader_sources import expand_shader
            text = expand_shader(k, 'nv2a_gpu_rt.hlsl')
            # fxc (the Windows compiler) rejects ?: between struct values, which
            # glslang accepts: no conditional may yield an Rt* struct.
            import re
            structs = ('RtVec', 'RtKey', 'RtNode', 'RtTri')
            hlsl = text
            functions = set(re.findall(r'(?:RT_FN\s+)?(?:%s)\s+(\w+)\s*\(' % '|'.join(structs), hlsl))
            declaration = re.compile(r'(?:%s)\s+([A-Za-z_]\w*(?:\s*(?:=[^,;]*)?\s*,\s*[A-Za-z_]\w*)*)' % '|'.join(structs))
            depth, variables = 0, set()
            for line in hlsl.splitlines():
                code = line.split('/*')[0]
                if depth == 0:
                    variables = set()       # a new function (or file scope): its own names
                # Call arguments are not declarations: RtTri t=f(set,i) declares t only.
                flat = code
                while re.search(r'\([^()]*\)', flat):
                    flat = re.sub(r'\([^()]*\)', '', flat)
                for decl in declaration.findall(flat):
                    for part in decl.split(','):
                        name = part.split('=')[0].strip()
                        if name.isidentifier() and name not in functions:
                            variables.add(name)
                for m in re.finditer(r'\?([^:;]*):([^;)]*)', code):
                    for branch in m.groups():
                        b = branch.strip()
                        name = re.match(r'(\w+)', b)
                        if name and (name.group(1) in functions or (name.group(1) in variables and re.fullmatch(r'\w+', b))):
                            raise SystemExit('struct-valued ?: (fxc rejects it): ' + code.strip())
                depth += code.count('{') - code.count('}')
            print('PASS: no ?: between struct values in the HLSL kernels (fxc rejects them)')
            for kernel in range(11):
                (p / 'rt.hlsl').write_text('#define NV_RT_KERNEL %d\n' % kernel + text)
                subprocess.run([glslang, '-D', '-V', '-e', 'main', '-S', 'comp', '-o', str(p / 'rt.spv'), str(p / 'rt.hlsl')], check=True)
            print('PASS: the 11 HLSL kernels compile to SPIR-V (glslangValidator HLSL front end)')
