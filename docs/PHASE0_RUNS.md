# Phase 0 runs (runtime _80 / title _78, renderer revision 1708)

**Paused (December 1):** the user asked to put removal (X2) aside and work
toward a steady 60 fps first; see `docs/PERF_60_RUNS.md`. The X2 sets and
`-X2Off` stay for later; a run from PowerShell now carries the launcher's
settings, so an X2 pair is comparable with launcher runs.

**F2 (stats panel):** it now shows. The frame summary leaves out every frame
drawn while it is open (so the panel cannot skew the numbers), so close it
before the part of a run you want measured. In the December 1 slower-track
run it was switched on invisibly in boot, and the summary had no race
frames.

The Phase 0 reference build is the reference (`_78`/`_76`) plus instrumentation:
nothing it renders, plays or times is meant to change. Its runs answer the
clean v2 restart's open questions before any v2 code is written
(`QPR2_CLEAN_RESTART_DESIGN.md` §4). Traced shadows stay **off** for all of
them: the restart matches the reference's performance without RT first, and
RT is the last phase.

Before starting, in the launcher's settings make sure **Ray-traced sun
shadows** is off (the launcher exports its settings to every run, including
the ones below).

## 1. One Benchmark race (X4, X5 and the new baseline)

```powershell
.\rebuild-and-run.ps1 -Mode Benchmark
```

Dunes: Lagoon, the usual checklist (intro, menus, Rider/ATV Select, preview,
countdown, race with a jump, a trick, a crash and reset, finish, results,
exit), with the phase marks: **F5** at the countdown, **F6** on a clear track,
**F7** behind the AI, **F4** off. If a 2-3 s freeze happens, keep playing;
the watchdog writes what the executor was doing (`[STALL-WATCHDOG]`).

What it gives:

- `[STALL-WATCHDOG]` / `[STALL-END]` for any stall over 500 ms
  (`qpr2_research runs stall <run>`);
- `[PB-METHOD-HIST]` unhandled methods per scene
  (`qpr2_research runs methods <run>`);
- a fresh reference baseline at revision 1707 (`runs parity`, `runs summary`).

## 2. X2 matched pairs (which unproven options earn their keep)

`-X2Off <set>` forces one removal set of `tools/qpr2_x2_sets.psd1` off for
that run and records it in `run.json` (`x2_off`). Start with `All` (sets A-D
together):

```powershell
.\rebuild-and-run.ps1 -Mode Benchmark                 # 1  reference
.\rebuild-and-run.ps1 -Mode Benchmark -X2Off All      # 2  set off
.\rebuild-and-run.ps1 -Mode Benchmark -X2Off All      # 3  set off
.\rebuild-and-run.ps1 -Mode Benchmark                 # 4  reference
```

Same track, same marks, as close to the same drive as you can. The first
run of a set may compile shaders the reference never needed (set C changes
the material programs); the alternated order keeps that out of the
comparison. Then, only if `All` shows a loss or a visual change, the same
four runs for each of `A`, `B`, `C`, `D`. Sets `E` (completion batching) and
`F` (texture watch and access cache, two older Proven items) are measured on
their own the same way.

| Set | What it turns off |
| --- | --- |
| A | Readback/publication refinements (surface rotation, partial and SIMD readback, batch readback, resumed-pixel retire, seed reuse) |
| B | Upload paths (upload cache and stream, mixed-upload coalescing, stream union, raw upload stream, fast reserve, bulk texture, batch uploads) |
| C | Material and emulated-pixel refinements (quad sampling, vector combiners, empty reject/stats, compact and literal materials, skip-unchanged, stage liveness, state interning, native simple, micro fusion) |
| D | Mesh cache policy (2Q, balance, word hash) and point bounds |
| E | Completion batching (fence and event batches, slice pipeline, report-only, disjoint clear, target pool) |
| F | Texture write watch and the guest-access cache |

Tell me if a set breaks something on screen (missing or wrong geometry,
flicker, a crash): that is a correctness dependency, and it is as useful as
a timing.

## 3. Lift audit (X1, two minutes, no game run)

On the machine that holds the lift output:

```powershell
python tools/qpr2_lift_audit.py src/recomp/gen
```

It counts instructions the current lifter turns into comments (the C compiler
drops them). Upstream XboxRecomp v0.18.0 lifts the xmm integer forms among
them. The output is counts by mnemonic only, no code; paste it or put it in
the results zip.

## What to send

The results zip of each run (as usual), the lift audit output, and a note of
which run was which if the order differs from the above.
