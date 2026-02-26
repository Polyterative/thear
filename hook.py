#!/usr/bin/env python3
"""
hook.py — Claude Code sonification hook.
Receives event JSON on stdin, plays a matching sound.

Called by ~/.claude/settings.json hooks:
    pre   → PreToolUse
    stop  → Stop
"""

import sys
import json
import numpy as np
import sounddevice as sd

SR = 44100


ATTACK_S  = 0.006  # 6ms linear attack
RELEASE_S = 0.012  # 12ms linear release


def _apply_envelope(w, fade_rate, power=1.0):
    """Exponential decay envelope with optional power curve shaping.
    power > 1 → slower initial decay, longer sustain
    power < 1 → faster initial decay
    """
    n = len(w)
    t = np.linspace(0, n / SR, n, endpoint=False)
    env = np.exp(-(t * fade_rate) ** power)
    attack_samples = int(SR * ATTACK_S)
    release_samples = int(SR * RELEASE_S)
    env[:attack_samples] *= np.linspace(0, 1, attack_samples)
    env[-release_samples:] *= np.linspace(1, 0, release_samples)
    return w * env


def gen(freq, dur, vol, wave="sine", fade_rate=12, power=1.0):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    if wave == "sine":
        w = np.sin(2 * np.pi * freq * t)
    elif wave == "triangle":
        w = 2 * np.abs(2 * (t * freq - np.floor(t * freq + 0.5))) - 1
    elif wave == "square":
        w = np.sign(np.sin(2 * np.pi * freq * t))
    else:
        w = np.sin(2 * np.pi * freq * t)
    return (_apply_envelope(w, fade_rate, power) * vol).astype(np.float32)


def chord(freqs, dur, vol, fade_rate=5, power=1.0):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    w = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    return (_apply_envelope(w, fade_rate, power) * vol).astype(np.float32)


# Tool → (freq, dur, vol, wave, fade_rate)
TOOL_MAP = {
    "Read":        (660,  0.04, 0.14, "sine",     22),
    "Glob":        (740,  0.03, 0.12, "sine",     24),
    "Grep":        (700,  0.03, 0.12, "triangle", 22),
    "Edit":        (880,  0.06, 0.20, "sine",     14),
    "Write":       (990,  0.06, 0.20, "sine",     14),
    "Bash":        (280,  0.07, 0.22, "sine",      9),
    "Task":        (1100, 0.10, 0.28, "sine",      7),
    "WebFetch":    (520,  0.08, 0.16, "sine",     11),
    "WebSearch":   (520,  0.08, 0.16, "sine",     11),
    "AskUserQuestion": (440, 0.12, 0.25, "sine",   6),
    "TodoWrite":   (330,  0.05, 0.12, "triangle", 18),
    "_default":    (440,  0.03, 0.10, "sine",     20),
}

STOP_CHORD         = [261.63, 329.63, 392.00]  # C major
SUBAGENT_STOP_CHORD = [392.00, 493.88, 587.33]  # G major


def main():
    phase = sys.argv[1] if len(sys.argv) > 1 else "pre"

    try:
        data = json.loads(sys.stdin.read())
    except Exception:
        data = {}

    if phase == "stop":
        samples = chord(STOP_CHORD, 2.0, 0.22, fade_rate=2.5, power=1.6)
    elif phase == "subagent_stop":
        samples = chord(SUBAGENT_STOP_CHORD, 1.2, 0.18, fade_rate=3.0, power=1.4)
    elif phase == "post":
        samples = gen(200, 0.03, 0.07, "sine", 35)
    else:
        tool_name = data.get("tool_name", "_default")
        params = TOOL_MAP.get(tool_name, TOOL_MAP["_default"])
        samples = gen(*params)

    sd.play(samples, SR)
    sd.wait()


if __name__ == "__main__":
    main()
