/* No recompiled DSP program (no capture yet: see tools/qpr2_dsp_programs.py). */
#include <stddef.h>
struct McpxDspProgram;
const struct McpxDspProgram *qpr2_dsp_programs_get(unsigned *count);
const struct McpxDspProgram *qpr2_dsp_programs_get(unsigned *count)
{
    *count = 0;
    return NULL;
}
