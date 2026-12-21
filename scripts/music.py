"""Власна музика студії — синтезується тут, без чужих треків і семплів.

Треки (sounds/music_<name>.wav, 48 кГц стерео, вирівняні до −14 LUFS):
  drama — драматичний акцент: удар литавр + тривожний мінорний акорд струнних, ~8 с (грає з початку на кожному шматку)
  happy — світлий мелодійний фон: електропіаніно C–Am–F–G, пед, бас, «флейта», 100 уд/хв, 38 с (зациклюється)
Запуск вручну: python3 scripts/music.py  (render.py сам створює треки, якщо їх немає)
"""
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SOUNDS

SR = 48000
MUSIC = {"drama": {"restart": True}, "happy": {"restart": False}}


def hz(note):
    """'C4' -> частота."""
    names = {"C": -9, "C#": -8, "D": -7, "Eb": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "Ab": -1, "A": 0, "Bb": 1, "B": 2}
    n, octave = note[:-1], int(note[-1])
    return 440.0 * 2 ** ((names[n] + 12 * (octave - 4)) / 12)


def env(n, a, d, s, r, total):
    """ADSR-обвідна довжиною total семплів."""
    out = np.full(total, s, dtype=np.float32)
    a, d, r = int(a * SR), int(d * SR), int(r * SR)
    out[:a] = np.linspace(0, 1, a, endpoint=False) if a else out[:a]
    out[a:a + d] = np.linspace(1, s, d, endpoint=False)[:max(0, min(d, total - a))]
    if r:
        out[-r:] *= np.linspace(1, 0, r)
    return out


def saw(f, t, detune=0.0):
    ph = (f * (1 + detune)) * t
    return 2 * (ph - np.floor(ph + 0.5))


def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):  # однополюсний фільтр (достатньо для «теплого» звуку)
        acc = (1 - a) * x[i] + a * acc
        y[i] = acc
    return y


def reverb(x, mix=0.25):
    y = x.copy()
    for delay, g in [(0.031, 0.5), (0.047, 0.42), (0.071, 0.35), (0.113, 0.28), (0.173, 0.2), (0.241, 0.14)]:
        k = int(delay * SR)
        y[k:] += g * x[:-k]
    return (1 - mix) * x + mix * y / 2


def place(track, x, at):
    i = int(at * SR)
    j = min(len(track), i + len(x))
    if j > i:
        track[i:j] += x[:j - i]


def make_drama(dur=8.0):
    np.random.seed(3)
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    # литаври: низький синус з падінням тону + шум удару
    for at, amp in [(0.0, 1.0), (1.6, 0.8), (3.2, 0.9)]:
        m = int(2.5 * SR)
        tt = np.arange(m) / SR
        f = 70 * np.exp(-tt * 1.2) + 45
        hit = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 2.2)
        hit += 0.3 * (np.random.rand(m) * 2 - 1) * np.exp(-tt * 30)
        place(out, (amp * hit).astype(np.float32), at)
    # струнні: до-мінор (C2 + C3 Eb3 G3 + B2 у другій половині — напруга), детюн-пила з тремоло
    pad = np.zeros(n, dtype=np.float32)
    for note, start, amp in [("C2", 0, 0.5), ("C3", 0, 0.35), ("Eb3", 0.05, 0.3), ("G3", 0.1, 0.28),
                             ("B2", 3.2, 0.22), ("Ab3", 3.2, 0.2)]:
        f = hz(note)
        voice = sum(saw(f, t, d) for d in (-0.004, 0.0, 0.005)) / 3
        e = env(n, 0.6, 0.4, 0.85, 2.5, n)
        e[: int(start * SR)] = 0
        pad += amp * voice * e
    pad *= 1 + 0.25 * np.sin(2 * np.pi * 5.5 * t)  # тремоло
    pad = lowpass(pad, 1400)
    out += 0.6 * pad
    out = reverb(out, 0.35)
    return out


def epiano(f, dur, vel=1.0):
    """М'яке електропіаніно (FM, як Rhodes без «дзвону»): тихий удар, тепле згасання."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    idx = 0.9 * vel * np.exp(-t * 3.0) + 0.15
    x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
    e = np.minimum(1, t / 0.008) * np.exp(-t * 1.3) * np.minimum(1, (dur - t) / 0.15)
    return (vel * x * e).astype(np.float32)


def flute(f, dur):
    """Ніжна мелодія: синус з легким вібрато і м'якою атакою."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.0 * t) * np.minimum(1, t / 0.4)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    x = np.sin(ph) + 0.12 * np.sin(2 * ph)
    e = np.minimum(1, t / 0.06) * np.minimum(1, (dur - t) / 0.12) * (0.85 + 0.15 * np.exp(-t * 2))
    return (x * e).astype(np.float32)


def make_happy(bars=16, bpm=100):
    """Світла мелодійна тема: електропіаніно C–Am–F–G, тихий пед, м'який бас, «флейта». Без ударних."""
    beat = 60 / bpm
    n = int(bars * 4 * beat * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    prog = [(("E3", "G3", "C4", "E4"), "C2"), (("E3", "A3", "C4", "E4"), "A1"),
            (("F3", "A3", "C4", "F4"), "F1"), (("D3", "G3", "B3", "D4"), "G1")]
    for bar in range(bars):
        chord, bass = prog[bar % 4]
        t0 = bar * 4 * beat
        for at, vel in [(0, 0.9), (1.5, 0.45), (3, 0.55)]:  # акорд: раз … і-два … чотири
            for k, note in enumerate(chord):
                place(out, 0.16 * epiano(hz(note), 2.2, vel), t0 + at * beat + k * 0.012)
        bt = np.arange(int(4 * beat * SR)) / SR  # бас: синус + октава, на весь такт
        fb = hz(bass)
        be = np.minimum(1, bt / 0.03) * np.exp(-bt * 0.5) * np.minimum(1, (4 * beat - bt) / 0.1)
        place(out, (0.32 * (np.sin(2 * np.pi * fb * bt) + 0.5 * np.sin(4 * np.pi * fb * bt)) * be).astype(np.float32), t0)
        pad = sum(np.sin(2 * np.pi * hz(x) * bt) for x in chord) / 4  # тихий пед під акордом
        pe = np.minimum(1, bt / 0.8) * np.minimum(1, (4 * beat - bt) / 0.6)
        place(out, (0.07 * pad * pe).astype(np.float32), t0)
    phrase_a = [[("E5", 2), ("D5", 1), ("C5", 1)], [("C5", 2), ("E5", 1), ("A4", 1)],
                [("A4", 1.5), ("C5", 0.5), ("F5", 2)], [("D5", 3)]]
    phrase_b = [[("E5", 1), ("G5", 1), ("E5", 1), ("C5", 1)], [("E5", 2), ("D5", 1), ("C5", 1)],
                [("A4", 1), ("C5", 1), ("D5", 1), ("C5", 1)], [("B4", 2), ("D5", 2)]]
    melody = phrase_a + phrase_b + phrase_a  # такти 4–15, перші 4 — вступ
    for i, notes in enumerate(melody):
        at = (4 + i) * 4 * beat
        for note, ln in notes:
            place(out, 0.2 * flute(hz(note), ln * beat * 0.95), at)
            at += ln * beat
    out = lowpass(out, 2800)
    return reverb(out, 0.3)


def save(x, name):
    os.makedirs(SOUNDS, exist_ok=True)
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.9
    st = np.stack([x, np.roll(x, int(0.012 * SR)) * 0.95], axis=1)  # трохи ширини стерео
    raw = (st * 32767).astype(np.int16).tobytes()
    out = os.path.join(SOUNDS, f"music_{name}.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5", "-ar", str(SR), out], input=raw, check=True)
    return out


def ensure_music():
    paths = {}
    for name, fn in [("drama", make_drama), ("happy", make_happy)]:
        p = os.path.join(SOUNDS, f"music_{name}.wav")
        if not os.path.exists(p):
            save(fn(), name)
        paths[name] = p
    return paths


if __name__ == "__main__":
    for name in MUSIC:
        p = os.path.join(SOUNDS, f"music_{name}.wav")
        if os.path.exists(p):
            os.remove(p)
    print(ensure_music())
