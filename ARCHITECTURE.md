# Architecture

**Reader:** whoever changes the code. [Back](README.md)

Input → transformation → output: a layer and a program → what it did, and what macOS saw meanwhile → a verdict with its reason.

![How the pieces talk](docs/guides/img/how-it-works.svg)

## Pieces

| Piece | Does | Does not |
|---|---|---|
| `probes/exam.cpp` | asks for memory, fills it, lets it go; writes each step | decide whether that is right |
| `probes/planted.cpp` | the same exam with a planted fault between it and the layer, for `probes/check_exam.py` | judge a layer |
| `probes/gallery.cpp` | shows in a window what some probes count, with their same code | give a verdict |
| `probes/gallery.py` | runs a memory probe of the exam and hands each reading to that window | touch the program it measures |
| `probes/common.hpp`, `probes/demos.cpp` | 18 interactive demos in one executable, with an HUD inside the `.bmp`, keys, `--sweep` and `--json` | give a verdict |
| `probes/` (the rest) | programs with known numbers, to test memgov itself | measure |
| `…32.exe`, `dxgi32.dll` | the same programs built for 32-bit games | have code of their own |
| `wrapper/dxgi.cpp` | sits between game and layer; notes frames and pieces | change an answer, except the simulated limit |
| `memgov/macos.py` | reads memory, swap and pressure from macOS | enter the process |
| `memgov/exam.py`, `observe.py` | launch, time, stop, clean up, write the report; modes, groups, bounded pressure, locks and live events | judge |
| `memgov/verdict.py`, `judge.py`, `release.py`, `compare.py` | data → verdict; A vs B comparisons when reports have `before`/`after` or `base`/`limited` | launch anything |
| `memgov/doctor.py` | says what is missing before measuring | install or change anything |
| `memgov/live.py` | local HTTP + SSE dashboard for saved and live reports, timelines and A vs B comparisons | touch Wine, the layer or the GPU |
| `memgov/clean.py` | finds orphan caches, stale temporary Wine prefixes and, on request, discarded PNGs | touch `.json` reports |
| `memgov/profile.py`, `trace.py` | read cards and traces, refuse what is malformed | guess |
| `memgov/auto.py` | plays a route and compares, including two builds or layers with `--root-b`/`--target-b` | judge |
| `memgov/mcp.py` | hands the same commands to an AI agent | measure or judge |
| `memgov/session.py` | runs one command in a temporary Wine prefix, and cleans up | outlive whoever opened it |
| `memgov/text.py`, `es.py` | show messages in English or Spanish | change what a report says |
| `layers/`, `routes/` | data: one file per layer or game | contain code |

## How a probe and the runner agree

The probe writes one JSON line per step to `out.jsonl` in a temporary folder and waits for a file `go1`, `go2`… before going on. So nothing is measured at the wrong moment. It keeps drawing while it waits: some layers only release memory when new work arrives.

## Decisions the code does not show

| Decision | Why |
|---|---|
| Memory is read from outside | a layer cannot approve itself |
| "Could be better" is not "breaks a promise" | keeping memory is legal; accusing needs a Microsoft page |
| Malformed or missing data ends inconclusive | a failure of memgov must never look like a failure of the layer |
| Changing level is its own probe, at a game's pace and at four moments of a second | loading at full speed also piles up upload memory, and a layer that releases on a one-second timer could pass by luck |
| Destroyed memory is followed for up to 120 s | some layers give it back over a minute; reading for 5 s would accuse them falsely |
| The wrapper patches function tables instead of wrapping objects | layers expect their own objects back |
| The wrapper writes from another thread | writing inside a frame would cause the stutters being investigated |
| The exam runs without the wrapper | to measure the layer alone |
| `session.py` measures while its input stays open | an agent can be killed at any moment; the pipe closes by itself and the cleanup still happens |
| Baselines are refused across Macs or versions | the numbers would not be comparable |
| `daily` stops a probe as soon as its repetitions disagree | more runs cannot make a verdict unanimous; `precise` keeps 5 runs for deciding |
| Under pressure is opt-in and bounded to 1/4 of RAM (max 2 GB) | testing reserve release needs pressure, but filling RAM without permission or control would be unsafe; the report marks `under_pressure` |
| `footprint` is read once at the end, after frames stop | reading it during play can pause frames for 40–280 ms; the breakdown must not change what is measured |
| Live events only carry counters macOS already gave | the dashboard runs outside Wine and must not add GPU work or change timings |
| `clean` is a dry run unless `--yes`, and never deletes `.json` | removing data is irreversible; reports are the result and caches are only disposable leftovers |
| Demos draw their HUD inside the `.bmp` with a 5×7 bitmap font | a saved picture must explain itself with no external libraries or files; demos are for looking, not judging |
