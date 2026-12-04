/* USB pad unplug and replug follow the host pad (RECOMP_USB_HOTPLUG). */
#include "ohci.c"
#include <assert.h>
static int host_present;
DWORD GetTickCount(void){return 0;}
int xbox_FramebufferKeyDown(int vk){(void)vk;return 0;}
DWORD xbox_InputGetState(DWORD p,XBOX_INPUT_STATE *s){(void)p;(void)s;return 1;}
BOOL xbox_InputHostPadPresent(DWORD p){(void)p;return host_present;}
static void ticks(OhciController *hc,unsigned n){for(unsigned i=0;i<n;i++)ohci_follow_host_pads(hc);}
static void enumerate(int pad,uint8_t address){
    uint8_t out[64];UsbSetup a={0x00,0x05,address,0,0},c={0x00,0x09,1,0,0};
    usb_gamepad_control(pad,&a,out,sizeof out);usb_gamepad_control(pad,&c,out,sizeof out);
}
int main(void){
    OhciController *hc=&s_hc[0];memset(hc,0,sizeof *hc);hc->index=0;
    s_ndp=4;s_first_pad_port=2;s_plugged_pads=1;
    uint32_t *ps=&hc->reg[(HcRhPortStatus1+2*4)/4];*ps=PORT_PPS|PORT_CCS|PORT_PES;
    enumerate(0,1);assert(usb_gamepad_configured(0) && ohci_pad_for(1)==0);
    /* keyboard-only play: no pad ever seen, never detached */
    host_present=0;ticks(hc,8*10);assert(!s_detached[0] && (*ps&PORT_CCS));
    /* pad seen, then unplugged: detached after OHCI_HOTPLUG_MISSING checks */
    host_present=1;ticks(hc,8*3);assert(!s_detached[0]);
    host_present=0;ticks(hc,8);assert(!s_detached[0]);   /* one miss is debounced */
    ticks(hc,8*(OHCI_HOTPLUG_MISSING-2));assert(!s_detached[0]);   /* so is a quarter second less one check */
    /* a pad that answers again in time was never gone */
    host_present=1;ticks(hc,8);host_present=0;ticks(hc,8*(OHCI_HOTPLUG_MISSING-1));assert(!s_detached[0]);
    ticks(hc,8);assert(s_detached[0]);
    assert(!(*ps&(PORT_CCS|PORT_PES)) && (*ps&PORT_CSC) && (hc->reg[HcInterruptStatus/4]&INTR_RHSC));
    assert(!usb_gamepad_configured(0) && usb_gamepad_address(0)==0);
    assert(ohci_pad_for(1)==-1 && ohci_detached_address(1) && ohci_pad_for(0)==-1);
    /* driver acknowledges; pad comes back */
    *ps&=~(PORT_CSC|PORT_PESC);hc->reg[HcInterruptStatus/4]=0;
    host_present=1;ticks(hc,8);assert(s_detached[0]);
    ticks(hc,8);assert(!s_detached[0] && (*ps&PORT_CCS) && (*ps&PORT_CSC) && (hc->reg[HcInterruptStatus/4]&INTR_RHSC));
    /* fresh enumeration at the default address, then a new address */
    assert(ohci_pad_for(0)==0);enumerate(0,3);assert(ohci_pad_for(3)==0 && !ohci_detached_address(3));
    /* a host stall holds the unplug checks (December 1: a 3 s freeze, then
     * three misses, then the title's cancel walk faulted) */
    host_present=1;ticks(hc,8*2);assert(!s_detached[0] && usb_gamepad_configured(0));
    ohci_hotplug_hold_after_stall();host_present=0;
    ticks(hc,8*OHCI_HOTPLUG_HOLD_CHECKS);assert(!s_detached[0]);
    ticks(hc,8*(OHCI_HOTPLUG_MISSING-1));assert(!s_detached[0]);
    ticks(hc,8);assert(s_detached[0]);                       /* still seen, just later */
    *ps&=~(PORT_CSC|PORT_PESC);hc->reg[HcInterruptStatus/4]=0;
    host_present=1;ticks(hc,8*2);assert(!s_detached[0]);enumerate(0,3);
    /* RECOMP_USB_HOTPLUG=0 keeps the device present */
    s_hotplug=0;host_present=0;ticks(hc,8*10);assert(!s_detached[0]);
    puts("PASS: USB pad follows host unplug/replug: debounced detach (OHCI_HOTPLUG_MISSING checks), connect change, fresh enumeration; a host stall holds the checks; keyboard-only never detaches");
    return 0;
}
