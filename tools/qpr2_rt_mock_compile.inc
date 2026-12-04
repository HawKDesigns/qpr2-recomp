if(!strcmp(a,"qpr2_rt_shadow")){
  /* The RT kernels (tools/test_qpr2_rt_frame.py): tagged by NV_RT_KERNEL. */
  int kernel=-1;for(D3D_SHADER_MACRO*m=b;m && m->Name;m++)if(!strcmp(m->Name,"NV_RT_KERNEL"))kernel=atoi(m->Definition);
  assert(kernel>=0 && kernel<11);char*data=malloc(n+16);assert(data);memset(data,' ',16);memcpy(data,"//rt-kernel-",12);data[12]=(char)('0'+kernel);
  memcpy(data+16,s,n);blob->data=data;blob->bytes=n+16;blob->owned=1;
