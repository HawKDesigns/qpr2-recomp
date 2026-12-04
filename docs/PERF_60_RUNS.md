# Runs toward 60 fps everywhere (runtime _81 / title _79, revision 1709)

The goal: a steady 60 fps on every track and in every part of a race,
countdown included. Traced shadows stay off for all of these.

## Where the time goes (December 1 runs)

| Scene | Frame | Executor busy | Waiting on the GPU | Commands per frame |
| --- | --- | --- | --- | --- |
| Dunes 1 race | 16.7 ms (60 fps, vsync) | ~12 ms + pacing | ~2 ms | ~50,000 words, ~590 draws |
| Dunes 1 countdown | 20 ms (50 fps) | 97% | ~5 ms | ~100,000 words, ~1,320 draws |
| Slower track race | 22 ms (45 fps) | 99% | ~4.4 ms | ~75,000 words |

The GPU itself needs only 5-7 ms a frame. Everything waits on one thread,
the FIFO executor, which turns the game's GPU commands into D3D11 work. It
loses time in two ways:

1. **Waiting for the GPU.** Every frame the game draws its 3D arrow into
   small 128x128 and 256x256 targets that share depth memory with the
   screen. Coming back to the screen, the runtime copies those targets back
   to game memory and waits for the GPU each time. A clear does the same.
   Two launcher experiments remove those waits. They showed a one-frame
   glitch when both were on (November 26), before another fix changed how
   those targets are cleared, so each is tried alone.
2. **CPU work per command.** About a quarter of the countdown's draws use
   geometry the game rewrites every frame, so it is copied, compared and
   uploaded again each time. _81 removes one avoidable part of that
   (normals only traced shadows use, about 1 ms a countdown frame).

## The runs (all from the launcher, Benchmark)

Same settings as usual (render scale 5), Dunes 1, the usual route, with
**F5 at the countdown** and **F7 or F6 in the race**. Keep F2 closed while
the countdown and race are on screen: frames drawn with the panel open are
left out of the numbers.

1. **_81 as it is.** Shows what the normals change bought (the _79 run had
   49.9 fps in the countdown, 59.1 in the race).
2. **Performance > Experiments > "Hand over depth from smaller passes" on**
   (nothing else changed). Watch the countdown and the HUD for a flash, torn
   or misplaced geometry, or a wrong arrow.
3. **That one off again, "Clears wait only for what they overlap" on.**
   Same things to watch for.
4. **The slower track:** run 1, plus 2 or 3 if either helped.

Please send the results zips and say what looked wrong and when. If one
experiment is clean and faster, it becomes the default and the other is
tried with it.

Optional, for one countdown: render scale 3 instead of 5. If the countdown
gains a lot, the GPU's own latency is part of the waits, which changes what
to do next.
