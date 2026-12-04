# Linux build (x86-64)

Windows with the D3D11 native renderer is the performance target. The Linux
build exists to exercise the guest boot path, the runtime and the tooling
without a Windows machine. It uses the runtime's software NV2A raster, since
the D3D11 ROV path is Windows-only, so **its frame rate says nothing about
the Windows renderer**. Run manifests from this build carry
`"renderer": "software"`.

## What has been verified

| Check | Result |
| --- | --- |
| Runtime libraries build with GCC 13 | Pass |
| Title glue compiles and links against the runtime | Pass, with stub game code (`tools/qpr2_link_check.py`) |
| Start-up checks: renderer ABI, 70/70 callbacks, 52/52 level callbacks | Pass |
| Runtime init and shutdown with a synthetic five-function XBE: memory layout, APU, kernel bridge, OHCI, NV2A registrations | Pass, exit code 0 |
| Trapped register access through the title's SIGSEGV handler (APU read, AC'97 channel reset) | Pass |
| SDL window path, guest on its own thread (SDL dummy video driver) | Pass |
| Frame trace recorder and exporter | Pass |
| `[THREAD-CPU]` report | Pass |
| Lift of the retail XBE on Linux | Pass: 8,923 of 8,933 functions translated, 0 failed; the other 10 are the reviewed manual overrides. All 29 verified table entry points dispatched |
| Real build from the lifted code | Pass (GCC 13, `Release`) |
| Boot and native XMV intro (AKA/Acclaim, Climax, ATV2 FMV) | Pass |
| Press Start, profile load from the save, main menu | Pass |
| Rider Select and ATV Select 3D menus | Pass, models and tyres drawn |
| Dunes: Lagoon track select, preview camera, countdown with the full grid and HUD | Pass |
| Driving: throttle, jump, trick scoring, crash into the wall, ragdoll and reset fade | Pass |
| Results screen and clean exit after a race | Not yet reached |
| Launcher interrupted with SIGTERM | Game stopped, run finalised as `interrupted` (exit 130) with exports |
| Crash report format | The POSIX handler prints the same `[CRASH] access violation: read/write at host=... fault=...` line as Windows, which `qpr2_debug_metadata.py failure` parses |
| Audio output | Not checked (headless runs use SDL's dummy audio driver) |

First checked on November 14 from frame dumps of headless runs, driven with
`RECOMP_PAD_LIVE` and `tools/qpr2_drive.py`, and repeated on November 19 on
this tree (renderer revision 1706) from title screen to driving. That is a
visual check of one route, not a regression suite.

On the 2-core machine used, the software rasteriser ran the menus at about
3 FPS and the race at 1–2 FPS, with the FIFO executor using ~98% of a core.
Those numbers say nothing about the Windows renderer.

A fixed `RECOMP_PAD_SCRIPT` timeline recorded on one build lost the track
selection press on a faster build: the press landed while the screen was
still settling. For anything past the main menu, drive with
`RECOMP_PAD_LIVE` and look at the frames, or leave generous gaps.

## Build and run

Dependencies: a C toolchain, CMake 3.20+, Ninja or Make, SDL2 and OpenSSL
development packages, Python 3.10+ with Capstone.

```sh
sudo apt install build-essential cmake ninja-build libsdl2-dev libssl-dev
python3 -m pip install capstone
python3 tools/qpr2_run_posix.py --mode Benchmark
```

`tools/qpr2_run_posix.py` is the counterpart of `rebuild-and-run.ps1` for the
parts that exist off Windows: XBE fingerprint check, lift, build, run with the
shared profile in `tools/qpr2_runtime.psd1`, a run folder with the same
`run.json` keys, frame-trace export, memory-map export and failure context.
With no display it runs headless. `--build-only`, `--timeout-seconds` and
`--no-frame-trace` match the Windows switches.

Differences from Windows:

- No D3D11 renderer, so no native ROV, raw GPU geometry or literal material
  shaders. The shader preparation steps are skipped.
- The generated native vertex header is not used; unsupported programs run in
  the interpreter.
- Audio goes through SDL2. Controllers go through SDL game controllers.
- F1, F4–F7 and F10 phase marks work in the SDL window. F3 excludes a pause
  interval. F2 overlay and F8 capture are Windows features.

## Driving a run without a controller

`RECOMP_PAD_LIVE=<file>` makes the runtime read button presses appended to a
file while the game runs, and `RECOMP_FB_DUMP=<prefix>` dumps a frame at each
periodic report. `tools/qpr2_drive.py` wraps both: `press` appends checked
button specs, `sheet` tiles the newest dumps into one image. Its docstring has
the route from the title screen to the Dunes1 countdown.

## Checks that need no game files

```sh
python3 tools/qpr2_link_check.py
python3 tools/qpr2_link_check.py --toolchain tools/mingw-w64-x86_64.cmake
```

The first builds the title and runtime natively with stub game code, then
runs the two smoke boots listed in the table. The second cross-compiles and
links the **Windows** configuration (D3D11 renderer, Win32 presenter, VEH
handler) with MinGW-w64, which catches Windows build breaks from a Linux
host. It does not run the result, and MSVC remains the supported Windows
compiler.

## Runtime change made for this port

The AC'97 bus-master write trap never armed on x86-64 Linux. The arming code
named arm64 as the only POSIX host and sent x86-64 down the Win32 path, where
it failed with "could not arm the bus-master write trap; a channel reset will
spin". The store decoder for x86-64 Linux already existed. The guard now
covers both, and the link check's AC'97 step fails without the fix.
