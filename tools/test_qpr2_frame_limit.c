/* The 60 fps limit (xbox_Nv2aFramePace) on the real frame-clock code with a
 * deterministic clock: sleeping and yielding advance it. A swap in the same
 * display period as the previous one waits for the next tick, a late one
 * does not wait, and a title drawing at 120 fps presents one frame per tick.
 * GCC: -ffunction-sections -fdata-sections -Wl,--gc-sections. */
#define _GNU_SOURCE
#include <stdint.h>
#include <time.h>
#include <sched.h>
static uint64_t test_us;
static unsigned test_sleeps, test_yields;
static int test_nanosleep(const struct timespec *t, struct timespec *rem)
{ (void)rem; ++test_sleeps; test_us += (uint64_t)t->tv_sec * 1000000u + (uint64_t)t->tv_nsec / 1000u; return 0; }
static int test_sched_yield(void) { ++test_yields; test_us += 50; return 0; }
#define nanosleep test_nanosleep
#define sched_yield test_sched_yield
#define QueryPerformanceCounter test_QueryPerformanceCounter
#define QueryPerformanceFrequency test_QueryPerformanceFrequency
#define VirtualQuery test_VirtualQuery
#include "../third_party/xboxrecomp/src/kernel/xbox_memory_layout.c"
#include <assert.h>

static unsigned char *test_memory;
int xbox_KeSignalGuestEvent(uint32_t va) { (void)va; return 1; }
#define TEST_MEMORY_BYTES 0x300000u
BOOL test_QueryPerformanceCounter(LARGE_INTEGER *out)
{ out->QuadPart = (LONGLONG)test_us; return TRUE; }
BOOL test_QueryPerformanceFrequency(LARGE_INTEGER *out)
{ out->QuadPart = 1000000; return TRUE; }
SIZE_T test_VirtualQuery(LPCVOID address, MEMORY_BASIC_INFORMATION *info, SIZE_T size)
{
    uintptr_t a = (uintptr_t)address, b = (uintptr_t)test_memory;
    (void)size;
    if (a < b || a >= b + TEST_MEMORY_BYTES) return 0;
    memset(info, 0, sizeof(*info));
    info->BaseAddress = test_memory;
    info->RegionSize = TEST_MEMORY_BYTES;
    info->State = MEM_COMMIT;
    info->Protect = PAGE_READWRITE;
    return sizeof(*info);
}
static uint32_t counter(void) { return *(uint32_t *)(test_memory + 0x10000 + 0x1980); }

int main(int argc, char **argv)
{
    int off = argc > 1 && !strcmp(argv[1], "off");
    if (off) setenv("RECOMP_FRAME_LIMIT", "0", 1); else unsetenv("RECOMP_FRAME_LIMIT");
    test_memory = calloc(1, TEST_MEMORY_BYTES);
    assert(test_memory);
    g_memory_offset = (ptrdiff_t)test_memory;
    g_memory_base = test_memory;
    g_memory_size = TEST_MEMORY_BYTES;
    assert(xbox_Nv2aFrameCounter(0x100000, 0x1980) == 0);
    *(uint32_t *)(test_memory + 0x100000) = 0x10000;
    *(uint32_t *)(test_memory + 0x10000 + 0x1974) = 0x400000;   /* NTSC */
    test_us = 1000;
    frame_counters_tick();                                       /* phase starts */
    test_us += 20000;
    assert(xbox_Nv2aFramePace(1) == 0);                           /* ticks moved */
    uint32_t c0 = counter();
    if (off) {
        assert(xbox_Nv2aFramePace(1) == 0 && counter() == c0 && !test_sleeps && !test_yields);
        puts("PASS: RECOMP_FRAME_LIMIT=0 never holds a swap");
        return 0;
    }
    /* A second swap in the same period waits for exactly the next tick. */
    uint64_t before = test_us;
    assert(xbox_Nv2aFramePace(1) == 1 && counter() == c0 + 1);
    assert(test_us > before && test_us - before <= 16684);
    /* A late swap (more than a period since the last) never waits. */
    test_us += 17000; before = test_us;
    assert(xbox_Nv2aFramePace(1) == 0 && test_us == before);
    /* A title that would draw at 120 fps presents one swap per display tick. */
    uint32_t c1 = counter(); uint64_t start = test_us; unsigned held = 0;
    for (unsigned frame = 0; frame < 240; frame++) {
        test_us += 8333;
        held += (unsigned)xbox_Nv2aFramePace(1);
    }
    unsigned ticks = counter() - c1;
    double fps = 240.0 * 1e6 / (double)(test_us - start);
    assert(ticks >= 239 && ticks <= 241);
    assert(fps > 59.0 && fps < 60.5 && held >= 230);
    /* At 45 fps nothing is held and nothing waits. */
    unsigned sleeps = test_sleeps, yields = test_yields; held = 0;
    for (unsigned frame = 0; frame < 90; frame++) {
        test_us += 22222;
        held += (unsigned)xbox_Nv2aFramePace(1);
    }
    assert(!held && test_sleeps == sleeps && test_yields == yields);
    /* Menus: two evenly spaced swaps per period; a 250 fps title runs at 120. */
    start = test_us;
    for (unsigned frame = 0; frame < 480; frame++) {
        test_us += 4000;
        (void)xbox_Nv2aFramePace(2);
    }
    double menu_fps = 480.0 * 1e6 / (double)(test_us - start);
    assert(menu_fps > 118.5 && menu_fps < 121.0);
    /* Below 120 nothing waits; with no limit nothing waits at all. */
    sleeps = test_sleeps; yields = test_yields;
    for (unsigned frame = 0; frame < 60; frame++) { test_us += 9000; assert(!xbox_Nv2aFramePace(2)); }
    for (unsigned frame = 0; frame < 60; frame++) { test_us += 1000; assert(!xbox_Nv2aFramePace(0)); }
    assert(test_sleeps == sleeps && test_yields == yields);
    /* Back in a race the one-tick rule applies again at once. */
    test_us += 20000; (void)xbox_Nv2aFramePace(1);
    c1 = counter(); assert(xbox_Nv2aFramePace(1) == 1 && counter() == c1 + 1);
    printf("PASS: same-period swaps wait for the next display tick only; 120 fps presents at %.2f fps with one tick per swap; 45 fps is never held; menus run at %.2f fps with two swaps per period, unlimited with 0\n", fps, menu_fps);
    return 0;
}
