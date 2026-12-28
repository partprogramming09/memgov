# Report format

**Reader:** whoever reads memgov's reports from another program. [Back](../../README.md) · Previous: [use it in your project](use-in-your-project.md)

## In short

Each measurement leaves one JSON file. `v` is the version of the format: a change that breaks readers raises it. It is 2 now; in version 1 the words were in Spanish, and memgov refuses to compare those reports. Every word below is always in English, whatever language you read memgov in. Reports carry no user name and no folders, except what you write yourself in the card.

`null` always means *not measured*, never zero.

## Exam (`memgov exam`)

| Field | Meaning |
|---|---|
| `v`, `memgov` | version of the format and of memgov |
| `mac` | `macos`, `chip`, `ram_mb`, `battery` (true on battery), `swap_used_mb`, `pressure` (1 normal, 2 warning, 4 critical) when it started |
| `layer`, `graphics_version`, `wine_version` | from the card |
| `wine_reported` | the version Wine itself gave; `""` if it is not Wine, `null` if no probe finished or the answers differ |
| `arch` | kind of program that examined: `x86_64` or `i386` (32 bits); reports without it are `x86_64` |
| `size_mb`, `runs`, `seed` | options used |
| `interrupted` | someone stopped it: do not trust what is missing |
| `probes` | one entry per probe, below |

Probes: `mem_reset`, `offer_texture`, `offer_buffer`, `destroy11`, `destroy12`, `reload11`, `reload12`, `evict12`, `budget`. Each one has:

| Field | Meaning |
|---|---|
| `verdict`, `reason` | the verdict all repetitions agree on, and why |
| `answers` | who answered: `Wine` or `graphics` (the graphics part of the layer) |
| `repeat` | the exact command to repeat only this probe |
| `runs` | each repetition: its `verdict`, `reason` and `steps` |

| Verdict | Meaning |
|---|---|
| `passes` | does what the probe expects |
| `improvable` | legal, but the memory does not come back, or comes back late |
| `not implemented` | the layer says it does not have it |
| `breaks` | breaks something Microsoft documents |
| `inconclusive` | the exam failed or the repetitions disagree |

`steps` holds the raw data. `empty`, `filled` and `released` carry `mb`, the memory of the process at each reading; `released` also has `at_s`, the seconds since it let go. In `reload11` and `reload12`, `filled` has `peak_mb`, the most memory seen while the probe changed levels four times. `restless` means memory never settled. `hr` and `notice_hr` are the Windows result codes. `restored` counts the pieces: `count`, `answered`, `changed` and `damaged`. `budget` has `budget_mb`. `error` has `what` failed. `done` closes the probe and carries `wine`, the version Wine gave.

## Game (`memgov observe`)

| Field | Meaning |
|---|---|
| `v` | version of the format |
| `status`, `reason` | `measured`, `not measured`, `inconclusive` or `error`, and why when it is not `measured` |
| `layer`, `graphics_version`, `wine_version`, `game` | what was measured |
| `end`, `exit_code`, `timeout_s` | `exit`, `timeout`, `interrupted` or `not started` |
| `limit_mb`, `lowered_answers` | the memory the game was told, and how many times it saw it |
| `peak_mb`, `mb_every_10s` | memory of the game: highest, and one reading every 10 s, which can miss a short peak |
| `max_pressure`, `mac_swap_pages` | of the whole Mac, not only the game |
| `game_disk_mb` | read from disk by the game: files and swap together |

Only when the wrapper could be read:

| Field | Meaning |
|---|---|
| `frames`, `median_frame_ms` | frames shown and their usual time |
| `budget_queries` | times the game asked how much memory there is |
| `clean_end` | the last lines arrived |
| `swap_between_stutters` | share of calm readings that also had swap: the higher, the less a coincidence means |
| `stutters` | each with `at_s`, `ms` and `swap`: `coincides`, `does not coincide` or `inconclusive` |
| `graphics` | what the game created, below; `null` if the layer does not let it be counted |

| `graphics` | Meaning |
|---|---|
| `made`, `made_mb`, `destroyed`, `destroyed_mb` | pieces and MB the game asked for and let go |
| `live_peak_mb` | the most it had at once |
| `unknown_size` | pieces whose size is unknown: the MB fall short |
| `offered`, `reclaimed`, `evicted`, `made_resident` | pieces lent, asked back, set aside and brought back |
| `made_destroyed_mb_at_s` | `[second, MB made, MB destroyed]` about every 10 s: separates loading from playing |

## Read it from a script

```sh
jq -r '.probes | to_entries[] | "\(.key)\t\(.value.verdict)"' exam-report.json
jq '{peak: .peak_mb, with_swap: [.stutters[] | select(.swap == "coincides")] | length}' game-report.json
```

Use the exit codes and these files. The Python modules are internal and may change without raising `v`.
