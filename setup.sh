#!/bin/bash
set -euo pipefail

PROJ_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$PROJ_DIR/.venv/bin/python"
SETTINGS="$HOME/.claude/settings.json"

echo "┌─ claude-sonify setup"
echo "│  project: $PROJ_DIR"
echo "│"

# portaudio (macOS)
if command -v brew &>/dev/null; then
    if ! brew list portaudio &>/dev/null; then
        echo "│  Installing portaudio..."
        brew install portaudio
    else
        echo "│  portaudio ✓"
    fi
else
    echo "│  ⚠ brew not found — install portaudio manually if sounddevice fails"
fi

# venv
if [ ! -d "$PROJ_DIR/.venv" ]; then
    echo "│  Creating venv..."
    python3 -m venv "$PROJ_DIR/.venv"
else
    echo "│  .venv ✓"
fi

source "$PROJ_DIR/.venv/bin/activate"

echo "│  Installing dependencies..."
pip install -q -r "$PROJ_DIR/requirements.txt"

# Wire Claude Code hooks
echo "│  Configuring Claude Code hooks..."
mkdir -p "$HOME/.claude"

"$PYTHON" - <<PYEOF
import json, sys
from pathlib import Path

settings_path = Path("$SETTINGS")
proj = "$PROJ_DIR"
python = "$PYTHON"

settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
settings.setdefault("hooks", {})

def hook(phase):
    return {"type": "command", "command": f"{python} {proj}/hook.py {phase}"}

for event, phase in [("PreToolUse", "pre"), ("PostToolUse", "post"),
                     ("Stop", "stop"), ("SubagentStop", "subagent_stop")]:
    cmd = hook(phase)["command"]
    existing = settings["hooks"].get(event, [])
    # Remove any stale claude-sonify entries, then re-add
    cleaned = [e for e in existing if "hook.py" not in str(e)]
    cleaned.append({"hooks": [hook(phase)]})
    settings["hooks"][event] = cleaned

settings_path.write_text(json.dumps(settings, indent=2))
print("  hooks registered in", settings_path)
PYEOF

# API key check
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    echo "│"
    echo "│  ⚠ ANTHROPIC_API_KEY not set."
    echo "│  Add to ~/.zshrc:  export ANTHROPIC_API_KEY='sk-ant-...'"
fi

echo "│"
echo "│  Done. Start Claude Code and you'll hear it work."
echo "└─"
