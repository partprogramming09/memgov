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

Good to know:

- **Same Mac.** Baselines are refused if the chip, the RAM, or the version of macOS, Wine or memgov changed. Take a new one then. So is a baseline of another layer: `--compare` is for that.
- **Keep the card true.** Wine is asked its own version, so another Wine is refused even if the card was not updated. The version of the graphics part is only what the card says: update it with each build.
- **Continuous integration** needs a Mac of your own with the layer. Virtual machines of hosted services have not been tested.
- **32 bits is another path.** Older games run through the 32-bit part of the layer. If your card lists `i386` in `arch`, `--arch i386` examines that part, with a baseline of its own.
- **ARM64 is another one.** If your Wine runs ARM64 programs of Windows, list `aarch64` in `arch` and use `--arch aarch64`. `observe` picks the right `dxgi.dll` by itself; an ARM64EC game uses the `x86_64` one.
- For a quick look while you work: `--probe destroy11 --runs 1`. Decide with 5 runs, the default.
- Do not run other heavy programs meanwhile. If the Mac runs short of memory, the result is inconclusive.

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

To check the exam itself, `python3 probes/check_exam.py --target <card> --root <installation>` runs it with 56 planted cases: layers that lie, change one pixel, never release or refuse, which must be noticed, and odd but healthy ones, which must not be blamed. It takes about 8 minutes and ends with `50 of 50 as expected`; a layer without DirectX 12 has fewer.

### See a limit with your own eyes

`gallery.exe` draws what the exam counts, one tile per thing asked for at once: whole and light, right; small and orange, wrong without an error; grey, refused by the layer. An orange frame means no answer, with a light centre if the content was still there; a light frame, lost and told, which is legal. It is for looking, not for judging: it gives no verdict.

| Example | Tiles | What a limit looks like |
|---|---|---|
| `gallery.exe samplers` | 2048 samplers | on an M1 or M2, the lower half turns orange: Metal tells apart 1024 |
| `gallery.exe times` | 40 query heaps for GPU times | the last ones are grey; a layer may even lose the graphics right after |
| `gallery.exe lent` | 16 textures lent and asked back | orange frames: the layer returned without saying whether they survived |

Add seconds to close it by itself, and a file to keep the picture: `gallery.exe samplers 10 picture.bmp`.

Memory can only be read from outside a program, so five more examples start from Python. It runs a probe of the exam and a second window draws each reading:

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
