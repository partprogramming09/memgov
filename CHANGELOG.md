# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.7.1] - 2026-12-31

### Added
- `memgov exam --live` and `memgov observe --live`: start the local web dashboard automatically and stream live RAM/wired readings over SSE while measuring.
- `memgov exam --under-pressure` and `--mode stress` (also exposed in `memgov mcp` as `under_pressure`): apply bounded background RAM pressure (capped at 1/4 of RAM, max 2 GB) to test whether layers release reserves under pressure.
- `demos.exe --sweep` (and the `W` key): runs a real 5-step escalating load sweep (25 % to 200 %), plots the scaling curve in the HUD `.bmp`, and exports every step in `--json`.

## [0.7.0] - 2026-12-31

A baseline saved with 0.6.0 does not have the new probes: save a new one to watch them (or pass `--allow-diff` for an indicative comparison).

### Added
- `memgov exam` has three more probes for DirectX 12:
  - `record12`: whether what long lists took comes back once the game lets go of them and of their allocators.
  - `indirect12`: how much finished lists hold when the GPU decides how many draws there are.
  - `pipelines12`: graphics pipelines with input layouts made and let go over three laps.
- `memgov exam` execution modes (`--mode deterministic|quick|daily|precise`), area filters (`--group limits|memory|leaks|correctness`), `--dx 11|12`, `--allow-diff` for indicative baseline comparison across minor updates, and automatic temporary `WINEPREFIX` + global measurement lock.
- `memgov clean`: dry-run by default; with `--yes`, removes orphan `doctor` caches, stale temporary Wine prefixes and (with `--screenshots`) discarded PNGs without touching `.json` reports.
- `memgov observe`: end-of-session macOS `footprint` memory breakdown (`memory_breakdown`: `own_mb`, `graphics_mb`, `other_mb`, `total_mb`), saved raw time series (`.raw.json.gz`), and non-swap stutter classification (`cause`: `swap`, `disk`, `cpu`, `waiting`).
- `memgov compare --before ... --after ...` and `memgov auto --root-b/--target-b` for A vs B build/layer comparison (using `footprint` `own_mb` when available), plus `sidescreen attach --name` support with PID fallback.
- `memgov live`: local zero-dependency web dashboard (HTTP + SSE) to inspect saved reports, RAM timelines, memory breakdowns and A vs B comparisons without affecting Wine or the GPU.
- `demos.exe` (`demos32.exe`, `demosarm64.exe`): unified catalog of 18 interactive visual demos with integrated 5×7 bitmap HUD baked into `.bmp`, keyboard knobs (`+/-`, `Space`, `W`, `R`, `S`), and JSON metrics output.
- `memgov mcp`: `exam` now accepts `mode`, `group`, `dx`, `size_mb`, `seed`, `timeout`, and `allow_diff`; `compare` supports `before`/`after`; added read-only `exam_compare` tool.
- `probes/gallery.py lists|indirect`: the same two in a window, along time.
- `probes/check_exam.py` has 8 more planted cases, 58 in all.

## [0.6.0] - 2026-12-29

Six more probes, ARM64 programs, and a measurement that survives what fails midway. Python 3.12 or newer is needed. A baseline saved with 0.5.0 is refused: save a new one.

### Added
- `memgov exam` has two more probes for DirectX 12, about limits of Metal that a game meets as a wrong picture or a false "out of memory":
  - `samplers12`: 2048 different samplers at once, the most Direct3D 12 allows, and whether each one reads the right place.
  - `timestamps12`: 40 query heaps for GPU times at once, as Unreal Engine 5 asks for, and whether a refusal is really about memory.
- Four more probes look for memory that stays behind little by little, after three equal laps:
  - `cycles11`, `cycles12`: 1200 rounds of small textures, buffers, queries, views, lists and fences.
  - `shaders11`, `shaders12`: 600 and 300 different shaders. The report also says how much the layer wrote to disk.
- `mem_reset` writes again on the memory it gave up and checks that macOS counts it. It also checks that read-only pages stay that way.
- `budget` also reads the shared memory the layer announces. Its own plus the shared, above the RAM of the Mac, is `improvable`.
- ARM64 programs of Windows: `memgov exam --arch aarch64`, and `memgov observe` gives an ARM64 game its own `dxgi.dll`. Before, it got the one for x86_64. Tried with FineWine.
- The reports of `observe` have the exact peak of the game (`exact_peak_mb`), the most the GPU used at once (`wired_peak_mb`), what the whole Mac had to unpack (`mac_decompressed_mb`) and the graphics memory limit, if someone set one.
- `gallery.exe`: see in a window the limits of `samplers12` and `timestamps12`, and what a layer answers about lent textures, one tile per thing asked for.
- `probes/gallery.py levels|shaders|leaks`: the same for memory. It runs a probe of the exam and draws, as it goes, what macOS counts for it.
- `memgov auto --in-place` leaves the window of the game where it is, so it also works while the Mac is locked.
- `probes/check_exam.py` has 22 more planted cases, 50 in all.
- The reports of `observe` have `silent_end_s`: how long the game stayed open without showing a frame at the end. A frozen game gave "0 stutters" and looked healthy; above 5 s the summary says it.

### Changed
- `memgov exam` ends with 4 when memgov itself fails. It ended with 1, which means that the layer breaks a promise or got worse.
- `memgov auto` leaves out a session that was not measured or whose game closed early, and says why. One of those made the comparison of the whole series fail at the end.
- **Python 3.12 or newer is needed.** It was 3.9, the one in Apple's command line tools, which stopped getting security fixes in October 2025. With an older one, memgov now says so and ends with 2.

### Fixed
- Closing the window of the terminal while measuring left the game open and memgov's `dxgi.dll` next to it. It now cleans up as with Ctrl+C. With `nohup` it goes on measuring.
- A report folder that cannot be written is refused before measuring, not after, when the whole measurement was lost. The same for the baseline of `examples/check-layer.sh`, which besides ended with 1, as if the layer had got worse.
- `--timeout` of `memgov exam` counts the seconds without progress, not the whole repetition. A slow layer that went on working was cut off as `inconclusive`: `shaders12` in 32 bits, 3 of 3 times on FineWine.
- `memgov exam` loses only one repetition, not all of them, if the disk fills up.
- `memgov observe` ignored the `WINEDLLOVERRIDES` of the card, so it could measure with other libraries than the ones the card asks for.
- `memgov observe --launch` works with a command that stays open while the game runs, such as Steam itself. It was cut after a minute and the game was left open.
- `memgov observe` goes on until the game closes if the launcher of the layer ends before it.
- A game with accents in its name was not found with `LC_ALL=C`, or if the disk writes the accent another way: its memory was "not measured".
- A card that is not text, or a `--launch` command that fails, gives a message instead of a Python error.
- `memgov observe` no longer says `coincides` when the game read almost nothing from disk during a stutter. With the Mac out of RAM, 9 of 27 pauses with no relation to memory got that label because of 4 to 36 KB. Below 1 KB per ms of stutter it now says `inconclusive`.
- `examples/check-layer.sh` no longer saves a baseline with an inconclusive probe, which later runs could never compare. It says which one and ends with 3.
- `memgov exam` erases what the layer kept on disk for each of its programs. Every repetition left a folder with its name in the cache of the user, never used again. Folders from earlier versions stay in `$(getconf DARWIN_USER_CACHE_DIR)`, in one folder per layer, and are called `memgov_tmp*.exe`: they can be deleted.

## [0.5.0] - 2026-12-27

32-bit programs can be measured, and a Mac that does not answer is no longer taken for a result. A baseline saved with 0.4.1 is refused: save a new one.

### Added
- 32-bit games and layers: `memgov exam --arch i386` examines the 32-bit part of a layer, and `memgov observe` measures a 32-bit game, whose memory it called "not measured". Tried with FineWine.
- `memgov doctor --game <exe>` says whether a memgov that was killed left its `dxgi.dll` or `memgov.ini` next to a game. `observe` says it too, instead of "the game already has dxgi.dll". A `dxgi.dll` of anyone else is not reported, and nothing is deleted.
- [A JSON Schema of the layer card](docs/guides/layer-card.v1.schema.json), so that other tools can read the same file.

### Changed
- `make` also builds the 32-bit programs, with the `i686-w64-mingw32` compiler that llvm-mingw brings. If your compiler has another name, set `CXX32`.

### Fixed
- When macOS does not answer (`ps`, memory or swap), memgov asks again and then says so. It took the silence for "no processes": `observe` could end a session as if the game had closed, and `exam` could say that the probe closed by itself. A failed reading now ends as `inconclusive`, never as a fault of the layer.
- Outside a Mac, `exam` and `observe` say they need one instead of ending in a traceback.

## [0.4.1] - 2026-12-27

The exam is more reliable. A baseline saved with 0.4.0 is refused: save a new one.

### Added
- `probes/check_exam.py`: checks the exam itself on a real layer, with 28 planted cases: faults it must notice, and odd but healthy layers it must not blame.

### Fixed
- `memgov exam` opens its programs one at a time. Opening three at once sometimes hung the Wine of FineWine, and those probes ended as `inconclusive`.
- `memgov exam` no longer blames a layer that answers "yes, it was lost" with a value other than 1, which Windows allows. No layer tested does it.
- The change of level probes say `inconclusive` when the memory use never settled before starting, instead of `improvable`.
- A card that cannot be launched no longer leaves the other probes waiting forever.

## [0.4.0] - 2026-12-27

First public version.

### Added
- `memgov exam`: examines a translation layer with nine probes and no game. With `--baseline`, it fails only when the layer gets worse than a saved report.
- `memgov observe`: whether the stutters of a game coincide with swap, and how much graphics memory it creates and destroys.
- `memgov release` and `memgov compare`: whether a game releases memory while it is played, and whether it uses less when told there is less.
- `memgov auto`: plays a recorded route by itself. It needs `sidescreen`, which is not published yet.
- `memgov doctor`: says whether this Mac is ready to measure, and tries to open a program with the layer.
- `memgov mcp`: an AI agent can use memgov, with a Wine prefix of its own for each measurement.
- Cards for Mullion, FineWine and three setups of CrossOver, and [how to write another](docs/guides/use-in-your-project.md#1-describe-your-layer).
- `examples/check-layer.sh`: the whole round of a baseline, for scripts.
- Practice programs whose numbers are known, to check memgov itself.
- A zip with the Windows programs compiled, their checksums and their licenses. The same code and compiler give the same files.
- Messages in English, or in Spanish with `MEMGOV_LANG=es`. Reports are always in English.
