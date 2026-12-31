# Contributing

1. For a large change, open an issue first and tell the idea.
2. Compile with `make CXX=<llvm-mingw clang++>` and run `make test`. Python 3.12 with no packages must keep working.
3. A bug starts with the test that shows it. A new rule needs a healthy case that must not raise an alarm.
4. After touching `wrapper/`, run `known_frames.exe` (600 frames) and `known_memory.exe` (193 MB created, 144 destroyed) in a real layer, each with `d3d11` and `d3d12`.
5. After touching `probes/exam.cpp`, `memgov/exam.py` or `memgov/verdict.py`, run `probes/check_exam.py` in a real layer: every case as expected (58 planted cases when the layer supports DirectX 12).
6. Write messages in English with `t()` or `tr()` and add the Spanish one to `memgov/es.py`; a test finds the ones that are missing.
7. Small commits with [Conventional Commits](https://www.conventionalcommits.org/) messages. If behaviour changes, update the guides, the diagrams and the [CHANGELOG](CHANGELOG.md).
8. The comments in the code are in Spanish; yours can be in English.

## Add a layer

Write its card ([how](docs/guides/use-in-your-project.md#1-describe-your-layer)), examine it with `--mode precise` (5 runs, the old default) in a temporary Wine prefix, and check it with the [practice programs](docs/guides/use-in-your-project.md#5-practice-programs). Check first that its licence allows running tests and publishing results.

## What is not accepted

- Accusing a layer without the Microsoft page that promises the behaviour.
- Results without the command, the version and the number of repetitions.
- Anything meant for games with anti-cheat, or that opens up closed layers.
