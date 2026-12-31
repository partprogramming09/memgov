# Report format

**Reader:** whoever reads memgov's reports from another program. [Back](../../README.md) · Previous: [use it in your project](use-in-your-project.md)

## In short

Each measurement leaves one JSON file. `v` is the version of the format: a change that breaks readers raises it. It is 2 now; in version 1 the words were in Spanish, and memgov refuses to compare those reports. Every word below is always in English, whatever language you read memgov in. Reports carry no user name and no folders, except what you write yourself in the card.

`null` always means *not measured*, never zero.

## Exam (`memgov exam`)

| Field | Meaning |
|---|---|
| `v`, `memgov` | version of the format and of memgov |
| `mac` | `macos`, `chip`, `ram_mb`, `battery` (true on battery), `swap_used_mb`, `pressure` (1 normal, 2 warning, 4 critical) when it started, and `gpu_limit_mb`, a limit of graphics memory set by hand (0: the one macOS brings) |
| `layer`, `graphics_version`, `wine_version` | from the card |
| `wine_reported` | the version Wine itself gave; `""` if it is not Wine, `null` if no probe finished or the answers differ |
| `arch` | kind of program that examined: `x86_64`, `i386` (32 bits) or `aarch64` (ARM64); reports without it are `x86_64` |
| `size_mb`, `runs`, `seed` | options used |
| `interrupted` | someone stopped it: do not trust what is missing |
| `under_pressure` | `true` when run with `--under-pressure` or `--mode stress` (omitted otherwise) |
| `pressure_mb`, `pressure_before`, `pressure_peak` | MB held in background RAM pressure and macOS memory pressure level (`1` normal, `2` warning, `4` critical) at start and peak during `--under-pressure` / `--mode stress` (omitted otherwise) |
| `probes` | one entry per probe, below |

Probes: `mem_reset`, `offer_texture`, `offer_buffer`, `destroy11`, `destroy12`, `reload11`, `reload12`, `evict12`, `cycles11`, `cycles12`, `shaders11`, `shaders12`, `pipelines12`, `samplers12`, `timestamps12`, `record12`, `indirect12`, `budget`. Each one has:

| Field | Meaning |
|---|---|
| `verdict`, `reason` | the verdict all repetitions agree on, and why |
| `answers` | who answered: `Wine` or `graphics` (the graphics part of the layer) |
| `repeat` | the exact command to repeat only this probe |
| `runs` | each repetition: its `verdict`, `reason` and `steps` |

| Verdict | Meaning |
|---|---|
| `passes` | does what the probe expects |
| `improvable` | legal, but the memory does not come back, or comes back late, or the layer runs out before the Mac does |
| `not implemented` | the layer says it does not have it |
| `breaks` | breaks something Microsoft documents |
| `inconclusive` | the exam failed or the repetitions disagree |

`steps` holds the raw data. `empty`, `plain`, `filled` and `released` carry `mb`, the memory of the process at each reading; `released` also has `at_s`, the seconds since it let go. In `pipelines12`, `empty`, `plain` (carrying `count`, the number of live pipelines without an input layout), and `filled` (with the same count added with an input layout) measure live memory, followed by `lap1`–`lap3` after releasing and recreating batches. In `reload11` and `reload12`, `filled` has `peak_mb`, the most memory seen while the probe changed levels four times. In `mem_reset`, `rewritten` has the `mb` after writing everything again, and `unlocked`, 1 if read-only pages stopped being so. In `cycles*` and `shaders*`, `start`, `lap1`, `lap2` and `lap3` have `count`, how many were made and let go in each, the `mb` left, `peak_mb`, the most seen meanwhile (only `shaders*`), and `written_mb`, written to disk since the program started, which no verdict uses. `restless` means memory never settled. `hr` and `notice_hr` are the Windows result codes. `restored` counts the pieces: `count`, `answered`, `changed` and `damaged`. `budget` has `budget_mb`, `other_mb`, what it announces as shared memory (0 also when that call fails: see `other_hr`), `cookie`, and `told_at_once`, 1 if the notice came on registering; Microsoft promises neither of these last two. `samplers` has `count`, the samplers alive at once, `made`, the largest heap accepted, `wrong`, how many read the wrong place, and `few_wrong`, the same with an eighth of them. `heaps` has `count`, the query heaps asked for, `made`, `blank`, how many gave 0 as a GPU time. In both, `spare_hr` is the answer to 64 MB more after a refusal. `error` has `what` failed. `done` closes the probe and carries `wine`, the version Wine gave.

## Game (`memgov observe`)

| Field | Meaning |
|---|---|
| `v` | version of the format |
| `status`, `reason` | `measured`, `not measured`, `inconclusive` or `error`, and why when it is not `measured` |
| `layer`, `graphics_version`, `wine_version`, `game` | what was measured |
| `end`, `exit_code`, `timeout_s` | `exit`, `timeout`, `interrupted` or `not started` |
| `limit_mb`, `lowered_answers` | the memory the game was told, and how many times it saw it |
| `peak_mb`, `mb_every_10s` | memory of the game: highest, and one reading every 10 s, which can miss a short peak |
| `exact_peak_mb` | highest memory macOS itself noted for the game: no peak is missed, and loading counts too |
| `wired_peak_mb` | the most in use at once that cannot be compressed or swapped: in a game, almost all of it is what the GPU is using. Read every so often, so it can miss a peak. It is not a leak detector: it drops when the GPU rests |
| `memory_breakdown` | end-of-session snapshot from macOS `footprint` (`total_mb`, `own_mb`, `graphics_mb`, `other_mb`), taken once when measurement ends while the game process is still alive (timeout or interruption) so it never pauses the game; `null` if unavailable or if the game already exited on its own |
| `raw_readings` | basename of the companion `.raw.json.gz` file with `frames_ms` and `samples` saved next to the report, so rules can be re-run without playing again; `null` if not saved |
| `mac_decompressed_mb` | memory the whole Mac had to unpack during the session. A lot of it means the Mac was short of RAM even with no swap; it cannot be matched to one stutter |
| `mac_gpu_limit_mb` | limit of graphics memory set by hand; 0 is the one macOS brings |
| `max_pressure`, `mac_swap_pages` | of the whole Mac, not only the game |
| `game_disk_mb` | read from disk by the game: files and swap together |

Only when the wrapper could be read:

| Field | Meaning |
|---|---|
| `frames`, `median_frame_ms` | frames shown and their usual time |
| `budget_queries` | times the game asked how much memory there is |
| `clean_end` | the last lines arrived |
| `silent_end_s` | seconds the game stayed open after its last frame; `null` if its memory was never read. A frozen game shows no more stutters: a high number means frozen, loading, minimized or slow to close |
| `swap_between_stutters` | share of calm readings that also had swap: the higher, the less a coincidence means |
| `stutters` | each with `at_s`, `ms`, `swap` (`coincides`, `does not coincide` or `inconclusive`, which includes reading from disk less than 1 KB per ms of stutter: too little to explain it) and optional `cause` (`swap`, `disk`, `cpu` or `waiting`) |
| `graphics` | what the game created, below; `null` if the layer does not let it be counted |

| `graphics` | Meaning |
|---|---|
| `made`, `made_mb`, `destroyed`, `destroyed_mb` | pieces and MB the game asked for and let go |
| `live_peak_mb` | the most it had at once |
| `unknown_size` | pieces whose size is unknown: the MB fall short |
| `offered`, `reclaimed`, `evicted`, `made_resident` | pieces lent, asked back, set aside and brought back |
| `made_destroyed_mb_at_s` | `[second, MB made, MB destroyed]` about every 10 s: separates loading from playing |

## Demo (`demos.exe --json`)

The visual demos write a small JSON file when given `--json <file>`:

| Field | Meaning |
|---|---|
| `demo` | name of the demo that ran |
| `gpu` | adapter name reported by the layer |
| `budget_mb` | video memory budget reported for that adapter |
| `summary` | one-line result shown in the HUD |
| `metrics` | numbers for that run; with `--sweep`, one `step_<count>` entry per load step |

The [live dashboard](../../README.md#commands) lists these files next to exam and game reports.

## Read it from a script

```sh
jq -r '.probes | to_entries[] | "\(.key)\t\(.value.verdict)"' exam-report.json
jq '{peak: .peak_mb, with_swap: [.stutters[] | select(.swap == "coincides")] | length}' game-report.json
```

Use the exit codes and these files. The Python modules are internal and may change without raising `v`.
