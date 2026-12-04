/* The render-stall watchdog's decision (nv2a_stall_watch.h, Phase 0 X4) on
 * synthetic probe times: one dump per stall, named after the innermost
 * overdue probe; a new stage in the same slice is a new stall; the threshold,
 * the run cap and the "off" setting hold; a start racing the read is age 0.
 * Built by tools/test_qpr2_stall_watch.py. Times are nanoseconds. */
#include "nv2a_stall_watch.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MS 1000000ull

static int failures;
static void check(int ok, const char *what)
{
    if (!ok) {
        fprintf(stderr, "FAIL: %s\n", what);
        failures++;
    }
}

static NvStallDecider decider(unsigned threshold_ms, unsigned cap)
{
    NvStallDecider d;
    memset(&d, 0, sizeof d);
    d.threshold_ns = (uint64_t)threshold_ms * MS;
    d.max_reports = cap;
    return d;
}

int main(void)
{
    uint64_t age;
    NvStallDecider d = decider(500, 16);

    /* Nothing running, or running under the threshold: no dump. */
    check(nv_stall_decide(&d, 10000 * MS, 0, 0, 0, &age) == NV_STALL_NONE, "idle");
    check(nv_stall_decide(&d, 10000 * MS, 0, 9600 * MS, 0, &age) == NV_STALL_NONE, "short slice");

    /* A Map inside a slice while the guest waits: one dump, named "stage",
     * aged by the stage; the next polls of the same stall stay quiet. */
    check(nv_stall_decide(&d, 20000 * MS, 19400 * MS, 19300 * MS, 19350 * MS, &age) == NV_STALL_STAGE,
          "nested stall names the stage");
    check(age == 600 * MS, "age is the stage's");
    check(nv_stall_decide(&d, 20050 * MS, 19400 * MS, 19300 * MS, 19350 * MS, &age) == NV_STALL_NONE,
          "same stall reported once");
    /* The Map returns but the slice goes on: still the same stall. */
    check(nv_stall_decide(&d, 20500 * MS, 0, 19300 * MS, 19350 * MS, &age) == NV_STALL_NONE,
          "slice after its stage is the same stall");
    /* A second long Map in the same slice is a new event worth a dump. */
    check(nv_stall_decide(&d, 21200 * MS, 20600 * MS, 19300 * MS, 19350 * MS, &age) == NV_STALL_STAGE,
          "new stage in the same slice");
    check(d.reports == 2, "two dumps so far");

    /* The guest alone waiting on a fence (executor idle). */
    check(nv_stall_decide(&d, 30000 * MS, 0, 0, 29000 * MS, &age) == NV_STALL_FENCE, "fence stall");
    check(age == 1000 * MS, "fence age");
    /* A slice alone. */
    check(nv_stall_decide(&d, 40000 * MS, 0, 39000 * MS, 0, &age) == NV_STALL_SLICE, "slice stall");

    /* A start written after the watchdog read the clock is not a stall. */
    check(nv_stall_decide(&d, 50000 * MS, 50001 * MS, 0, 0, &age) == NV_STALL_NONE && age == 0,
          "start after now");

    /* Off (threshold 0) and the cap. */
    NvStallDecider off = decider(0, 16);
    check(nv_stall_decide(&off, 90000 * MS, 1 * MS, 1 * MS, 1 * MS, &age) == NV_STALL_NONE, "off");
    NvStallDecider capped = decider(500, 2);
    check(nv_stall_decide(&capped, 2000 * MS, 0, 1000 * MS, 0, &age) == NV_STALL_SLICE, "cap 1");
    check(nv_stall_decide(&capped, 4000 * MS, 0, 3000 * MS, 0, &age) == NV_STALL_SLICE, "cap 2");
    check(nv_stall_decide(&capped, 6000 * MS, 0, 5000 * MS, 0, &age) == NV_STALL_NONE, "cap holds");

    if (failures)
        return 1;
    printf("PASS: stall watchdog decision (16 checks)\n");
    return 0;
}
