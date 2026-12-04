"""The renderer's fork-join helpers (nv2a_gpu_parallel.inc) under load: every
item of every pass runs exactly once, the caller returns only after the last
chunk, and passes of every size follow each other without a gap."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
inc=root/'third_party/xboxrecomp/src/kernel/nv2a_gpu_parallel.inc'
fixture=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "PARALLEL"
static volatile long hits[70000];static unsigned passes_seen;
static void mark(void *context,unsigned begin,unsigned end){
 unsigned salt=*(unsigned*)context;
 for(unsigned i=begin;i<end;i++)__atomic_fetch_add(&hits[i],(long)salt,__ATOMIC_RELAXED);
}
int main(int argc,char **argv){
 if(argc>1)setenv("RECOMP_GPU_HELPERS",argv[1],1);
 unsigned seed=12345;
 for(unsigned pass=0;pass<20000;pass++){
  seed=seed*1664525u+1013904223u;unsigned count=seed%70000u,chunk=1+(seed>>20)%4096u,salt=1+pass%7;
  memset((void*)hits,0,sizeof hits);
  nv_par_for(mark,&salt,count,chunk);
  for(unsigned i=0;i<count;i++)assert(hits[i]==(long)salt);
  for(unsigned i=count;i<count+16 && i<70000;i++)assert(!hits[i]);
  ++passes_seen;
 }
 printf("PASS: %u passes with %u helpers ran every item exactly once (parallel=%llu serial=%llu helper_chunks=%ld)\n",
   passes_seen,s_par.workers,(unsigned long long)s_par.passes,(unsigned long long)s_par.serial_passes,(long)NV_PAR_LOAD(&s_par.helper_chunks));
 return 0;
}
'''.replace('PARALLEL',str(inc))
with tempfile.TemporaryDirectory(prefix='qpr2-gpu-helpers-') as d:
    src=Path(d)/'t.c';exe=Path(d)/'t';src.write_text(fixture)
    subprocess.run(['gcc','-std=gnu11','-O2','-fsanitize=undefined','-fno-sanitize-recover=all',str(src),'-pthread','-o',str(exe)],check=True)
    for helpers in ['3','8','8','8','2','1','0']:
        subprocess.run([str(exe),helpers],check=True,timeout=120)
    print('PASS: all 7 helper runs passed')
