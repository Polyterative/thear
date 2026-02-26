#!/bin/bash
set -euo pipefail

echo "┌─ claude-sonify setup"
echo "│"

if ! brew list portaudio &>/dev/null; then
    echo "│  Installing portaudio..."
    brew install portaudio
else
    echo "│  portaudio ✓"
fi

if [ ! -d ".venv" ]; then
    echo "│  Creating venv..."
    python3 -m venv .venv
else
    echo "│  .venv ✓"
fi

source .venv/bin/activate

echo "│  Installing dependencies..."
pip install -q -r requirements.txt

if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    echo "│"
    echo "│  ⚠ ANTHROPIC_API_KEY not set."
    echo "│  Add to ~/.zshrc:"
    echo "│    export ANTHROPIC_API_KEY='sk-ant-...'"
fi

echo "│"
echo "│  Ready. Run:"
echo "│    source .venv/bin/activate"
echo "│    python claude_sonify.py"
echo "└─"
