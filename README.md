# memgov

## In short

On a Mac, the processor and the graphics share the same RAM. When it fills up, macOS writes part of it to disk (swap) and a game can stutter. Windows games run through a *translation layer* that should give memory back when the game lets go of it.

memgov measures, from outside the game, two things:

- **Does the layer give memory back, and does it tell the game the truth about it?** No game needed, a few minutes.
- **Do a game's stutters coincide with swap, and does the game release memory while you play?**

It works with any layer that runs a Windows `.exe` with Direct3D 11 or 12, open or closed, without changing it. It does not fix stutters, and it does not prove that swap caused one: it says whether they coincide.

You can run it yourself or ask an AI agent to do it: *"examine the layer in this folder and tell me what it breaks"* ([how](docs/guides/use-from-an-agent.md)).

**Status:** 0.7.1, an early version. The exam and the observer have run on five layers with test programs. 32-bit and ARM64 programs have been measured on one, FineWine. Only two real games have been measured. Messages are in English, or in Spanish with `MEMGOV_LANG=es`; the reports are always in English.

## How it works

![The runner launches a probe or a game inside the layer, reads its memory from macOS and writes a report](docs/guides/img/how-it-works.svg)

The probe runs inside the layer like a game would. Memory is read from macOS, so a layer cannot approve itself.

## Requirements

- A Mac with Apple Silicon and a translation layer already installed.
- Python 3.12 or newer, from [python.org](https://www.python.org/downloads/) or Homebrew. The one in Apple's command line tools is 3.9, which no longer gets security fixes, and does not work. No packages.
- Nothing to compile if you use the zip of a release. From the source code, or to change the Windows programs, you need [llvm-mingw](https://github.com/mstorsjo/llvm-mingw).

## Start in 3 steps

1. Unzip a release and open a terminal in its folder: the Windows programs are already in `build/`. From the source code, compile them first:

   ```sh
   make CXX=/path/to/llvm-mingw/bin/x86_64-w64-mingw32-clang++
   ```

2. Pick the card of your layer in `layers/`, or [write one](docs/guides/use-in-your-project.md#1-describe-your-layer). The versions in a card are those of the build we measured: put yours, because they go into the report.
3. Examine it, in a Wine prefix of its own. `doctor` checks first that everything is ready:

   ```sh
   export WINEPREFIX=$(mktemp -d)
   <where it is installed>/bin/wine wineboot -i
   <where it is installed>/bin/wineserver -w
   python3 -m memgov doctor --target layers/<layer>.json --root <where it is installed>
   python3 -m memgov exam --target layers/<layer>.json --root <where it is installed>
   ```

To run `memgov` from any folder: `python3 -m pip install -e .` inside a virtual environment. Keep the `-e`: the compiled programs stay in this folder's `build/`.

`shasum -a 256 -c build/SHA256SUMS` checks the programs of a release. They can also be made again: the same code and the same llvm-mingw, named in `build/COMPILER.txt`, give the same files.

## A first result

```text
  Destroyed textures (DX11)
      PASSES (answered by: graphics): it gave the memory back in 60 s
  Textures the game lends (DX11)
      BREAKS (answered by: graphics): it does not say whether the content was lost (16 of 16 without an answer)
```

Read it like this: when the game destroys textures, this layer gives the memory back, within a minute. When the game lends textures and asks for them back, the layer never says whether their content survived, which Windows promises to answer: it breaks a promise. `improvable` means legal, but no memory comes back.

## Commands

| Command | Answers | Needs a game |
|---|---|---|
| `memgov doctor` | Is this Mac ready to measure? What is missing? | no |
| `memgov exam` | Does the layer give memory back? With `--baseline`: did my change make it worse? | no |
| `memgov observe` | Do this game's stutters coincide with swap? How much memory does it create and destroy? | yes |
| `memgov compare` | Does the game use less memory when told there is less? | two reports or more |
| `memgov release` | Does the game release memory while playing, leaving loading out? | a report |
| `memgov auto` | The same as `compare`, playing a recorded route by itself | yes, and `sidescreen` |
| `memgov clean` | Removes leftover caches, temporary Wine prefixes and discarded screenshots. Dry run unless you add `--yes` | no |
| `memgov live` | Opens a local web dashboard to inspect reports, timelines and A vs B comparisons; add `--open` for the browser | no |
| `memgov mcp` | Lets an AI agent use the ones above, except `auto` | no |

For day-to-day work, `memgov exam` has execution modes: `deterministic` and `quick` for fast checks, `daily` (3 runs, stops early if repetitions disagree), `precise` (5 runs), and opt-in `stress` (1 run of memory-reserve probes under bounded RAM pressure). `--group` picks an area (`limits`, `memory`, `leaks`, `correctness`), `--dx 11|12` picks a Direct3D version, `--under-pressure` holds at most 1/4 of RAM (capped at 2 GB) while measuring, and `--live` on `exam` or `observe` streams readings to the dashboard as they happen.

`demos.exe` (also built as `demos32.exe` and `demosarm64.exe`) opens 18 visual demos with an HUD baked into the saved picture, keyboard knobs, `--sweep` scaling curves and `--json` output. `demos.exe --list` shows them; [use it in your project](docs/guides/use-in-your-project.md#5-practice-programs) explains each one.

`sidescreen` is a separate tool that presses the keys and looks at the screen. It is not published yet: without it, play the route by hand twice and use `memgov compare`.

Without installing, write `python3 -m memgov` instead of `memgov`. Each one explains its options with `--help`.

To measure a game, memgov puts a `dxgi.dll` next to it and removes it at the end. **Do not use it with games that have anti-cheat:** it can cost you the account.

## Documentation

| If you want to… | Read |
|---|---|
| use memgov in your layer, port or game | [Use it in your project](docs/guides/use-in-your-project.md) |
| let an AI agent measure for you | [Use it from an agent](docs/guides/use-from-an-agent.md) |
| read the reports from your own program | [Report format](docs/guides/report-format.md) |
| understand or change the code | [Architecture](ARCHITECTURE.md), [Contributing](CONTRIBUTING.md) |

## License

MIT; the full text is in [LICENSE](LICENSE). To report a vulnerability, follow [SECURITY.md](SECURITY.md).
