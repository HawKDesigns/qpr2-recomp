/* recomp_exit_hook: the hook set first, then added hooks in order, each once,
 * and no more than the list holds. */
#include "recomp_exit_hook.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static char order[16];
static void a(const char *w){(void)w;strcat(order,"a");}
static void b(const char *w){(void)w;strcat(order,"b");}
static void c(const char *w){(void)w;strcat(order,"c");}
static void d(const char *w){(void)w;strcat(order,"d");}
static void e(const char *w){(void)w;strcat(order,"e");}
static void f(const char *w){(void)w;strcat(order,"f");}
int main(void){
    recomp_exit_hook_run("window");assert(!order[0]);
    assert(recomp_exit_hook_add(b));assert(recomp_exit_hook_add(b));   /* a repeat is ignored */
    recomp_exit_hook_set(a);assert(recomp_exit_hook_add(c));
    recomp_exit_hook_run("window");assert(!strcmp(order,"abc"));
    assert(recomp_exit_hook_add(d)&&recomp_exit_hook_add(e)&&!recomp_exit_hook_add(f));
    order[0]=0;recomp_exit_hook_run("window");assert(!strcmp(order,"abcde"));
    puts("PASS: exit hooks: the set one first, added ones in order, once each, four at most");
    return 0;
}
