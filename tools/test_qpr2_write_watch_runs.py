"""Guest write watch: protection changes coalesced into runs.

Compiles the runtime's guest_write_watch.c against a small Win32 shim that
records every VirtualProtect and keeps the resulting per-page protection of
both views. After random owns, disowns and texture protections the recorded
OS state must equal the per-page rule (page_protection: owned no access,
watched read-only, else read-write) on every page of both views, as the
former one-call-per-page code produced, with far fewer calls.
"""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
k = root / 'third_party/xboxrecomp/src/kernel'

shim = r'''
#ifndef FIXTURE_WINDOWS_H
#define FIXTURE_WINDOWS_H
#include <stdint.h>
#include <stddef.h>
typedef uint32_t DWORD;typedef int32_t LONG;typedef int64_t LONG64;typedef void *PVOID;
#define CALLBACK
#define WINAPI
typedef struct {int unused;} SRWLOCK;
#define SRWLOCK_INIT {0}
static inline void AcquireSRWLockExclusive(SRWLOCK*l){(void)l;}
static inline void ReleaseSRWLockExclusive(SRWLOCK*l){(void)l;}
#define InterlockedIncrement(p) __atomic_add_fetch((p),1,__ATOMIC_SEQ_CST)
#define InterlockedDecrement(p) __atomic_sub_fetch((p),1,__ATOMIC_SEQ_CST)
#define InterlockedIncrement64(p) __atomic_add_fetch((p),1,__ATOMIC_SEQ_CST)
#define InterlockedExchange(p,v) __atomic_exchange_n((p),(v),__ATOMIC_SEQ_CST)
static inline LONG64 InterlockedCompareExchange64(volatile LONG64*p,LONG64 x,LONG64 c){__atomic_compare_exchange_n(p,&c,x,0,__ATOMIC_SEQ_CST,__ATOMIC_SEQ_CST);return c;}
#define PAGE_NOACCESS 1u
#define PAGE_READONLY 2u
#define PAGE_READWRITE 4u
#define EXCEPTION_ACCESS_VIOLATION 0xC0000005u
#define EXCEPTION_CONTINUE_EXECUTION (-1)
#define EXCEPTION_CONTINUE_SEARCH 0
typedef struct {DWORD ExceptionCode;DWORD NumberParameters;uintptr_t ExceptionInformation[2];} EXCEPTION_RECORD;
typedef struct {EXCEPTION_RECORD *ExceptionRecord;} EXCEPTION_POINTERS,*PEXCEPTION_POINTERS;
typedef struct {DWORD Protect;} MEMORY_BASIC_INFORMATION;
int fixture_virtual_protect(void*a,size_t n,DWORD p,DWORD*old);
static inline int VirtualProtect(void*a,size_t n,DWORD p,DWORD*old){return fixture_virtual_protect(a,n,p,old);}
static inline size_t VirtualQuery(const void*a,MEMORY_BASIC_INFORMATION*m,size_t n){(void)a;(void)n;m->Protect=PAGE_READWRITE;return sizeof *m;}
static inline void *AddVectoredExceptionHandler(unsigned first,LONG (*h)(PEXCEPTION_POINTERS)){(void)first;return (void*)h;}
#endif
'''

fixture = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "guest_write_watch.c"
void nv_gpu_set_write_watch(const NvGpuWriteWatch *ops){(void)ops;}
#define PAGES 4096u
static uint8_t view[PAGES*WATCH_PAGE] __attribute__((aligned(4096)));
static uint8_t alias[PAGES*WATCH_PAGE] __attribute__((aligned(4096)));
static uint8_t shadow[PAGES*WATCH_PAGE];
static DWORD os_view[PAGES],os_alias[PAGES];
static unsigned long calls;
int fixture_virtual_protect(void*a,size_t n,DWORD p,DWORD*old){
 uint8_t*b=a;DWORD*os=b>=view && b<view+sizeof view?os_view:os_alias;uint8_t*base=os==os_view?view:alias;
 assert((size_t)(b-base)%WATCH_PAGE==0 && n%WATCH_PAGE==0 && n);
 for(size_t q=(size_t)(b-base)/WATCH_PAGE;q<(size_t)(b-base+n)/WATCH_PAGE;q++){assert(q<PAGES);os[q]=p;}
 ++calls;*old=0;return 1;
}
static void check(void){
 for(size_t p=0;p<PAGES;p++){DWORD want=page_protection(p);assert(os_view[p]==want && os_alias[p]==want);}
}
int main(void){
 for(size_t p=0;p<PAGES;p++)os_view[p]=os_alias[p]=PAGE_READWRITE;
 xbox_WriteWatchInit(view,sizeof view,alias,sizeof alias);xbox_WriteWatchSetShadow(shadow);assert(s_enabled);
 uint32_t r=0x9E3779B9u;unsigned long pages_changed=0;
 struct {size_t at,bytes;} owned[64];unsigned nowned=0;
 for(unsigned step=0;step<20000;step++){
  r=r*1664525u+1013904223u;unsigned op=r>>29;
  r=r*1664525u+1013904223u;size_t at=(r>>8)%((PAGES-400)*WATCH_PAGE);
  r=r*1664525u+1013904223u;size_t bytes=1+(r>>8)%(320u*WATCH_PAGE);
  if(op<3 && nowned<64){if(xbox_GuestOwn(view+at,bytes)){owned[nowned].at=at;owned[nowned].bytes=bytes;++nowned;pages_changed+=bytes/WATCH_PAGE;}}
  else if(op<6 && nowned){unsigned i=(r>>4)%nowned;xbox_GuestDisown(view+owned[i].at,owned[i].bytes);owned[i]=owned[--nowned];}
  else {uint64_t stamp;xbox_WriteWatchProtect(view+at,bytes,&stamp);}
  if(op==7){size_t page=(r>>6)%PAGES;if(s_protected[page]){open_page(page);}}
  check();
 }
 while(nowned){xbox_GuestDisown(view+owned[nowned-1].at,owned[nowned-1].bytes);--nowned;check();}
 for(size_t p=0;p<PAGES;p++)assert(!s_owned[p]);
 printf("PASS: 20000 random owns, disowns and texture protections leave both views at the per-page rule on every page; %lu protection calls for about %lu owned pages\n",calls,pages_changed);
 return 0;
}
'''

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='qpr2-write-watch-') as d:
        p = Path(d)
        (p / 'windows.h').write_text(shim)
        (p / 'fixture.c').write_text(fixture)
        subprocess.run(['gcc', '-std=gnu11', '-O1', '-D_WIN32', '-fsanitize=undefined,address', '-fno-sanitize-recover=all',
                        '-I' + str(p), '-I' + str(k), '-I' + str(root / 'third_party/xboxrecomp/src'),
                        str(p / 'fixture.c'), '-o', str(p / 'fixture')], check=True)
        subprocess.run([str(p / 'fixture')], check=True, timeout=300)
