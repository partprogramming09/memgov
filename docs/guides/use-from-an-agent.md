# Use memgov from an AI agent

**Reader:** whoever wants an agent to measure a layer or a game for them. [Back](../../README.md) · Next: [use it in your project](use-in-your-project.md)

## In short

`memgov mcp` is a local [MCP](https://modelcontextprotocol.io) server: the agent gets memgov's commands as tools, with an explanation of each verdict. It runs on your Mac, opens no port and sends nothing anywhere. Your agent does read the answers, which include paths of your Mac.

## Connect it

Add this to the MCP settings of your agent, with the folder where you unzipped memgov:

```json
{
  "mcpServers": {
    "memgov": {
      "command": "python3",
      "args": ["-m", "memgov", "mcp"],
      "env": {"PYTHONPATH": "/path/to/memgov"}
    }
  }
}
```

If the agent says that memgov did not start, its `python3` may be the old one of Apple: write the full path of a Python 3.12 or newer in `command`, such as `/opt/homebrew/bin/python3`.

The agent starts it and closes it. If you installed memgov, `"command": "memgov", "args": ["mcp"]` is enough.

The layer must have `bin/wine` and `bin/wineserver` in its folder, because each measurement creates its own Wine prefix. For any other layer, use the [command line](use-in-your-project.md).

Then ask in your own words, and say where the layer is installed: *"Is this Mac ready to measure the layer in /path/to/build? If so, examine it and tell me what it breaks."*

## What the agent can do

| Tool | Does | Takes |
|---|---|---|
| `layers` | lists the cards memgov brings | nothing |
| `doctor` | says whether the Mac is ready, and what is missing | about 20 s |
| `exam` | examines a layer without a game. Accepts `mode` (`deterministic`, `quick`, `daily`, `precise`, `stress`), `group`, `dx`, `runs`, `probes`, `size_mb`, `seed`, `timeout`, `baseline`, `allow_diff` and `under_pressure`. With `baseline`, tells only whether it got worse | about 1–16 minutes depending on mode, or less with a single probe |
| `observe` | opens a game and measures it while you play. `seconds`, `limit_mb`, optional `prefix`; each run creates its own temporary prefix unless `prefix` is given | what you say |
| `job` | says how a measurement is going, gives its result or cancels it | up to 50 s |
| `release` | reads reports of `observe`: does the game release memory while played? | nothing |
| `compare` | reads reports of `observe`: `base` vs `limited`, or `before` vs `after` | nothing |
| `exam_compare` | compares two saved `exam` reports (`baseline`, `current`, optional `allow_diff`) without running any probe | nothing |

Measurements run in the background, one at a time, because two at once would spoil each other. Diagnostics and visual checks (`memgov live`, `demos.exe`) are not MCP tools: run them from the [command line](use-in-your-project.md). The words and the reports are the same as in the command line.

## What it touches

| Thing | What happens |
|---|---|
| Your Wine prefixes | not used. Each measurement creates a temporary one and deletes it, even if the agent is closed halfway |
| `prefix`, in `observe` | the exception: a game installed in a prefix of yours runs there, as when you open it |
| The folder of the game | `observe` puts a `dxgi.dll` there and removes it at the end |
| Reports | they stay in memgov's `results/`, or in the folder given in `out` |

**Keep your agent asking before `doctor`, `exam` and `observe`.** They open programs: the layer in `root`, the command in the card and, in `observe`, any `.exe` it is told to. **Never use `observe` with games that have anti-cheat:** it can cost you the account.

## What to distrust

An agent can choose the wrong probe or say more than the result does. Ask it for the path of the report, and check there which probes ran. With fewer than 3 runs, any verdict is only a hint.
