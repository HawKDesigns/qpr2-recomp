/* The OHCI walker retires transfer descriptors the way a controller does:
 * condition code, then HeadP past the descriptor, then the descriptor onto
 * the done queue -- and leaves a paused (sKip) endpoint, or one whose link
 * names no memory, to the driver. QPR2's XPP walked into retired
 * descriptors and faulted on a HeadP of FFFFFFF0 when a pad was unplugged. */
#include "ohci.c"
#include <assert.h>
#include <sys/mman.h>
static uint8_t *ram;
ptrdiff_t xbox_GetMemoryOffset(void){return (ptrdiff_t)ram;}
size_t xbox_GetMappedSize(void){return 64u*1024u*1024u;}
uint32_t xbox_ContiguousAllocatedBytes(void){return 0;}
uint32_t g_xbox_image_lo=0x10000u,g_xbox_image_hi=0x10000u;
DWORD GetTickCount(void){return 0;}
int xbox_FramebufferKeyDown(int vk){(void)vk;return 0;}
DWORD xbox_InputGetState(DWORD p,XBOX_INPUT_STATE *s){(void)p;memset(s,0,sizeof *s);return 0;}
BOOL xbox_InputHostPadPresent(DWORD p){(void)p;return 1;}
DWORD xbox_InputSetState(DWORD p,const XBOX_VIBRATION *v){(void)p;(void)v;return 0;}
LONG InterlockedCompareExchange(volatile LONG *d,LONG x,LONG c){return __sync_val_compare_and_swap(d,c,x);}
#define W(a,v) (*(uint32_t*)(ram+(a))=(v))
#define R(a) (*(uint32_t*)(ram+(a)))
enum {ED=0x100000,TD1=0x100100,TD2=0x100140,TAIL=0x100180,BUF=0x100200};
static void queue(void){
    /* FA 1, EP 2, IN, 32-byte packets; two report TDs and the dummy tail */
    W(ED,1u|(2u<<7)|(2u<<11)|(32u<<16));W(ED+4,TAIL);W(ED+8,TD1);W(ED+12,0);
    const uint32_t in=(1u<<18)|(2u<<19)|(7u<<21)|(15u<<28);  /* rounding, IN, no delay */
    W(TD1,in);W(TD1+4,BUF);W(TD1+8,TD2);W(TD1+12,BUF+19);
    W(TD2,in);W(TD2+4,BUF+32);W(TD2+8,TAIL);W(TD2+12,BUF+32+19);
    memset(ram+TAIL,0,16);
}
int main(void){
    ram=mmap(NULL,64u*1024u*1024u,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);
    assert(ram!=MAP_FAILED);
    OhciController *hc=&s_hc[0];memset(hc,0,sizeof *hc);hc->index=0;
    s_ndp=4;s_first_pad_port=0;s_plugged_pads=1;s_hotplug=0;
    {uint8_t out[64];UsbSetup a={0x00,0x05,1,0,0},c={0x00,0x09,1,0,0};
     usb_gamepad_control(0,&a,out,sizeof out);usb_gamepad_control(0,&c,out,sizeof out);}
    assert(usb_gamepad_configured(0) && ohci_pad_for(1)==0);
    /* both retire, newest first on the done queue; HeadP reaches the tail */
    queue();uint32_t done=0x00ABCDE0u;
    assert(ohci_walk_eds(hc,ED,&done)==2);
    assert((R(ED+8)&ED_PTR_MASK)==TAIL && !(R(ED+8)&ED_HEAD_HALT));
    assert(done==TD2 && R(TD2+8)==TD1 && R(TD1+8)==0x00ABCDE0u);
    assert((R(TD1)>>28)==TD_CC_NOERROR && (R(TD2)>>28)==TD_CC_NOERROR);
    /* paused by the driver: untouched */
    queue();W(ED,R(ED)|ED_SKIP);done=0;
    assert(ohci_walk_eds(hc,ED,&done)==0 && done==0 && R(ED+8)==TD1 && R(TD1+8)==TD2 && (R(TD1)>>28)==15);
    /* a link to nowhere ahead of the tail: left for the driver, HeadP kept */
    queue();W(TD1+8,0xFFFFFFF0u);done=0;
    assert(ohci_walk_eds(hc,ED,&done)==0 && done==0 && R(ED+8)==TD1 && R(TD1+8)==0xFFFFFFF0u && (R(TD1)>>28)==15);
    /* a link to nothing at all (0) likewise */
    queue();W(TD2+8,0);done=0;
    assert(ohci_walk_eds(hc,ED,&done)==1 && done==TD1 && (R(ED+8)&ED_PTR_MASK)==TD2 && R(TD2+8)==0);
    /* a head TD the driver freed (NextTD and byte 0x1F poisoned): emptied */
    queue();W(TD1+8,0xFFFFFFFFu);W(TD1+0x1C,0xFF000000u);done=0;
    assert(ohci_walk_eds(hc,ED,&done)==0 && done==0 && (R(ED+8)&ED_PTR_MASK)==TAIL);
    /* a head TD whose link stays invalid (the driver recycled it, December 1):
     * left alone while it could be a rewrite, emptied to the tail once it has
     * been seen OHCI_STUCK_SEEN times over OHCI_STUCK_PASSES passes */
    {
        s_stuck_repair=1;
        W(TD1+0x1C,0);   /* not the freed marker of the case above */
        queue();W(TD1+8,0);done=0;
        unsigned p0=s_ohci_pass;
        for(unsigned i=0;i<OHCI_STUCK_PASSES-1;i++){
            s_ohci_pass=p0+i;
            if(i&1)W(TD1+8,0xFFFFFFFFu);else W(TD1+8,0);   /* flips, as in the crash */
            assert(ohci_walk_eds(hc,ED,&done)==0 && R(ED+8)==TD1);
        }
        s_ohci_pass=p0+OHCI_STUCK_PASSES-1;
        assert(ohci_walk_eds(hc,ED,&done)==0 && done==0 && (R(ED+8)&ED_PTR_MASK)==TAIL);
        /* relinked by the driver before the threshold: the count starts over */
        queue();W(TD1+8,0);s_ohci_pass+=100;
        for(unsigned i=0;i<OHCI_STUCK_PASSES-2;i++){++s_ohci_pass;assert(ohci_walk_eds(hc,ED,&done)==0);}
        W(TD1+8,TD2);++s_ohci_pass;done=0;assert(ohci_walk_eds(hc,ED,&done)==2);   /* relinked: retires */
        queue();W(TD1+8,0);
        for(unsigned i=0;i<OHCI_STUCK_PASSES-2;i++){++s_ohci_pass;assert(ohci_walk_eds(hc,ED,&done)==0 && R(ED+8)==TD1);}
        /* sightings further apart than OHCI_STUCK_GAP passes: a new episode */
        s_ohci_pass+=OHCI_STUCK_GAP+1;assert(ohci_walk_eds(hc,ED,&done)==0 && R(ED+8)==TD1);
        /* interrupt endpoints are visited every few passes: gaps are fine */
        queue();W(TD1+8,0);s_ohci_pass+=1000;unsigned start=s_ohci_pass;
        while(s_ohci_pass-start<OHCI_STUCK_PASSES-1){assert(ohci_walk_eds(hc,ED,&done)==0 && R(ED+8)==TD1);s_ohci_pass+=8;}
        assert(ohci_walk_eds(hc,ED,&done)==0 && (R(ED+8)&ED_PTR_MASK)==TAIL);
        /* RECOMP_USB_STUCK_REPAIR=0 only logs */
        s_stuck_repair=0;queue();W(TD1+8,0);s_ohci_pass+=1000;
        for(unsigned i=0;i<2*OHCI_STUCK_PASSES;i++){++s_ohci_pass;assert(ohci_walk_eds(hc,ED,&done)==0 && R(ED+8)==TD1);}
        s_stuck_repair=1;s_ohci_pass+=1000;
    }
    /* nobody at the address (the pad came back at 0): not responding, halted */
    queue();W(ED,(R(ED)&~0x7Fu)|5u);done=0;
    assert(ohci_walk_eds(hc,ED,&done)==1 && done==TD1 && (R(TD1)>>28)==TD_CC_NOTRESPONDING);
    assert((R(ED+8)&ED_HEAD_HALT) && (R(ED+8)&ED_PTR_MASK)==TD2);
    puts("PASS: OHCI retires TDs in controller order, respects sKip, never copies an invalid NextTD into HeadP, empties a queue headed by a freed TD or by a TD whose link stays invalid, and answers absent addresses NOT RESPONDING");
    return 0;
}
