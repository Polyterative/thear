# thear

> Hear Claude Code work.

**thear** sonifies Claude Code's activity in real time using its hook system. Every file read, search, bash command, and tool call produces a distinct synthesized tone. When Claude finishes responding, you hear a resolving chord.

No UI. No dashboard. Just sound.

---

## Why

*thear* = thought + hear.

Screens give you Claude's output, but not its process. When you watch a tool call appear in a terminal, it's already over. Sound is different — it's physical, it's in time, it happens *while the machine works*.

The goal is to develop a bodily sense for what the AI is actually doing: the rhythm of a file search, the weight of a bash command, the resolution of a finished thought. Over time you stop reading the tool calls and start *feeling* the session.

This is a prototype. The next frontier would be sonifying Claude's raw reasoning stream — hearing the machine think token by token, not just act. That requires direct API streaming and is a separate project.

---

## How it works

Claude Code supports [hooks](https://docs.anthropic.com/en/docs/claude-code/hooks) — shell commands that fire on events like tool calls and session end. thear registers a Python script as a hook listener. On each event it generates and plays a short synthesized tone via `sounddevice` + `numpy`.

| Event | Hook | Sound |
|---|---|---|
| File read | `PreToolUse` → Read | High soft tick |
| File search | `PreToolUse` → Glob/Grep | Mid tick (triangle wave) |
| File edit | `PreToolUse` → Edit/Write | Chime (880–990 Hz) |
| Bash command | `PreToolUse` → Bash | Low thud |
| Spawn subagent | `PreToolUse` → Task | Prominent ping |
| Web fetch | `PreToolUse` → WebFetch/Search | Mid tone |
| Tool returns | `PostToolUse` | Soft low click |
| Response done | `Stop` | C major chord (2s bloom) |
| Subagent done | `SubagentStop` | G major chord |
| Notification | `Notification` | System ping |

---

## Requirements

- macOS (uses `sounddevice` + PortAudio; Linux should work with PulseAudio)
- Python 3.10+
- [Claude Code](https://claude.ai/code) installed
- Homebrew (for PortAudio on macOS)

---

## Install

### Option A — let Claude do it

Paste this into any Claude Code session:

```
Clone https://github.com/polyterative/thear into ~/thear, then run bash setup.sh from that directory. This will install dependencies and register the hooks in ~/.claude/settings.json. Confirm when done.
```

Claude will clone the repo, run setup, and confirm. No manual steps needed.

### Option B — manual

```bash
git clone https://github.com/polyterative/thear
cd thear
bash setup.sh
```

`setup.sh` will:
1. Install PortAudio via Homebrew
2. Create a `.venv` and install Python dependencies
3. Auto-register hooks in `~/.claude/settings.json`

Then just use Claude Code normally — you'll hear it.

---

## Customize

Edit `sounds.yaml` to tune frequencies, durations, volumes, and wave shapes for any event. Changes take effect immediately (no restart needed).

```yaml
tones:
  token:
    freq: 880
    duration: 0.018
    volume: 0.06
    wave: sine
    fade: exp
    fade_rate: 25
```

Wave types: `sine`, `triangle`, `square`, `noise`

---

## Uninstall

Remove the hook entries from `~/.claude/settings.json` (the four entries referencing `hook.py`), then delete the project folder.

---

## License

MIT
