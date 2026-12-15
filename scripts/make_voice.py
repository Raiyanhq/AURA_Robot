"""Record AURA's spoken lines with the Piper neural voice (runs on the Mac, not the robot).

  pip install piper-tts
  python scripts/make_voice.py path/to/en_US-hfc_female-medium.onnx

The voice model comes from huggingface.co/rhasspy/piper-voices and is not kept in this repo.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice, SynthesisConfig

OUT = Path(__file__).resolve().parents[1] / "aura" / "voice"
LINES = {
    "ready": "Hello. I am AURA, your hospital guide. All systems are ready.",
    "problem": "I am not ready yet. Please ask a member of staff to check me.",
    "hello": "Hello, and welcome. I am AURA. Please tap my screen to scan your check in code.",
    "scan": "Please hold your code in front of my camera, and line it up on my screen.",
    "scan_timeout": "No problem. Tap my screen whenever you are ready.",
    "checked_in": "Thank you. You are checked in. Please step aside, then follow me.",
    "moving": "Please follow me. Stay a few steps behind me.",
    "waiting": "Excuse me please. May I get through?",
    "thanks": "Thank you.",
    "looking": "Let me find another way. Please stay behind me.",
    "make_way": "I need a little more room. Could you please clear the way?",
    "next": "Thank you. Please follow me to your next stop.",
    "arrived": "We have arrived. Please take a seat. "
               "A member of our staff will be with you shortly.",
    "returning": "I am heading back to the front desk now. Take care.",
    "home": "I am back, and ready to help the next patient.",
    "stopped": "I have stopped.",
    "help": "I am sorry, I cannot get through. Please ask a member of staff for help.",
    "unknown_code": "Sorry, I do not recognise that code. Please check with the front desk.",
    "cannot_start": "Sorry, I cannot start yet. Please ask a member of staff.",
    "low_battery": "My battery is low. Please charge me before we go.",
}


def louder(samples, rate):
    """Make speech carry on a small speaker: cut bass it cannot play, lift clarity, compress."""
    spectrum = np.fft.rfft(samples)
    hz = np.fft.rfftfreq(len(samples), 1 / rate)
    gain = 1 / (1 + (260 / np.maximum(hz, 1)) ** 6)             # high-pass: bass wastes power
    gain *= 1 + 0.7 * np.exp(-((hz - 2800) / 1400) ** 2)        # presence
    out = np.fft.irfft(spectrum * gain, len(samples))
    window = int(rate * 0.02)
    level = np.sqrt(np.convolve(out ** 2, np.ones(window) / window, "same"))
    peak = np.percentile(level, 98)
    out *= (np.maximum(level, peak * 0.05) / peak) ** -0.45      # even out quiet and loud
    out /= np.percentile(np.abs(out), 99.3)
    out = np.tanh(1.3 * out)                                     # soft limit, no harsh clipping
    return 0.97 * out / np.abs(out).max()


def main(model):
    voice = PiperVoice.load(model)
    OUT.mkdir(exist_ok=True)
    lines = dict(LINES)
    for place in json.loads((OUT.parent / "places.json").read_text()):
        lines[f"stop_{place}"] = (f"We have arrived at point {place}. When you are ready, tap my screen, "
                                  "and I will take you to your next stop.")
    for patient, entry in json.loads((OUT.parent / "patients.json").read_text()).items():
        name, stops = entry["name"], entry["stops"].split("+")
        route = " and then ".join(f"point {stop}" for stop in stops)
        lines[f"welcome_{patient}"] = (f"Hello {name}, welcome. You are checked in. "
                                       f"Please step aside, then follow me to {route}.")
        lines[f"arrived_{patient}"] = (f"We have arrived, {name}. Please take a seat. "
                                       "A member of our staff will be with you shortly.")
    for key, text in lines.items():
        path = OUT / f"{key}.wav"
        with wave.open(str(path), "wb") as out:
            voice.synthesize_wav(text, out, syn_config=SynthesisConfig(length_scale=1.04))
        with wave.open(str(path), "rb") as recorded:
            rate = recorded.getframerate()
            samples = np.frombuffer(recorded.readframes(recorded.getnframes()), np.int16) / 32768
        pad = np.zeros(int(rate * 0.2))                          # USB speakers swallow the start
        loud = np.concatenate([pad, louder(samples.astype(float), rate), pad[: len(pad) // 2]])
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes((loud * 32767).astype(np.int16).tobytes())
        rms = 20 * np.log10(np.sqrt(np.mean(loud ** 2)))
        print(f"{key:13} {len(loud) / rate:4.1f} s  {rms:5.1f} dBFS")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
