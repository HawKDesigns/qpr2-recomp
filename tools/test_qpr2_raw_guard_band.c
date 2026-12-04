/* Guard-band rasterization against the CPU clipper (RECOMP_GPU_RAW_GUARD_BAND).
 *
 * A raw draw whose vertices all lie in front of the eye and inside the depth
 * range, but cross the scissor by up to the guard band, is now prepared whole
 * on the GPU (nv_raw_prepare, bounds clamped to the scissor) instead of being
 * clipped into smaller triangles on the CPU. Random crossing triangles are
 * prepared both ways -- whole, and clipped by the CPU clipper's x/y planes in
 * homogeneous double precision (as raster_xf_clipped in nv2a_pb_exec.c) and
 * then prepared -- and every pixel's coverage, depth and perspective-correct
 * attribute is compared, each also against the exact depth plane in double.
 * The whole triangle must cover the same pixels (bar exact-edge ties) and be
 * about as accurate as the clipped one. Past ~1024 pixels a sliver's worst
 * attribute error grows (0.012 at 2048, against 0.0009 clipped), which is
 * why the default band is 1024. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "nv2a_gpu_types.h"
#include "nv2a_gpu_raw_types.h"
#include "nv2a_gpu_prepare.inc"
/* coverage + perspective-correct attribute, as nv2a_gpu_shade.inc */
static int edge(float e,float area,int inc){return (area>0?e>0:e<0)||(e==0&&inc);}
static int sample(const NvGpuTri *t,int x,int y,float *z,float *attr){
 if(x<t->minx||x>=t->maxx||y<t->miny||y>=t->maxy)return 0;
 float px=x+.5f,py=y+.5f;
 float w0=(t->v[1].pos[0]-t->v[0].pos[0])*(py-t->v[0].pos[1])-(t->v[1].pos[1]-t->v[0].pos[1])*(px-t->v[0].pos[0]);
 float w1=(t->v[2].pos[0]-t->v[1].pos[0])*(py-t->v[1].pos[1])-(t->v[2].pos[1]-t->v[1].pos[1])*(px-t->v[1].pos[0]);
 float w2=(t->v[0].pos[0]-t->v[2].pos[0])*(py-t->v[2].pos[1])-(t->v[0].pos[1]-t->v[2].pos[1])*(px-t->v[2].pos[0]);
 if(!(edge(w0,t->area,t->inclusive[0])&&edge(w1,t->area,t->inclusive[1])&&edge(w2,t->area,t->inclusive[2])))return 0;
 float l0=w1*t->inv_area,l1=w2*t->inv_area,l2=w0*t->inv_area;
 *z=t->v[0].pos[2]+l1*(t->v[1].pos[2]-t->v[0].pos[2])+l2*(t->v[2].pos[2]-t->v[0].pos[2]);
 float num=l0*t->uv[0][0]+l1*t->uv[1][0]+l2*t->uv[2][0], den=l0*t->iw[0]+l1*t->iw[1]+l2*t->iw[2];
 *attr=num/den;return 1;
}
/* CPU clipper (raster_xf_clipped, XY planes) */
typedef struct {Nv2aVshOutput v;double h[4];} CV;
static void lerp(const Nv2aVshOutput*a,const Nv2aVshOutput*b,float t,Nv2aVshOutput*o){const float*pa=(const float*)a,*pb=(const float*)b;float*po=(float*)o;for(size_t i=0;i<sizeof*o/4;i++)po[i]=pa[i]+(pb[i]-pa[i])*t;}
static double dist(const CV*v,int pl,double b){switch(pl){case 0:return v->h[3]-1e-3f;case 1:return v->h[0]-b*v->h[3];case 2:return b*v->h[3]-v->h[0];case 3:return v->h[1]-b*v->h[3];default:return b*v->h[3]-v->h[1];}}
static int clip(const Nv2aVshOutput*v[3],double W,double H,Nv2aVshOutput out[12]){
 CV poly[2][12];double bounds[5]={0,0,W,0,H};int n=3,src=0;
 for(int i=0;i<3;i++){poly[0][i].v=*v[i];poly[0][i].h[3]=v[i]->pos[3];for(int k=0;k<3;k++)poly[0][i].h[k]=(double)v[i]->pos[k]*v[i]->pos[3];}
 for(int pl=0;pl<5;pl++){int o=0,d=src^1;for(int i=0;i<n;i++){CV*p=&poly[src][i],*q=&poly[src][(i+1)%n];double dp=dist(p,pl,bounds[pl]),dq=dist(q,pl,bounds[pl]);
  if(dp>=0)poly[d][o++]=*p;if((dp>=0)!=(dq>=0)){double t=dp/(dp-dq);CV*r=&poly[d][o++];lerp(&p->v,&q->v,(float)t,&r->v);for(int k=0;k<4;k++)r->h[k]=p->h[k]+(q->h[k]-p->h[k])*t;}}
  n=o;src=d;if(!n)return 0;}
 for(int i=0;i<n;i++){for(int k=0;k<3;k++)poly[src][i].v.pos[k]=(float)(poly[src][i].h[k]/poly[src][i].h[3]);poly[src][i].v.pos[3]=(float)poly[src][i].h[3];out[i]=poly[src][i].v;}
 return n;
}
static uint32_t rng=12345;static float rnd(float lo,float hi){rng=rng*1664525u+1013904223u;return lo+(hi-lo)*(rng>>8)/16777216.0f;}
int main(int argc,char**argv){
 const int W=640,H=480;float band=argc>1?(float)atof(argv[1]):1024;
 NvRawParams p;memset(&p,0,sizeof p);p.left=0;p.top=0;p.right=W;p.bottom=H;p.su=p.sv=1;
 long px=0,cov_mismatch=0,tris=0;double aw=0,ac=0,aws=0,acs=0,zmax=0,amax=0,zrel=0,errw=0,errc=0,sumw=0,sumc=0;
 for(int trial=0;trial<1200;trial++){
  Nv2aVshOutput v[3];memset(v,0,sizeof v);
  for(int i=0;i<3;i++){v[i].pos[0]=rnd(-band,W+band);v[i].pos[1]=rnd(-band,H+band);v[i].pos[3]=rnd(0.05f,50);v[i].pos[2]=rnd(0,16777215.0f*0.99f);v[i].tex[0][0]=rnd(-4,4);}
  /* force crossing triangles that touch the screen */
  if(trial%2){v[0].pos[0]=rnd(0,W);v[0].pos[1]=rnd(0,H);}
  NvGpuTri whole=nv_raw_prepare(p,v[0],v[1],v[2]);if(whole.minx>=whole.maxx)continue;
  const Nv2aVshOutput*vv[3]={&v[0],&v[1],&v[2]};Nv2aVshOutput poly[12];int n=clip(vv,W,H,poly);
  NvGpuTri sub[10];int ns=0;for(int i=1;i+1<n;i++){NvGpuTri t=nv_raw_prepare(p,poly[0],poly[i],poly[i+1]);if(t.minx<t.maxx)sub[ns++]=t;}
  ++tris;
  /* exact plane of z (screen-linear) in double from the original vertices */
  double ax=v[0].pos[0],ay=v[0].pos[1],bx=v[1].pos[0],by=v[1].pos[1],cx=v[2].pos[0],cy=v[2].pos[1];
  double A=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax);
  for(int y=whole.miny;y<whole.maxy;y++)for(int x=whole.minx;x<whole.maxx;x++){
   float za,aa,zb=0,ab=0;int ca=sample(&whole,x,y,&za,&aa),cb=0;
   for(int s=0;s<ns && !cb;s++)cb=sample(&sub[s],x,y,&zb,&ab);
   if(ca!=cb){++cov_mismatch;continue;}
   if(!ca)continue;++px;
   double dz=fabs(za-zb),da=fabs(aa-ab);if(dz>zmax)zmax=dz;if(da>amax)amax=da;
   {double qx=x+.5,qy=y+.5;double l1=((cx-bx)*0+((qx-ax)*(cy-ay)-(qy-ay)*(cx-ax)))/A,l2=((bx-ax)*(qy-ay)-(by-ay)*(qx-ax))/A;
    double ze=v[0].pos[2]+l1*(v[1].pos[2]-v[0].pos[2])+l2*(v[2].pos[2]-v[0].pos[2]);
    {double i0=1.0/v[0].pos[3],i1=1.0/v[1].pos[3],i2=1.0/v[2].pos[3],L0=1-l1-l2;
     double ae=(L0*v[0].tex[0][0]*i0+l1*v[1].tex[0][0]*i1+l2*v[2].tex[0][0]*i2)/(L0*i0+l1*i1+l2*i2);
     double x1=fabs(aa-ae),x2=fabs(ab-ae);if(x1>aw)aw=x1;if(x2>ac)ac=x2;aws+=x1;acs+=x2;}
    double ea=fabs(za-ze),eb=fabs(zb-ze);if(ea>errw)errw=ea;if(eb>errc)errc=eb;sumw+=ea;sumc+=eb;}
   if(dz/16777215.0>zrel)zrel=dz/16777215.0;
  }
 }
 int ok=px>1000000 && cov_mismatch*1000000.0<=(double)px && sumw/px<=sumc/px*1.5+0.05 &&
  aws/px<=acs/px*1.5+1e-7 && (aw<=1e-3 || aw<=ac*3);
 printf("exact-z error: whole(GPU) max=%.1f mean=%.3f  clipped(CPU) max=%.1f mean=%.3f\n",errw,sumw/px,errc,sumc/px);printf("band=%.0f tris=%ld pixels=%ld coverage_mismatch=%ld max_depth_diff=%.3f (of 2^24, rel %.2e) max_attr_diff=%.3g\n",band,tris,px,cov_mismatch,zmax,zrel,amax);
 printf("attr exact error: whole max=%.4g mean=%.3g clipped max=%.4g mean=%.3g\n",aw,aws/px,ac,acs/px);return ok?0:1;
}
