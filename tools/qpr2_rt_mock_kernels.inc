 /* The ray-tracing kernels of nv2a_gpu_rt.hlsl for the D3D11 shim of
  * tools/test_qpr2_rt_frame.py: kernel 0 (capture) lane for lane in C (per
  * draw: flag, frame draw, unused, near-camera w; generated normals); the
  * BVH kernels (1-5) as the C reference build of the bound set after the
  * refit; route (9) and erase (10) as the HLSL does them with the shared
  * rt_route; trace, filter and apply (6-8) as the shared kernels of
  * nv2a_gpu_rt.inc over the static and dynamic sets. */
 if(bound_compute>=&rt_kernels[0] && bound_compute<=&rt_kernels[10]){
  /* One reference tree per set buffer (the static and the dynamic set). */
  static struct {const void*buffer;RtReference ref;int built;} mock_set[2];
  unsigned kernel=(unsigned)(bound_compute-&rt_kernels[0]);++rt_dispatches[kernel];
  assert(bound_srv[0] && bound_srv[0]->buffer->desc.ByteWidth==512);
  const uint32_t*w=(const uint32_t*)bound_srv[0]->buffer->data;
  if(kernel==0){
   uint32_t*info=(uint32_t*)bound_uav[0]->buffer->data;RtTri*tris=(RtTri*)bound_uav[1]->buffer->data;
   for(unsigned i=1;i<7;i++)assert(bound_srv[i]);
   for(unsigned i=2;i<8;i++)assert(!bound_uav[i]);
   const Nv2aVshOutput*verts=(const Nv2aVshOutput*)bound_srv[1]->buffer->data;const NvRawJob*jobs=(const NvRawJob*)bound_srv[2]->buffer->data;
   const uint32_t*words=(const uint32_t*)bound_srv[3]->buffer->data;const float(*draws)[4]=(const float(*)[4])bound_srv[4]->buffer->data;
   const NvRawAttr*attrs=(const NvRawAttr*)bound_srv[5]->buffer->data;const uint32_t*indices=(const uint32_t*)bound_srv[6]->buffer->data;
   assert(n*64*sizeof(*jobs)<=bound_srv[2]->buffer->desc.ByteWidth);
   for(unsigned i=0;i<n*64;i++){
    NvRawJob job=jobs[i];if(job.draw==UINT32_MAX || draws[job.draw][0]==0)continue;
    const uint32_t*d=words+(size_t)job.draw*NV_RAW_DRAW_WORDS;float sx,sy,ox,oy;
    memcpy(&sx,d+58*4,4);memcpy(&sy,d+58*4+1,4);memcpy(&ox,d+59*4,4);memcpy(&oy,d+59*4+1,4);
    if(sx==0 || sy==0)continue;
    unsigned base=d[768+3],meta=d[768+15],at=attrs[meta+16].offset+job.element*3;
    const float*q[3];for(int v=0;v<3;v++)q[v]=verts[base+indices[at+v]].pos;
    if(!(fabsf(q[0][3])>1e-4f && fabsf(q[1][3])>1e-4f && fabsf(q[2][3])>1e-4f)){++info[10];continue;}
    if(fmaxf(q[0][3],fmaxf(q[1][3],q[2][3]))<draws[job.draw][3]){++info[8];continue;}
    RtVec c[3];
    for(int v=0;v<3;v++)c[v]=rt_screen_to_c(q[v][0],q[v][1],q[v][3],sx,sy,ox,oy);
    RtVec cr=rt_cross(rt_sub(c[1],c[0]),rt_sub(c[2],c[0]));
    if(!(rt_dot(cr,cr)>0)){++info[10];continue;}
    if(fminf(q[0][3],fminf(q[1][3],q[2][3]))<0)++info[9];
    /* Each vertex's generated normal (meta[16]: stride the normals, size 1
     * when present), into C space by the draw's rows, encoded: the HLSL's
     * rt_vertex_normal. */
    float vn[3]={-1,-1,-1};
    if(attrs[meta+16].size){
     RtVec r0,r1,r3;float f[3][3];
     for(int k=0;k<3;k++){memcpy(&f[0][k],&d[96*4+k],4);memcpy(&f[1][k],&d[97*4+k],4);memcpy(&f[2][k],&d[99*4+k],4);}
     r0=rt_vec(f[0][0],f[0][1],f[0][2]);r1=rt_vec(f[1][0],f[1][1],f[1][2]);r3=rt_vec(f[2][0],f[2][1],f[2][2]);
     for(int v=0;v<3;v++){
      uint32_t word=indices[attrs[meta+16].stride+indices[at+v]];
      RtVec nn=rt_vec((float)((int32_t)(word<<22)>>22)/511.0f,(float)((int32_t)(word<<11)>>21)/1023.0f,(float)((int32_t)word>>21)/1023.0f);
      vn[v]=rt_oct_encode(rt_normal_to_c(nn,r0,r1,r3));
     }
    }
    unsigned index=info[0]++;
    if(index>=w[82]){++info[7];continue;}
    RtTri r;memset(&r,0,sizeof r);
    r.a[0]=c[0].x;r.a[1]=c[0].y;r.a[2]=c[0].z;r.b[0]=c[1].x;r.b[1]=c[1].y;r.b[2]=c[1].z;r.c[0]=c[2].x;r.c[1]=c[2].y;r.c[2]=c[2].z;r.a[3]=vn[0];r.b[3]=vn[1];r.c[3]=vn[2];
    r.d[0]=draws[job.draw][1];r.d[2]=draws[job.draw][2];
    tris[index]=r;float m[3]={(c[0].x+c[1].x+c[2].x)/3,(c[0].y+c[1].y+c[2].y)/3,(c[0].z+c[1].z+c[2].z)/3};
    for(int a=0;a<3;a++){uint32_t o=rt_reference_ordered(m[a]);if(o<info[1+a])info[1+a]=o;if(o>info[4+a])info[4+a]=o;}
   }
   return;
  }
  if(kernel<6){
   for(unsigned i=0;i<5;i++)assert(bound_uav[i]);
   assert(!bound_uav[5] && !bound_uav[6]);
   uint32_t*info=(uint32_t*)bound_uav[0]->buffer->data;RtTri*tris=(RtTri*)bound_uav[1]->buffer->data;
   uint32_t count=info[0]<w[1]?info[0]:w[1];
   if(kernel==1)info[11]=count;
   if(kernel==5){
    unsigned s=0;while(s<2 && mock_set[s].buffer && mock_set[s].buffer!=bound_uav[1]->buffer)++s;
    assert(s<2);
    if(mock_set[s].built)rt_reference_free(&mock_set[s].ref);
    mock_set[s].buffer=bound_uav[1]->buffer;assert(rt_reference_build(&mock_set[s].ref,tris,count));mock_set[s].built=1;
   }
   return;
  }
  if(kernel==9){
   const RtTri*frame_tris=(const RtTri*)bound_srv[1]->buffer->data;const uint32_t*status=(const uint32_t*)bound_srv[2]->buffer->data;
   const uint32_t*frame_info=(const uint32_t*)bound_srv[3]->buffer->data;
   uint32_t*dyn_info=(uint32_t*)bound_uav[0]->buffer->data,*static_info=(uint32_t*)bound_uav[2]->buffer->data;
   RtTri*dyn=(RtTri*)bound_uav[1]->buffer->data,*fixed=(RtTri*)bound_uav[3]->buffer->data;
   rtc_words=w;
   uint32_t total=frame_info[0]<w[82]?frame_info[0]:w[82];
   assert(n*64>=total);
   for(uint32_t i=0;i<total;i++){
    RtTri c=frame_tris[i];uint32_t s=status[(uint32_t)c.d[0]<4095u?(uint32_t)c.d[0]:4095u];
    if(!s)continue;
    RtTri t=rt_route(c);t.d[1]=(float)((s>>2)&15u);
    for(int which=0;which<2;which++){
     if(!(s&(which?2u:1u)))continue;
     uint32_t*info=which?static_info:dyn_info;RtTri*out=which?fixed:dyn;uint32_t cap=which?w[80]:w[81];
     if(which)t.d[0]=(float)(s>>8);
     uint32_t index=info[0]++;if(index>=cap){++info[7];continue;}
     out[index]=t;float m[3]={(t.a[0]+t.b[0]+t.c[0])/3,(t.a[1]+t.b[1]+t.c[1])/3,(t.a[2]+t.b[2]+t.c[2])/3};
     for(int a=0;a<3;a++){uint32_t o=rt_reference_ordered(m[a]);if(o<info[1+a])info[1+a]=o;if(o>info[4+a])info[4+a]=o;}
    }
   }
   return;
  }
  if(kernel==10){
   const uint32_t*dead=(const uint32_t*)bound_srv[2]->buffer->data;uint32_t*info=(uint32_t*)bound_uav[0]->buffer->data;
   RtTri*tris=(RtTri*)bound_uav[1]->buffer->data;uint32_t count=info[0]<w[1]?info[0]:w[1];
   for(uint32_t i=0;i<count;i++)if(dead[(uint32_t)tris[i].d[0]]){for(int k=0;k<4;k++){tris[i].b[k]=tris[i].a[k];tris[i].c[k]=tris[i].a[k];}}
   return;
  }
  /* Trace, filter, apply: the static set (t1-t3) and the dynamic set (u0, u1, u3). */
  assert(bound_srv[1] && bound_srv[2] && bound_srv[3] && bound_uav[0] && bound_uav[1] && bound_uav[3]);
  assert(bound_uav[5] && bound_uav[6] && bound_uav[7]);
  const RtReference*sets[2]={NULL,NULL};
  for(unsigned s=0;s<2;s++)if(mock_set[s].built){
   if(mock_set[s].buffer==bound_srv[1]->buffer)sets[0]=&mock_set[s].ref;
   if(mock_set[s].buffer==bound_uav[1]->buffer)sets[1]=&mock_set[s].ref;
  }
  /* A set never built since its info was cleared has nothing in its BVH. */
  if(sets[0] && !((const uint32_t*)bound_srv[3]->buffer->data)[11])sets[0]=NULL;
  if(sets[1] && !((const uint32_t*)bound_uav[0]->buffer->data)[11])sets[1]=NULL;
  rtc_words=w;rtc_surface=(const uint32_t(*)[2])bound_uav[5]->buffer->data;
  rtc_vis[0]=(uint32_t(*)[2])bound_uav[6]->buffer->data;rtc_vis[1]=(uint32_t(*)[2])bound_uav[7]->buffer->data;
  rt_reference_bind(0,sets[0]);rt_reference_bind(1,sets[1]);
  uint32_t tw=w[32],th=w[33];
  if(kernel==6){
   assert(n==(tw+7)/8 && y==(th+7)/8 && (size_t)tw*th*8<=bound_uav[6]->buffer->desc.ByteWidth);rt_trace_width=tw;
   assert(bound_uav[7]->buffer!=bound_uav[6]->buffer);
   for(uint32_t ty=0;ty<th;ty++)for(uint32_t tx=0;tx<tw;tx++){uint32_t bits,at=ty*tw+tx;rtc_vis[0][at][0]=rt_trace_pixel(tx,ty,&bits);rtc_vis[0][at][1]=bits;}
   return;
  }
  if(kernel==7){
   uint32_t axis=w[36];static uint32_t(*tmp)[2];static size_t tmp_n;
   if(tmp_n<(size_t)tw*th){free(tmp);tmp=malloc((size_t)tw*th*8);assert(tmp);tmp_n=(size_t)tw*th;}
   for(uint32_t ty=0;ty<th;ty++)for(uint32_t tx=0;tx<tw;tx++){uint32_t at=ty*tw+tx;tmp[at][0]=rt_filter_pixel(tx,ty,axis);tmp[at][1]=rtc_vis[axis][at][1];}
   for(size_t i=0;i<(size_t)tw*th;i++){rtc_vis[axis?0:1][i][0]=tmp[i][0];rtc_vis[axis?0:1][i][1]=tmp[i][1];}
   return;
  }
  uint32_t width=w[3],height=w[4];
  assert(n==(width+7)/8 && y==(height+7)/8 && (size_t)width*height*8<=bound_uav[5]->buffer->desc.ByteWidth);
  rt_shadow_width=width;rt_shadow_height=height;
  rt_shadow_static=rt_set_count(0);rt_shadow_dynamic=rt_set_count(1);rt_shadow_count=rt_shadow_static+rt_shadow_dynamic;
  uint32_t(*surface)[2]=(uint32_t(*)[2])bound_uav[5]->buffer->data;
  for(uint32_t py=0;py<height;py++)for(uint32_t px=0;px<width;px++){uint32_t at=py*width+px;surface[at][0]=rt_mark?0xFF00FF00u:rt_apply_pixel(px,py,surface[at][0]);}
  return;
 }
