# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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
