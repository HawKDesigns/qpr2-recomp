/* Stream voice reaching an empty SSL table entry (offset 0, length 0).
 *
 * Run with RECOMP_APU_SSL_GUARD unset or 1: the voice must stay silent for a
 * few frames, then signal SSL B done and return to SSL A, and never read
 * guest address 0. Run with RECOMP_APU_SSL_GUARD=0 ("off" argument): the old
 * behaviour, which reads guest address 0 and never signals done. */
#include "../third_party/xboxrecomp/src/apu/apu_vp.c"
#include <assert.h>
#include <pthread.h>
static uint8_t test_ram[0x10000];
struct McpxApuDebug g_dbg, g_dbg_cache;
int g_dbg_voice_monitor = -1;
uint64_t g_dbg_muted_voices[4];
ApuIrqStats apu_irq_stats;
int apu_env_on(const char *name) { (void)name; return 0; }
const char *mcpx_apu_phys_class(uint64_t address) { (void)address; return "fixture"; }
uint8_t *mcpx_apu_phys(uint64_t address)
{ assert(address < sizeof(test_ram)); return test_ram + address; }

#define MARKER 0x5A5A                 /* what guest address 0 holds */

static uint8_t notifier_status(int ssl)
{
    int notifier = MCPX_HW_NOTIFIER_BASE_OFFSET + MCPX_HW_NOTIFIER_SSLA_DONE + ssl;
    return test_ram[0x9000 + notifier * 16 + 15];
}

/* Two guest contexts in one PIO stream: DirectSound's DPC (timer thread)
 * refilling the music voice's SSL B, and a title thread selecting a sound
 * effect voice in between. Steps alternate on a barrier so the interleaving
 * is the one QPR2 hit: DPC SET_CURRENT_VOICE 0, title SET_CURRENT_VOICE 2,
 * DPC SET_VOICE_SSL_B. */
static MCPXAPUState *s_race;
static pthread_barrier_t s_step;
static int s_race_idle;              /* the DPC pauses past the window */

static void *race_dpc(void *unused)
{
    (void)unused;
    mcpx_apu_vp_write(s_race, NV1BA0_PIO_SET_CURRENT_VOICE, 0, 4);
    pthread_barrier_wait(&s_step);
    pthread_barrier_wait(&s_step);
    if (s_race_idle) {
        struct timespec pause = {0, 20 * 1000 * 1000};
        nanosleep(&pause, NULL);
    }
    mcpx_apu_vp_write(s_race, NV1BA0_PIO_SET_VOICE_SSL_B,
                      (5u << ctz32(NV1BA0_PIO_SET_VOICE_SSL_A_BASE)) |
                      (1u << ctz32(NV1BA0_PIO_SET_VOICE_SSL_A_COUNT)), 4);
    return NULL;
}

static void *race_title(void *unused)
{
    (void)unused;
    pthread_barrier_wait(&s_step);
    mcpx_apu_vp_write(s_race, NV1BA0_PIO_SET_CURRENT_VOICE, 2, 4);
    mcpx_apu_vp_write(s_race, NV1BA0_PIO_SET_VOICE_TAR_PITCH, 0x1234u << 16, 4);
    pthread_barrier_wait(&s_step);
    return NULL;
}

/* thread_context: 1 per-thread targets, 0 off, 2 on but the DPC's write
 * comes after its sequence window (the shared register is used). */
static int race(int thread_context)
{
    s_race_idle = thread_context == 2;
    pthread_t a, b;
    s_race = calloc(1, sizeof(*s_race));
    assert(s_race);
    memset(test_ram, 0, sizeof(test_ram));
    s_race->regs[NV_PAPU_VPVADDR] = 0x1000;
    s_race->regs[NV_PAPU_FENADDR] = 0x9000;
    s_race->regs[NV_PAPU_VPSSLADDR] = 0xa000;
    voice_set_mask(s_race, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_DATA_TYPE, 1);
    pthread_barrier_init(&s_step, NULL, 2);
    pthread_create(&a, NULL, race_dpc, NULL);
    pthread_create(&b, NULL, race_title, NULL);
    pthread_join(a, NULL);
    pthread_join(b, NULL);
    assert(fe_ctx_on() == (thread_context != 0));
    if (thread_context == 2) {
        assert(s_race->vp.ssl[0].count[1] == 0 && s_race->vp.ssl[2].count[1] == 1);
        assert(s_fe_shared[FE_CV] == 1 && s_fe_cross[FE_CV] == 0 && s_fe_stray_ssl == 1);
        printf("PASS: a write after the thread's sequence window uses the shared register "
               "(counted as shared)\n");
    } else if (thread_context) {
        assert(s_race->vp.ssl[0].count[1] == 1 && s_race->vp.ssl[0].base[1] == 5);
        assert(s_race->vp.ssl[2].count[1] == 0);
        assert(s_fe_cross[FE_CV] == 1 && s_fe_stray_ssl == 0);
        /* The title's own write still reached its voice. */
        assert(voice_get_mask(s_race, 2, NV_PAVS_VOICE_TAR_PITCH_LINK,
                              NV_PAVS_VOICE_TAR_PITCH_LINK_PITCH) == 0x1234);
        assert(voice_get_mask(s_race, 0, NV_PAVS_VOICE_TAR_PITCH_LINK,
                              NV_PAVS_VOICE_TAR_PITCH_LINK_PITCH) == 0);
        printf("PASS: interleaved PIO from two threads: the DPC's SSL B reaches the stream "
               "voice, the title's pitch its own voice\n");
    } else {
        assert(s_race->vp.ssl[0].count[1] == 0 && s_race->vp.ssl[2].count[1] == 1);
        assert(s_fe_stray_ssl == 1);
        printf("PASS: thread context off reproduces the defect (SSL B on sound effect voice 2, "
               "counted as stray)\n");
    }
    free(s_race);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "race"))
        return race(1);
    if (argc > 1 && !strcmp(argv[1], "race-off"))
        return race(0);
    if (argc > 1 && !strcmp(argv[1], "race-idle"))
        return race(2);
    int guard = !(argc > 1 && !strcmp(argv[1], "off"));
    MCPXAPUState *d = calloc(1, sizeof(*d));
    float out[32][2];
    int played = 0, silent = 0, marker = 0;
    assert(d);
    memset(test_ram, 0, sizeof(test_ram));
    stw_le_phys(NULL, 0, MARKER);
    stw_le_phys(NULL, 2, MARKER);
    d->regs[NV_PAPU_VPVADDR] = 0x1000;
    d->regs[NV_PAPU_FENADDR] = 0x9000;
    d->regs[NV_PAPU_VPSSLADDR] = 0xa000;
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_SAMPLE_SIZE, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_CONTAINER_SIZE, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_STEREO, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_SAMPLES_PER_BLOCK, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_DATA_TYPE, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_CFG_FMT, NV_PAVS_VOICE_CFG_FMT_PERSIST, 1);
    voice_set_mask(d, 0, NV_PAVS_VOICE_PAR_STATE, NV_PAVS_VOICE_PAR_STATE_ACTIVE_VOICE, 1);

    /* SSL A: one valid 64-frame segment. SSL B: one empty table entry. */
    d->vp.ssl[0].base[0] = 0; d->vp.ssl[0].count[0] = 1;
    d->vp.ssl[0].base[1] = 1; d->vp.ssl[0].count[1] = 1;
    stl_le_phys(NULL, 0xa000, 0x4000);
    stl_le_phys(NULL, 0xa004, 64 | (1 << 16) | (1 << 18) | (1 << 23));
    for (int i = 0; i < 64; ++i) {
        stw_le_phys(NULL, 0x4000 + i * 4, 1000 + i);
        stw_le_phys(NULL, 0x4000 + i * 4 + 2, 1000 + i);
    }
    /* 0xa008/0xa00c (SSL B's entry) stay zero. */

    /* Two frames of SSL A, then SSL B's empty entry for the retry window.
     * (After the skip the fixture's SSL A is stale; a title refills it.) */
    for (int call = 0; call < 2 + SSL_INVALID_RETRY; ++call) {
        int n = voice_get_samples(d, 0, out, 32);
        if (n <= 0) { ++silent; continue; }
        for (int i = 0; i < n; ++i)
            if (out[i][0] == int16_to_float(MARKER)) ++marker;
        played += n;
    }

    if (guard) {
        assert(played == 64 && marker == 0);
        assert(notifier_status(0) == NV1BA0_NOTIFICATION_STATUS_DONE_SUCCESS);
        assert(notifier_status(1) == NV1BA0_NOTIFICATION_STATUS_DONE_SUCCESS);
        assert(d->vp.ssl[0].ssl_index == 0);         /* back on SSL A */
        assert(s_sslstat[0].invalid_skips == 1);
        assert(s_sslstat[0].invalid_frames == SSL_INVALID_RETRY);
        /* The title refilling SSL B two frames after its done signal is
         * reported as refill latency. */
        s_vlife_frame += 2;
        d->regs[NV_PAPU_FECV] = 0;
        mcpx_apu_vp_write(d, NV1BA0_PIO_SET_VOICE_SSL_B,
                          (1u << ctz32(NV1BA0_PIO_SET_VOICE_SSL_A_BASE)) |
                          (1u << ctz32(NV1BA0_PIO_SET_VOICE_SSL_A_COUNT)), 4);
        assert(s_sslstat[0].refills == 1 && s_sslstat[0].refill_frames_max >= 2);
        printf("PASS: empty SSL entry is skipped after %d silent frames with SSL B done; "
               "guest address 0 never read\n", silent);
    } else {
        /* The defect being fixed: the voice reads guest address 0 and never
         * finishes SSL B, so the title is never asked to refill it. */
        assert(marker > 0);
        assert(notifier_status(1) == 0);
        printf("PASS: guard off reproduces the old behaviour (%d sample(s) from address 0, "
               "SSL B never done)\n", marker);
    }
    free(d);
    return 0;
}
