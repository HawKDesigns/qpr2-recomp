# CLAUDE.md: QPR2 static recompilation

Rules for any Claude session working on this project. Put this file at the root of the title checkout (`qpr2-recomp-clean-v1-v017/`).

## Project

- **What:** a static recompilation of the original Xbox game *ATV: Quad Power Racing 2* to native Windows.
- **Two repositories:**
  - **Title** `qpr2-recomp` (branch `clean-v1-v017`): title glue, the lift pipeline, the launcher (`rebuild-and-run.ps1`, `launcher/settings-schema.json`), fixtures (`tools/test_qpr2_*.py`).
  - **Runtime** `xboxrecomp` (QPR2 fork of XboxRecomp v0.17.0): kernel, NV2A pushbuffer executor (`src/kernel/nv2a_pb_exec.c`), the D3D11 renderer (`src/kernel/nv2a_gpu_*`), audio (APU/DSP), USB (`src/usb/ohci.c`). It sits at `third_party/xboxrecomp` in the title (a symlink in a work container).
- **Lockstep:** title and runtime are released as a pair with matching renderer revision.
- **Two lines:**
  - The **reference build** is runtime `_78` / title `_76` (clean v1 on v0.17.0, revision 1706). Phase 0 instrumented builds continue that numbering (`_79` / `_77`).
  - The **clean v2** line starts at `clean-v2_1` on both repos, with renderer revisions from 2000.
- **Target:** steady 60 fps at render scale 4 on the user's machine (Ryzen 9 5950X, RX 6900 XT, Windows, MSVC). Everything that can run on the GPU should.

## Never

- **Never put retail game data or generated code in a repo, package or patch:**
  - `game/` contents, XBE, assets, DSP captures (`dsp-capture-*.bin`);
  - `src/recomp/gen`, `src/generated`, `analysis/`, `logs/`;
  - `src/kernel/nv2a_vsh_compiled.h` (generated from the XBE);
  - `src/kernel/nv2a_gpu_shader.h` (build artifact).

  Lifted code may be read locally for analysis only.
- **Never write the user's email address into any file.** Grep every package and patch for it before delivery.
- **Never copy xemu (GPL) code.** Read it locally as a behaviour oracle only.
- **Never use `rm -rf` with wildcards or unquoted variables.** Delete explicit paths.
- **Never work around a blocked domain or tool** (WebFetch, gh). Report it instead.
- **Never claim hardware results you did not get from the user's logs.** Say what was tested where (Linux fixtures, MinGW compile, D3D11 shim) and what was not.

## Always

- **Instrument before changing game-facing behaviour.** If a fix rests on an assumption about what the game draws or does, first add logging or a dump that proves it, get a run, then change. The RT history in `QPR2_RT_EXPERIMENTS_AND_KNOWLEDGE.md` shows the cost of skipping this.
- **Delete what fails.** No disabled paths, no dead settings, no commented-out code. Removing a feature removes its code, setting, launcher entry, docs and fixtures in the same change.
- **Comment why.** Every file has a header saying what it owns. Every non-trivial function says why it exists and what units it uses.
- **Keep C/HLSL shared code fxc-safe:**
  - no struct-valued `?:`;
  - no GCC built-ins or attributes;
  - bounded loops;
  - `static inline` for test-only helpers.
- **Verify every delivery:**
  1. Affected fixtures pass.
  2. Windows compile check passes (`ninja` in the MinGW link-check build).
  3. Full suite: the reference must not add failures to its 42-fixture baseline (`QPR2_AUDIT_2026-11-30.md` §5); clean v2 must keep the suite fully green. In a container without the local lift output (`src/recomp/gen`), the 7 importers of `test_qpr2_gpu_event` fail as well; compare against a baseline run in the same container.
  4. Patch applies and reproduces the tree.
  5. Privacy grep is clean.
- **Document every behaviour change:**
  - a `QPR2_RUNTIME.md` entry with the measured reason;
  - `docs/runtime/environment-variables.md` for settings;
  - the launcher schema for user-facing settings;
  - the RT knowledge doc for RT work.

## Workflow with the user

- The user builds and runs on Windows (`rebuild-and-run.ps1 -Mode Benchmark`) and sends a results zip plus screenshots or recordings.
- Analyse each zip in its own directory. Use `python3 -m qpr2_research runs …` (research library) for numbers and `[TAG] key=value` lines in `run.stderr.log` for details.
- Ask for phase marks (F5 countdown, F6 clear track, F7 behind AI, F4 off) and for any dump keys the current build adds.
- Ask the user only when blocked on a real decision. The user expects work to proceed from the documents.
- Deliver full zips of both trees and incremental patches against the previous delivery. Reply in a few sentences: what changed, how it was tested, what to look for.

## Current focus

**Order set by the user (December 1):** match the reference's performance **without** traced shadows first; RT is the last focus. **Later the same day:** the target is a steady 60 fps on every track at every moment (the countdown included), RT off; removal (X2) is paused. Work from `QPR2_PHASE0_FINDINGS_2026-12-01.md` §7; runs are launcher-only (`docs/PERF_60_RUNS.md` in the title). Every Phase 0 and parity run is made with `RECOMP_RT_SHADOWS` off. The RT experiments (E0–E8) wait for an RT-only build before Phase 7.

The clean v2 restart (`QPR2_CLEAN_RESTART_DESIGN.md`):

- **Phase 0** experiments first: the instrumented reference build (runtime `_81` / title `_79`, revision 1709: X2 sets, X4 stall watchdog, X5 method histogram, lift audit, the F2 and USB stuck-queue fixes, RT normals only with RT, launcher settings in PowerShell runs), the feature ledger, fixture triage. Status: `QPR2_CLEAN_RESTART_DESIGN.md` §7 and `QPR2_PHASE0_FINDINGS_2026-12-01.md`.
- Then phases 1–8, each only at ≥ 95% confidence.
- Traced shadows are Phase 7 (`QPR2_RT_DESIGN.md`).
- Coding, settings, logging and debugger rules are in `QPR2_SOURCE_AND_DEBUG_SPEC.md`.
- Findings live in `QPR2_PROJECT_KNOWLEDGE.md` and `QPR2_RT_EXPERIMENTS_AND_KNOWLEDGE.md`. Append v2 findings; never rewrite history.

## Commands

```sh
# from the title checkout (reference: ~/w/ref/..., clean v2: ~/w/v2/...)
python3 tools/test_qpr2_rt_shadow.py                     # RT reference, synthetic frames, world solve, lints, kernel compiles
python3 tools/test_qpr2_rt_frame.py 1                    # RT host code through the D3D11 shim (omit "1" for scales 1/2/4)
python3 tools/qpr2_link_check.py --build-dir ~/w/bld/lc-win --toolchain tools/mingw-w64-x86_64.cmake --no-smoke
(cd ~/w/bld/lc-win/cmake && ninja)                       # Windows compile check
ls tools/test_qpr2_*.py | xargs -P 8 -I{} sh -c 'n=$(basename {} .py); timeout 2400 python3 {} > /tmp/run/$n.log 2>&1; echo $? > /tmp/run/$n.rc'
```

Run the full suite in the background; a tool call is limited to 10 minutes.
