#!/usr/bin/env python3
"""
claude_sonify.py — Sonified Claude streaming client.
Hear Claude think, write, and call tools in real time.

Usage:
    python claude_sonify.py "your prompt here"
    python claude_sonify.py                      # interactive mode
    python claude_sonify.py --model claude-sonnet-4-20250514
    python claude_sonify.py --config sounds.yaml
"""

import sys
import argparse
import threading
import time
import numpy as np
import sounddevice as sd
import anthropic
import yaml
from pathlib import Path
from dataclasses import dataclass, field
from queue import Queue

# ──────────────────────────────────────────────────────────────
# Audio Engine
# ──────────────────────────────────────────────────────────────

SAMPLE_RATE = 44100


@dataclass
class ToneParams:
    freq: float = 440.0
    duration: float = 0.04
    volume: float = 0.3
    wave: str = "sine"
    fade: str = "exp"
    fade_rate: float = 8.0
    detune: float = 0.0


@dataclass
class ChordParams:
    freqs: list = field(default_factory=lambda: [261, 329, 392])
    duration: float = 0.3
    volume: float = 0.2
    fade: str = "exp"
    fade_rate: float = 5.0


class AudioEngine:
    """Non-blocking audio via persistent OutputStream + queue."""

    def __init__(self, sample_rate: int = SAMPLE_RATE):
        self.sr = sample_rate
        self._queue: Queue = Queue()
        self._buffer = np.array([], dtype=np.float32)
        self._lock = threading.Lock()
        self._stream = sd.OutputStream(
            samplerate=self.sr,
            channels=1,
            dtype="float32",
            callback=self._callback,
            blocksize=1024,
        )
        self._stream.start()

    def _callback(self, outdata, frames, time_info, status):
        with self._lock:
            while not self._queue.empty():
                chunk = self._queue.get_nowait()
                self._buffer = np.concatenate([self._buffer, chunk])

            if len(self._buffer) >= frames:
                outdata[:, 0] = self._buffer[:frames]
                self._buffer = self._buffer[frames:]
            else:
                outdata[:len(self._buffer), 0] = self._buffer
                outdata[len(self._buffer):, 0] = 0.0
                self._buffer = np.array([], dtype=np.float32)

    def _gen_wave(self, freq: float, duration: float, wave: str = "sine") -> np.ndarray:
        t = np.linspace(0, duration, int(self.sr * duration), endpoint=False)
        if wave == "sine":
            return np.sin(2 * np.pi * freq * t)
        elif wave == "triangle":
            return 2 * np.abs(2 * (t * freq - np.floor(t * freq + 0.5))) - 1
        elif wave == "square":
            return np.sign(np.sin(2 * np.pi * freq * t))
        elif wave == "noise":
            return np.random.uniform(-1, 1, len(t))
        return np.sin(2 * np.pi * freq * t)

    def _envelope(self, wave: np.ndarray, fade: str, rate: float) -> np.ndarray:
        t = np.linspace(0, len(wave) / self.sr, len(wave), endpoint=False)
        if fade == "exp":
            return wave * np.exp(-t * rate)
        elif fade == "linear":
            return wave * np.linspace(1, 0, len(wave))
        return wave

    def play_tone(self, p: ToneParams):
        freq = p.freq * (2 ** (p.detune / 1200)) if p.detune else p.freq
        w = self._gen_wave(freq, p.duration, p.wave)
        w = self._envelope(w, p.fade, p.fade_rate)
        self._queue.put((w * p.volume).astype(np.float32))

    def play_chord(self, p: ChordParams):
        n = int(self.sr * p.duration)
        t = np.linspace(0, p.duration, n, endpoint=False)
        w = sum(np.sin(2 * np.pi * f * t) for f in p.freqs) / len(p.freqs)
        w = self._envelope(w, p.fade, p.fade_rate)
        self._queue.put((w * p.volume).astype(np.float32))

    def stop(self):
        self._stream.stop()
        self._stream.close()


# ──────────────────────────────────────────────────────────────
# Sound Profile
# ──────────────────────────────────────────────────────────────

DEFAULT_TONES = {
    "message_start":       ToneParams(freq=80,   duration=0.3,   volume=0.15, wave="sine",     fade="exp",    fade_rate=3),
    "text_block_start":    ToneParams(freq=300,  duration=0.03,  volume=0.12, wave="sine",     fade="linear", fade_rate=8),
    "token":               ToneParams(freq=880,  duration=0.018, volume=0.06, wave="sine",     fade="exp",    fade_rate=25),
    "tool_use_start":      ToneParams(freq=2000, duration=0.08,  volume=0.35, wave="sine",     fade="exp",    fade_rate=12),
    "tool_json_delta":     ToneParams(freq=200,  duration=0.012, volume=0.08, wave="triangle", fade="exp",    fade_rate=30),
    "thinking_start":      ToneParams(freq=60,   duration=0.5,   volume=0.08, wave="sine",     fade="exp",    fade_rate=2),
    "thinking_delta":      ToneParams(freq=55,   duration=0.025, volume=0.04, wave="sine",     fade="linear", fade_rate=8),
    "content_block_stop":  ToneParams(freq=400,  duration=0.05,  volume=0.06, wave="sine",     fade="exp",    fade_rate=15),
    "error":               ToneParams(freq=150,  duration=0.3,   volume=0.4,  wave="square",   fade="exp",    fade_rate=5),
}

DEFAULT_CHORDS = {
    "message_stop": ChordParams(freqs=[261.63, 329.63, 392.00], duration=0.4, volume=0.18),
}


def load_profile(path: str | None = None) -> tuple[dict, dict]:
    tones = dict(DEFAULT_TONES)
    chords = dict(DEFAULT_CHORDS)
    if path and Path(path).exists():
        with open(path) as f:
            cfg = yaml.safe_load(f)
        for k, v in cfg.get("tones", {}).items():
            tones[k] = ToneParams(**v)
        for k, v in cfg.get("chords", {}).items():
            chords[k] = ChordParams(**v)
    return tones, chords


# ──────────────────────────────────────────────────────────────
# Event Router
# ──────────────────────────────────────────────────────────────

class SonifiedStream:

    def __init__(self, engine: AudioEngine, tones: dict, chords: dict, verbose: bool = False):
        self.engine = engine
        self.tones = tones
        self.chords = chords
        self.verbose = verbose
        self.token_count = 0
        self.tool_count = 0
        self._thinking = False

    def _t(self, key: str):
        if key in self.tones:
            self.engine.play_tone(self.tones[key])

    def _c(self, key: str):
        if key in self.chords:
            self.engine.play_chord(self.chords[key])

    def _log(self, msg: str):
        print(f"\n\033[90m⊡ {msg}\033[0m", file=sys.stderr)

    def route(self, event):
        et = event.type

        if et == "message_start":
            self._t("message_start")
            if self.verbose:
                self._log("MSG_START")

        elif et == "content_block_start":
            cbt = event.content_block.type
            if cbt == "text":
                self._t("text_block_start")
            elif cbt == "tool_use":
                self.tool_count += 1
                self._t("tool_use_start")
                name = getattr(event.content_block, "name", "?")
                self._log(f"TOOL → {name}")
            elif cbt == "thinking":
                self._thinking = True
                self._t("thinking_start")
                if self.verbose:
                    self._log("THINKING")

        elif et == "content_block_delta":
            dt = event.delta.type
            if dt == "text_delta":
                self.token_count += 1
                self._t("token")
                sys.stdout.write(event.delta.text)
                sys.stdout.flush()
            elif dt == "input_json_delta":
                self._t("tool_json_delta")
                if self.verbose:
                    self._log(f"JSON: {event.delta.partial_json[:40]}")
            elif dt == "thinking_delta":
                self._t("thinking_delta")

        elif et == "content_block_stop":
            self._t("content_block_stop")
            self._thinking = False

        elif et == "message_delta":
            if self.verbose:
                sr = getattr(event.delta, "stop_reason", None)
                self._log(f"DELTA stop={sr}")

        elif et == "message_stop":
            self._c("message_stop")
            print()
            self._log(f"DONE — {self.token_count} tokens, {self.tool_count} tools")

        elif et == "error":
            self._t("error")
            self._log(f"ERROR: {event}")


# ──────────────────────────────────────────────────────────────
# System Prompt
# ──────────────────────────────────────────────────────────────

def load_system_prompt() -> str:
    p = Path(__file__).parent / "SYSTEM_PROMPT.md"
    return p.read_text().strip() if p.exists() else ""


# ──────────────────────────────────────────────────────────────
# Run modes
# ──────────────────────────────────────────────────────────────

def run_once(prompt: str, model: str, config: str | None, verbose: bool):
    engine = AudioEngine()
    tones, chords = load_profile(config)
    router = SonifiedStream(engine, tones, chords, verbose)
    client = anthropic.Anthropic()
    system = load_system_prompt()

    kw = dict(model=model, max_tokens=4096, messages=[{"role": "user", "content": prompt}])
    if system:
        kw["system"] = system

    try:
        with client.messages.stream(**kw) as stream:
            for event in stream:
                router.route(event)
    except anthropic.APIError as e:
        router._t("error")
        print(f"\n\033[91mAPI Error: {e}\033[0m", file=sys.stderr)
    except KeyboardInterrupt:
        print("\n\033[90m⊡ Interrupted\033[0m", file=sys.stderr)
    finally:
        time.sleep(0.5)
        engine.stop()


def run_interactive(model: str, config: str | None, verbose: bool):
    engine = AudioEngine()
    tones, chords = load_profile(config)
    client = anthropic.Anthropic()
    system = load_system_prompt()
    messages = []

    print("\033[90m┌─ claude-sonify interactive")
    print(f"│  model: {model}")
    print(f"│  config: {config or 'defaults'}")
    print("│  ctrl+c to exit")
    print("└─\033[0m")

    while True:
        try:
            prompt = input("\n\033[36m▸ \033[0m").strip()
            if not prompt:
                continue
            if prompt.lower() in ("exit", "quit", "q"):
                break

            messages.append({"role": "user", "content": prompt})
            router = SonifiedStream(engine, tones, chords, verbose)
            print()

            kw = dict(model=model, max_tokens=4096, messages=messages)
            if system:
                kw["system"] = system

            full = ""
            with client.messages.stream(**kw) as stream:
                for event in stream:
                    router.route(event)
                    if hasattr(event, "delta") and hasattr(event.delta, "text"):
                        full += event.delta.text

            messages.append({"role": "assistant", "content": full})
            time.sleep(0.3)

        except KeyboardInterrupt:
            print("\n\033[90m⊡ bye\033[0m")
            break
        except anthropic.APIError as e:
            print(f"\n\033[91mAPI Error: {e}\033[0m", file=sys.stderr)

    engine.stop()


# ──────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="Sonified Claude — hear the AI think.")
    ap.add_argument("prompt", nargs="?", default=None, help="Prompt (omit for interactive)")
    ap.add_argument("-m", "--model", default="claude-sonnet-4-20250514", help="Model ID")
    ap.add_argument("-c", "--config", default=None, help="Path to sounds.yaml")
    ap.add_argument("-v", "--verbose", action="store_true", help="Event debug logs")
    args = ap.parse_args()

    if args.prompt:
        run_once(args.prompt, args.model, args.config, args.verbose)
    else:
        run_interactive(args.model, args.config, args.verbose)


if __name__ == "__main__":
    main()
