#!/usr/bin/env python3
"""Optional Vosk ASR helper for final-MP4 dialogue verification.

This is an external helper (not imported by minimax_movies, which stays stdlib+PyYAML).
Run it with a Python environment that has `vosk` installed and a Vosk model directory:
    python tools/vosk_transcribe.py --model .cache/asr/vosk-model-small-en-us-0.15 clip.wav
Prints JSON: {"text": "...", "words": [{"word": "...", "start": s, "end": s, "conf": f}], "duration_seconds": d}
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import wave
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe a 16 kHz PCM WAV with Vosk")
    parser.add_argument("wav", help="input WAV file (16 kHz mono PCM recommended)")
    parser.add_argument("--model", required=True, help="Vosk model directory")
    args = parser.parse_args()
    wav_path = Path(args.wav)
    model_path = Path(args.model)
    if not wav_path.is_file() or not model_path.is_dir():
        print(f"missing wav or model: {wav_path} / {model_path}", file=sys.stderr)
        return 2
    try:
        import vosk
    except Exception as exc:  # pragma: no cover - environment-dependent
        print(f"vosk import failed: {exc}", file=sys.stderr)
        return 3
    grammar = None
    grammar_env = os.environ.get("MINIMAX_ASR_GRAMMAR")
    if grammar_env:
        try:
            phrases = json.loads(grammar_env)
            if not isinstance(phrases, list) or not phrases:
                raise ValueError("expected a non-empty JSON list of strings")
            normalized = []
            for phrase in phrases:
                if not isinstance(phrase, str):
                    raise ValueError("expected a non-empty JSON list of strings")
                words = " ".join(re.findall(r"[a-z0-9']+", phrase.lower()))
                if not words:
                    raise ValueError("expected a non-empty JSON list of strings")
                if words not in normalized:
                    normalized.append(words)
            grammar = json.dumps([*normalized, "[unk]"])
        except Exception as exc:
            print(f"invalid MINIMAX_ASR_GRAMMAR: {exc}", file=sys.stderr)
            return 2
    try:
        with wave.open(str(wav_path), "rb") as wf:
            rate = wf.getframerate()
            duration = wf.getnframes() / float(rate) if rate else 0.0
            model = vosk.Model(str(model_path))
            rec = (
                vosk.KaldiRecognizer(model, rate, grammar)
                if grammar
                else vosk.KaldiRecognizer(model, rate)
            )
            rec.SetWords(True)
            words = []
            text_parts = []
            while True:
                data = wf.readframes(4000)
                if not data:
                    break
                if rec.AcceptWaveform(data):
                    result = json.loads(rec.Result())
                    text_parts.append(result.get("text", ""))
                    words.extend(result.get("result", []))
            final = json.loads(rec.FinalResult())
            text_parts.append(final.get("text", ""))
            words.extend(final.get("result", []))
    except Exception as exc:  # pragma: no cover
        print(f"transcription failed: {exc}", file=sys.stderr)
        return 4
    text = re.sub(
        r"\s+",
        " ",
        " ".join(part.strip() for part in text_parts if part and part.strip())
        .replace("[unk]", " ")
        .strip(),
    ).strip()
    payload = {
        "text": text,
        "words": [
            {
                "word": str(w.get("word", "")),
                "start": round(float(w.get("start", 0.0)), 3),
                "end": round(float(w.get("end", 0.0)), 3),
                "conf": float(w.get("conf", 0.0)),
            }
            for w in words
            if str(w.get("word", "")) != "[unk]"
        ],
        "duration_seconds": round(duration, 3),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
