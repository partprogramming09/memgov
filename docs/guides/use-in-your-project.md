# Use memgov in your project

**Reader:** whoever develops a translation layer, ports a game or tests one. [Back](../../README.md) · Next: [report format](report-format.md)

## In short

| You have | You run | You get |
|---|---|---|
| a translation layer | `memgov exam --baseline` | a failure only when a change makes it worse |
| a Windows game, or a port of one | `memgov observe`, then `memgov release` | whether stutters coincide with swap, and whether the game releases memory |
| another tool | the JSON report | stable fields to read from any language |

memgov is a tool you run next to your project. You do not link it, and none of its code goes into yours.

This guide writes `memgov`, which needs [installing it](../../README.md#start-in-3-steps). Without that, write `python3 -m memgov` from its folder.

## 1. Describe your layer

A card is a JSON file that says how to launch a program. Copy one from [`layers/`](../../layers/mullion.json); it can live in your own repository.

```json
{
  "id": "my-layer",
  "graphics_version": "commit abc1234",
  "wine_version": "11.0",
  "launch": ["{root}/bin/wine", "{exe}"],
  "env": {"WINEDEBUG": "-all"},
  "api": ["d3d11", "d3d12"],
  "arch": ["x86_64"],
  "wrapper": "untested"
}
```

`{root}` is replaced by `--root` and `{exe}` by the program. Every field, with its allowed values, is in [layer-card.v1.schema.json](layer-card.v1.schema.json), a JSON Schema that other tools can use to read or check the same card. An unknown or missing field stops memgov. A card launches programs: read it before using one you did not write.

## 2. Guard your layer against regressions

A layer with a known fault fails every plain exam, and an alarm that always rings gets ignored. A baseline keeps today's result and fails only when something gets **worse**:

```sh
# once, on the good version
memgov exam --target my-layer.json --root /path/to/build --out reports
cp reports/<report>.json baseline.json

# after each change
memgov exam --target my-layer.json --root /path/to/build --baseline baseline.json
```

| Exit code | Without `--baseline` | With `--baseline` |
|---|---|---|
| 0 | nothing breaks a promise | nothing got worse |
| 1 | something breaks a promise | something got worse |
| 2 | wrong option | wrong option, or the baseline is not comparable |
| 3 | something is inconclusive | something could not be compared; repeat it |
| 4 | memgov itself failed: it says nothing about the layer | the same |

From worst to best: breaks a promise, not implemented, legal but keeps the memory, passes.

[`examples/check-layer.sh`](../../examples/check-layer.sh) does the whole round with a temporary Wine prefix: the first run saves the baseline, the next ones compare.

```sh
examples/check-layer.sh my-layer.json /path/to/build baseline.json
```

### Pick how long an exam takes

Without `--mode` or `--runs`, `memgov exam` runs 3 repetitions of every probe the card supports. The modes choose a shorter or stricter set:

| Mode | Runs | Probes | Time | Use it for |
|---|---|---|---|---|
| `deterministic` | 1 | limits and correctness | 1–2 min | a fast sanity check |
| `quick` | 1 | all except leaks | 2–4 min | iterating on a change |
| `daily` | 3, with early stop if repetitions disagree | all except leaks | 5–7 min | day-to-day regression checks |
| `precise` | 5 | all | 12–16 min | deciding, or saving a baseline |
| `stress` | 1 | memory-reserve probes (`record12`, `indirect12`, `evict12`, `destroy12`, `budget`) | depends on the layer | whether reserves are released under RAM pressure |

`--runs N` overrides the repetitions, `--probe NAME` (repeatable) runs only those probes, `--group` picks one or more areas (`limits`, `memory`, `leaks`, `correctness`), and `--dx 11|12` picks a Direct3D version.

New options for checks and long sessions:

- **`--compare BEFORE AFTER`** compares two saved exam reports without running probes and lists the verdict changes.
- **`--allow-diff`** lets a baseline with a different memgov, macOS or Wine version be compared, printing a warning. Use it only for an indicative comparison.
- **`--under-pressure`** holds bounded background RAM pressure (at most 1/4 of RAM, capped at 2 GB) while measuring and releases it at the end. The report marks `under_pressure: true`. `--mode stress` turns it on and selects the reserve probes.
- **`--live`** starts the local web dashboard automatically and streams RAM and wired readings over SSE while the exam runs. It runs outside Wine and does not take GPU time from the layer.
- **Temporary Wine prefix and lock.** If `WINEPREFIX` is not set and the layer has `bin/wine` and `bin/wineserver`, `exam` creates a temporary prefix and removes it at the end. A global lock stops two memgov measurements from running at the same time.
- **`memgov clean`** finds orphan `doctor` caches, stale temporary Wine prefixes and, with `--screenshots`, discarded PNGs. Without `--yes` it only shows what it would remove. It never deletes `.json` reports.
- **Baselines with new probes.** A baseline saved before 0.7.0 does not contain `record12`, `indirect12` or `pipelines12`; save a new one after upgrading, or compare with `--allow-diff` for an indicative result.

Good to know:

- **Same Mac.** Baselines are refused if the chip, the RAM, or the version of macOS, Wine or memgov changed. Take a new one then. So is a baseline of another layer: `--compare` is for that.
- **Keep the card true.** Wine is asked its own version, so another Wine is refused even if the card was not updated. The version of the graphics part is only what the card says: update it with each build.
- **Continuous integration** needs a Mac of your own with the layer. Virtual machines of hosted services have not been tested.
- **32 bits is another path.** Older games run through the 32-bit part of the layer. If your card lists `i386` in `arch`, `--arch i386` examines that part, with a baseline of its own.
- **ARM64 is another one.** If your Wine runs ARM64 programs of Windows, list `aarch64` in `arch` and use `--arch aarch64`. `observe` picks the right `dxgi.dll` by itself; an ARM64EC game uses the `x86_64` one.
- For a quick look while you work: `--mode deterministic`, or `--probe destroy11 --runs 1`. Decide with `--mode precise` (5 runs) or an explicit `--runs 5`; fewer than 3 runs is only a hint.
- Do not run other heavy programs meanwhile. If the Mac runs short of memory, the result is inconclusive (unless you are deliberately testing that with `--under-pressure`).

## 3. From the verdict to your code

| Probe | If it says | Look at |
|---|---|---|
| `offer_texture`, `offer_buffer` | `breaks`, no answer | `ReclaimResources` returns without writing its answers |
| `offer_*` | `improvable` | legal: offering is only a hint. Memory could be released while offered |
| `destroy11`, `destroy12` | `improvable` | blocks kept for reuse with no limit or no expiry |
| `reload11`, `reload12` | `improvable` | memory is released on a timer, or too late: when a game changes level, the old one is still there while the new one loads |
| `evict12` | `improvable` | `Evict` answers well and frees nothing |
| `cycles11`, `cycles12` | `improvable` | something small stays each time: a query, a view, a list, a fence. At a few KB each, a long session adds up |
| `shaders11`, `shaders12` | `improvable` | each different shader leaves something behind after the game lets it go. A cache by content is legal and useful, but look whether it keeps more than it needs, such as the parsed shader beside the compiled one. Same shaders again should add nothing |
| `samplers12` | `breaks` | Direct3D 12 allows [2048 samplers in a heap](https://learn.microsoft.com/windows/win32/direct3d12/hardware-support). Metal on an M1 or M2 tells apart 1024 per process, and past that it samples wrong without an error. Sharing the equal ones helps; so does a warning in your log |
| `timestamps12` | `improvable` | one Metal counter heap per query heap: a process has few. Sharing them avoids an "out of memory" that is not about memory |
| `timestamps12` | `breaks` | a GPU time came back as 0: direct queues [always support timestamps](https://learn.microsoft.com/windows/win32/direct3d12/timing) |
| `record12` | `improvable` | 16 lists of 50 000 dispatches ran and were let go with their allocators, and the memory stays. An allocator [may not shrink when it is reset](https://learn.microsoft.com/windows/win32/direct3d12/recording-command-lists-and-bundles), but here none is left: look at the pool behind them, and whether its free parts go back to macOS. When it `passes`, read the MB too: giving everything back does not make a huge peak small |
| `indirect12` | `improvable` | 32 finished lists, each with one `ExecuteIndirect` of up to 8192 draws and only 8 real ones. Turning each one into a Metal indirect command buffer costs memory for the 8192, and games keep several frames of lists. Legal, but see whether the buffers can be shared once the GPU is done |
| `budget` | `improvable` | the layer announces more memory than the Mac has, alone or adding its own and the shared: on a Mac both are the same RAM |
| `mem_reset` | `improvable`, "once written again" | the memory came back, but macOS no longer counts it when the game writes again, so reports fall short |
| `mem_reset` | any | Wine answers this one, not the graphics part |

For the first case: a layer that never discards offered content only has to say so:

```cpp
HRESULT STDMETHODCALLTYPE ReclaimResources(UINT count, IDXGIResource *const *resources, BOOL *discarded) {
  // nothing is ever thrown away, so every resource is still intact
  if (discarded)
    std::fill_n(discarded, count, FALSE);
  return S_OK;
}
```

If the layer does release the memory, it must answer `TRUE` for the ones it lost. Microsoft documents both answers in [ReclaimResources](https://learn.microsoft.com/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgidevice2-reclaimresources).

Then run `memgov exam --target my-layer.json --root /path/to/build --probe offer_texture --probe offer_buffer`: the probe fills the answers with an impossible value first, so silence is noticed.

## 4. Measure a game

```sh
memgov observe --target my-layer.json --root /path/to/build --timeout 300 game.exe
memgov release --from-s 60 results/<report>.json
```

`--from-s` is the second when loading ends: what a game destroys while loading says nothing about playing.

| `observe` says | It means |
|---|---|
| `coincides` | during the stutter, the game read from disk and the Mac read from swap |
| `does not coincide` | it did not: look at shaders or files |
| `inconclusive` | swap was so frequent that a coincidence proves nothing, or readings are missing |

Each stutter also carries an optional `cause` (`swap`, `disk`, `cpu` or `waiting`) so pauses that do not come from swap can be told apart. At the end, after frame counting stops, `observe` takes one macOS `footprint` snapshot (`memory_breakdown`: `own_mb`, `graphics_mb`, `other_mb`, `total_mb`) without pausing the game, and writes the raw time series next to the report as `.raw.json.gz` (for example `<report>.raw.json.gz`) so you can re-run rules without playing again. Add `--live` to stream RAM and wired readings to the dashboard while you play.

To compare two builds or two layers instead of a memory limit, keep one report of each and run:

```sh
memgov compare --before old.json --after new.json
```

`compare` uses the `footprint` breakdown (`own_mb`) when both reports have it. `memgov auto --root-b /path/to/other-build --target-b other-layer.json` does the same while playing a route; `--in-place` leaves the game window where it is, so it also works while the Mac is locked.

To browse saved reports, timelines, memory breakdowns and A vs B comparisons:

```sh
memgov live --open          # serves http://127.0.0.1:8765/ and opens the browser
```

`exam --live` and `observe --live` start the same dashboard for you and print its local URL. The dashboard is plain Python HTTP + SSE, runs outside Wine, and does not add GPU work or change timings. Clean up leftovers when a session is over:

```sh
memgov clean                 # dry run: lists orphan caches, stale prefixes and sizes
memgov clean --yes --screenshots
```

| `release` says | It means |
|---|---|
| `barely releases` | the game destroyed less than 10 % of what it holds: releasing faster in the layer would not help it |
| `releases` | it destroyed 10 % or more: the layer has something to give back |

The 10 % is provisional. If Steam opens the game, use `--launch '<command>'` instead of `--root`. The command may stay open while you play; memgov closes the game at the end, not the command.

If memgov is killed while it measures, its `dxgi.dll` stays next to the game. `memgov doctor --game game.exe` finds it and says what to delete.

To see whether a game adapts to a smaller Mac, measure it twice, the second time with `--limit-mb 1024`, and give both reports to `memgov compare`. The game is only *told* there is less memory; the Mac still has it all.

## 5. Practice programs

`make` also builds programs whose numbers are known. Use them to check that memgov works with your layer before you believe what it says about a game.

| Program | Known result in `memgov observe` |
|---|---|
| `known_frames.exe d3d11`, `known_frames32.exe d3d11`, `known_framesarm64.exe d3d11` | 600 frames |
| `known_memory.exe d3d11`, `known_memory32.exe d3d11`, `known_memoryarm64.exe d3d11` | created 193 MB, destroyed 144 MB (with `d3d12`, a layer may ask for a little more) |
| `practice_game.exe d3d11 keep 60` | `release --from-s 15` says `barely releases` |
| `practice_game.exe d3d11 stream 60` | `release --from-s 15` says `releases` |

To check the exam itself, `python3 probes/check_exam.py --target <card> --root <installation>` runs it with 58 planted cases: layers that lie, change one pixel, never release or refuse, which must be noticed, and odd but healthy ones, which must not be blamed. With DirectX 12 it takes about 8 minutes and ends with `58 of 58 as expected`; a layer without DirectX 12 has fewer cases. `--plant <fault>` runs only the cases with that fault.

### See a limit with your own eyes

`demos.exe` is the unified visual catalog: 18 interactive demos in one executable (also built as `demos32.exe` and `demosarm64.exe`) with no external libraries. Each demo draws an HUD inside the window and inside the saved `.bmp`: GPU and API name, timing/GPU data, a readable legend, the current knobs, and a 5×7 bitmap font drawn without extra libraries. They are for looking, not for judging: they give no verdict.

```sh
demos.exe --list
demos.exe samplers --seconds 10 --save samplers.bmp --json samplers.json
demos.exe draw-views --count 2000 --sweep --save sweep.bmp --json sweep.json
```

| Option | Does |
|---|---|
| `--list` | lists the 18 demos |
| `--count N` | sets the load (default: each demo's own) |
| `--size-mb N` | sets a buffer or texture size for demos that use one |
| `--seconds N` | closes the window after N seconds |
| `--toggle` / `Space` | turns the demo's alternate feature on or off |
| `--sweep` / `W` | runs a 5-step escalating load sweep (25 %, 50 %, 100 %, 150 %, 200 %), auto-scales it, draws the scaling curve in the HUD and exports every `step_<count>` in `--json` |
| `--save FILE.bmp` / `S` | saves the current picture with the HUD |
| `--json FILE.json` | writes the metrics (see the [report format](report-format.md)) |

Keyboard knobs in the window: `+`/`-` change the load, `Space` toggles the alternate mode, `W` runs the sweep, `R` reruns, `S` saves the picture and JSON, `Esc` quits.

| # | Demo | What it shows | Knob / sweep |
|---|---|---|---|
| 01 | `samplers` | 2048 Direct3D 12 samplers; on an M1 or M2 the lower half reads wrong past 1024 | samplers count |
| 02 | `times` | 40 GPU timestamp query heaps; refused or blank times and layers losing graphics | heap count |
| 03 | `levels` | memory while levels change four times | load, size |
| 04 | `shaders` | distinct compute shaders per lap | shaders per lap |
| 05 | `leaks` | repeated small buffer create/destroy cycles | cycles per lap |
| 06 | `lent` | DX11 textures lent and asked back (Offer/Reclaim) | texture count |
| 07 | `lists` | long Direct3D 12 command lists (`Dispatch`) | calls per list |
| 08 | `indirect` | `ExecuteIndirect` with a large `MaxCommandCount` | draws |
| 09 | `pipelines` | graphics PSOs with input layouts, the Monster Hunter Rise PR #833 failure | PSO count |
| 10 | `shader-cache` | cold versus warm shader cache pass, timing and disk | unique vs repeated |
| 11 | `practice-live` | a controlled live texture pool scene with RAM/wired/FPS readings | pool size, keep/levels/stream |
| 12 | `pipeline-stats` | Direct3D 12 pipeline statistics queries on vs off | draws per frame, toggle |
| 13 | `occlusion` | occlusion queries on vs off | queries per frame |
| 14 | `late-samplers` | static vs late-mutated samplers | samplers per frame |
| 15 | `draw-views` | mass SRV creation overhead | SRVs per lap |
| 16 | `barriers` | compute-to-read UAV barrier coherency | load |
| 17 | `srgb-depth` | linear vs sRGB 2K copy overhead | load |
| 18 | `border-color` | sampler BORDER address mode colour, DX11 vs DX12 | colour, API |

Memory can only be read from outside a program, so the original gallery also has Python launchers. `gallery.exe` draws what the exam counts, one tile per thing asked for at once: whole and light, right; small and orange, wrong without an error; grey, refused by the layer. An orange frame means no answer, with a light centre if the content was still there; a light frame, lost and told, which is legal.

| Example | Tiles | What a limit looks like |
|---|---|---|
| `gallery.exe samplers` | 2048 samplers | on an M1 or M2, the lower half turns orange: Metal tells apart 1024 |
| `gallery.exe times` | 40 query heaps for GPU times | the last ones are grey; a layer may even lose the graphics right after |
| `gallery.exe lent` | 16 textures lent and asked back | orange frames: the layer returned without saying whether they survived |

Add seconds to close it by itself, and a file to keep the picture: `gallery.exe samplers 10 picture.bmp`.

Five more original examples start from Python. They run a probe of the exam and a second window draws each reading:

```sh
WINEPREFIX=/path/to/a/prefix python3 probes/gallery.py levels --target <card> --root <installation>
```

| Example | Bars | What a fault looks like |
|---|---|---|
| `levels` | memory while the level changes four times | orange above the line: the old level is still there when the new one arrives |
| `shaders` | one per lap of different shaders | each one taller than the last |
| `leaks` | one per lap of small textures, buffers, queries and lists | the same |
| `lists` | four a second while long command lists are recorded and let go four times | orange at the end: no list is left and the memory is still there |
| `indirect` | the same, with lists where the GPU counts the draws | orange while the game has them: they hold more than 64 MB |

The grey line is what one level takes, or what the first lap left. `--dx 11` tries DirectX 11, and `--seconds` and `--picture` do the same as above. The title has the top of the scale and the verdict of that one run.

## What memgov cannot tell you

- That memory **caused** a stutter. It only sees that both happened together.
- Anything about games that bring their own `dxgi.dll`.
- Whether an unmeasured thing is zero: if a layer does not let memgov count, the report says so.
