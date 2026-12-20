"""Chess studio. Original score, felt pieces, clocks and room response."""

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt, oaconvolve

ROOT = Path(__file__).resolve().parents[1] / "game/static/nex/audio"
SR = 44100
TAU = math.tau
rng = None


def seconds(duration):
    return np.arange(round(SR * duration), dtype=float) / SR


def freq(note):
    return 440 * 2 ** ((note - 69) / 12)


def filter_band(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos"), x)


def noise(t, lo, hi):
    x = filter_band(rng.standard_normal(t.size), lo, hi)
    return x / (np.std(x) + 1e-8)


def mix(out, when, sample, gain=1):
    start = round(SR * when)
    n = min(len(out) - start, len(sample))
    if n > 0:
        out[start : start + n] += sample[:n] * gain


def room(size, side=0):
    t = seconds(size)
    impulse = noise(t, 190, 6900) * np.exp(-7 * t / size) * (1 - np.exp(-260 * t))
    impulse *= 0.6 / np.linalg.norm(impulse)
    for delay, amp in [(0.009, 0.42), (0.016, -0.25), (0.032, 0.27), (0.049, 0.15)]:
        impulse[round((delay + side * 0.002) * SR)] += amp
    return impulse


# Body resonances of maple and walnut, then felt friction, finger release and bounce.
def impact(body, hardness, mass=1):
    t = seconds(0.26)
    x = np.zeros_like(t)
    for f, a, decay in [
        (173, 0.29, 0.047),
        (291, 0.36, 0.029),
        (438, 0.18, 0.023),
        (body, 0.53, 0.019),
        (1.57 * body, 0.39, 0.013),
        (2.54 * body, 0.31, 0.012),
        (4.31 * body, 0.18, 0.008),
        (6.22 * body, 0.08, 0.004),
    ]:
        f *= rng.uniform(0.984, 1.016)
        x += (
            a
            * np.sin(TAU * f * t + rng.uniform(-0.2, 0.2))
            * np.exp(-t / (decay * mass))
        )
    x += hardness * (
        0.24 * noise(t, 1180, 8200) * np.exp(-t / 0.0027)
        + 0.12 * noise(t, 480, 3700) * np.exp(-t / 0.009)
    )
    return x * (1 - np.exp(-t / 0.00017))


def felt(length, pitch):
    t = seconds(length)
    grain = noise(t, 750, 5500) + 0.75 * noise(t, 180, 940)
    texture = np.sin(np.pi * t / length) ** 0.65 * (
        1 + 0.21 * np.sin(TAU * (28 * t + 65 * t * t))
    )
    return texture * (
        0.12 * grain + 0.065 * np.sin(TAU * pitch * t + 0.4 * np.sin(27 * t))
    )


WOOD = [975, 716, 828, 553, 644, 492]


def set_down(y, k, at=0, level=1):
    """Short boxwood strike and a much lower, damped board resonance."""
    t = seconds(0.16)
    pitch = WOOD[k]
    transient = noise(t, 1620, 7400) * np.exp(-t / 0.00165)
    body = transient * 0.24
    for hz, gain, tail in (
        (235, 0.32, 0.019),
        (365, 0.41, 0.024),
        (pitch, 0.72, 0.012),
        (pitch * 1.88, 0.33, 0.009),
        (pitch * 3.18, 0.22, 0.005),
    ):
        # The pitch settles as the felt compresses.
        phase = TAU * hz * (t + 0.00019 * (1 - np.exp(-t / 0.002)))
        body += gain * np.sin(phase) * np.exp(-t / tail)
    mix(y, at, body * (1 - np.exp(-t / 0.00018)), level)
    mix(y, at + 0.004, felt(0.029, 410), level * 0.23)
    mix(y, at + 0.012 + k * 0.002, impact(pitch * 0.7, 0.42, 0.42), level * 0.21)


def latch(y, at, pitch=2700, power=1):
    t = seconds(0.113)
    tap = 0.45 * noise(t, 3150, 12700) * np.exp(-t / 0.002)
    for ratio, amp, d in [
        (1, 0.51, 0.008),
        (1.38, 0.3, 0.012),
        (0.45, 0.3, 0.014),
        (2.37, 0.25, 0.005),
    ]:
        tap += amp * np.sin(TAU * pitch * ratio * t) * np.exp(-t / d)
    mix(y, at, tap, power)


# Several instrument families, with different overtone decay and attack curves.
def voice(note, duration, kind):
    t = seconds(duration)
    f = freq(note)
    phase = TAU * f * t
    release = np.minimum(1, (duration - t) / min(0.19, duration * 0.42)) ** 1.8
    if kind in ("bow", "horn", "air"):
        attack = {"bow": 0.22, "horn": 0.072, "air": 0.32}[kind]
        drift = 0.015 * np.sin(23 * t) + 0.029 * np.sin(32 * t) * np.minimum(1, t * 3)
        x = np.zeros_like(t)
        weights = {
            "bow": [1, 0.42, 0.32, 0.26, 0.16, 0.08, 0.05],
            "horn": [1, 0.79, 0.48, 0.31, 0.24, 0.18, 0.065, 0.04],
            "air": [1, 0.13, 0.09, 0.045],
        }[kind]
        for i, a in enumerate(weights, 1):
            for offset in (-0.0023, 0.0016):
                x += (
                    0.5
                    * a
                    * np.sin(
                        (phase * (1 + offset) + drift) * i + rng.uniform(-0.32, 0.32)
                    )
                )
        if kind == "horn":
            x = np.tanh(x * 1.38)
        return x * (1 - np.exp(-t / attack)) * release * (0.78 + 0.18 * np.sin(t * 4))
    partials = {
        "felt": [
            (1, 1, 1),
            (2.002, 0.38, 0.6),
            (3.009, 0.16, 0.4),
            (4.02, 0.09, 0.3),
            (5.1, 0.04, 0.09),
        ],
        "glass": [
            (1, 0.86, 1),
            (2.71, 0.32, 0.55),
            (4.09, 0.21, 0.26),
            (5.48, 0.15, 0.18),
            (8.21, 0.04, 0.075),
        ],
        "harp": [
            (1, 0.89, 1),
            (2, 0.42, 0.56),
            (3, 0.38, 0.26),
            (4, 0.15, 0.24),
            (5, 0.11, 0.16),
            (7, 0.06, 0.11),
        ],
        "bass": [(1, 1, 1), (2, 0.39, 0.75), (3, 0.15, 0.44), (5, 0.06, 0.38)],
        "marimba": [(1, 1, 0.5), (4.01, 0.38, 0.18), (9.1, 0.13, 0.057)],
    }[kind]
    x = np.zeros_like(t)
    for ratio, level, length in partials:
        x += (
            level
            * np.sin(phase * ratio)
            * np.exp(-t / (length * min(0.99, 0.22 + duration * 0.28)))
        )
    if kind == "felt":
        x += 0.25 * np.sin(phase * 1.0026) * np.exp(-t / 0.8)
    x += noise(t, 860, 6900) * (0.041 if kind == "harp" else 0.018) * np.exp(-t / 0.017)
    return x * (1 - np.exp(-t / (0.009 if kind == "bass" else 0.002))) * release


def air(y, start, duration, up, level):
    t = seconds(duration)
    u = t / duration if up else 1 - t / duration
    x = noise(t, 400, 2300) * (0.35 + 0.55 * u) + 0.6 * np.sin(
        TAU * (260 * t + (1 if up else -1) * 105 * t * t / duration)
    )
    mix(y, start, x * np.sin(np.pi * t / duration) ** 1.6, level)


# Instrument, tempo in seconds per pulse, MIDI melody. Negative notes are rests.
CUES = {
    19: ("harp", 0.062, [64, 71, 76, 80, 83]),
    20: ("marimba", 0.088, [49, 43]),
    21: ("glass", 0.068, [74, 81]),
    22: ("glass", 0.062, [69, 76, 81]),
    23: ("harp", 0.058, [62, 74, 81]),
    24: ("harp", 0.114, [50, 57, 66, 69, 74]),
    25: ("felt", 0.178, [67, 61, 62]),
    26: ("felt", 0.14, [72, 67, 64, 60]),
    27: ("harp", 0.115, [60, 67, 72, 76]),
    28: ("felt", 0.154, [65, 62, 57, 50]),
    29: ("glass", 0.082, [67, 71, 74, 79]),
    30: ("marimba", 0.128, [69, 65, 62, 57, 53]),
    31: ("harp", 0.103, [64, 69, 71]),
    32: ("felt", 0.103, [71, 69, 76]),
    33: ("marimba", 0.075, [66, 61]),
    34: ("marimba", 0.091, [59, 66, 71, 73]),
    35: ("harp", 0.08, [67, 74, 78, 79]),
    36: ("felt", 0.083, [65, 64, 57]),
    37: ("marimba", 0.045, [72, 79]),
    38: ("marimba", 0.054, [74, 67]),
    39: ("glass", 0.077, [71, 78, 83]),
    40: ("felt", 0.079, [59, 66, 71, 74, 78]),
    43: ("felt", 0.124, [67, 74]),
    44: ("marimba", 0.107, [74, 79, 74]),
    45: ("glass", 0.106, [73, 73, 76]),
    46: ("marimba", 0.073, [81, 81, -1, 81]),
    47: ("glass", 0.063, [81, 84, 88]),
    48: ("horn", 0.115, [57, 52, 45]),
    49: ("marimba", 0.041, [83, 88]),
    50: ("felt", 0.079, [64, 57]),
    51: ("marimba", 0.065, [55, 62, 67]),
    52: ("felt", 0.088, [65, 72, 77, 81]),
    53: ("harp", 0.091, [60, 67, 74, 67, 64]),
    54: ("glass", 0.092, [62, 69, 74, 78]),
    55: ("felt", 0.107, [50, 57, 64, 66, 69]),
    56: ("felt", 0.125, [71, 65, 59]),
    57: ("harp", 0.096, [59, 66, 71, 78]),
    58: ("marimba", 0.112, [68, 62, 56, 50]),
    59: ("glass", 0.089, [61, 68, 73]),
    60: ("glass", 0.102, [74, 81, -1, 78, 81]),
    61: ("harp", 0.054, [67, 71, 78]),
    62: ("felt", 0.111, [60, 64, 72, 79]),
    63: ("marimba", 0.068, [64, 71, 76]),
    64: ("marimba", 0.081, [76, 71, 64]),
    65: ("felt", 0.126, [57, 64, 69, 66, 62]),
    70: ("felt", 0.052, [69, 76]),
    71: ("marimba", 0.061, [63, 70]),
    72: ("harp", 0.047, [71, 78, 83, 85]),
    73: ("marimba", 0.049, [67, 72, 76]),
    74: ("glass", 0.085, [78, 83]),
    75: ("marimba", 0.078, [54, 53, 47]),
    76: ("harp", 0.064, [64, 71, 80]),
    77: ("marimba", 0.046, [76, 83]),
    78: ("marimba", 0.079, [55, 62, 67, 62]),
    79: ("felt", 0.073, [50, 57, 62, 69]),
    80: ("felt", 0.063, [74, 69, 66]),
    81: ("harp", 0.078, [62, 69, 74, 78, 81, 86]),
    82: ("glass", 0.098, [67, 71, 74, 79, 83]),
    83: ("marimba", 0.075, [60, 64, 67, 72, 76]),
    84: ("felt", 0.098, [72, 67, 63, 60]),
    85: ("horn", 0.12, [53, 60, 65, 69, 72, 77]),
    86: ("glass", 0.089, [64, 71, 76, 80, 83, 88]),
    87: ("harp", 0.07, [66, 69, 74, 81]),
    88: ("felt", 0.115, [61, 60, 55]),
    89: ("marimba", 0.06, [67, 71, 74, 79, 83, 86]),
    90: ("harp", 0.089, [57, 64, 69, 73, 76, 81]),
}


def effect(n):
    y = np.zeros(SR * 3)
    if n <= 6:
        set_down(y, n - 1)
    elif n == 7:
        mix(y, 0, felt(0.087, 566), 1.5)
        mix(y, 0.006, impact(936, 0.38, 0.5), 0.29)
    elif n == 8:
        mix(y, 0, felt(0.32, 382))
        mix(y, 0.09, felt(0.18, 529), 0.48)
    elif n == 9:
        mix(y, 0, impact(445, 0.42, 1.23))
    elif n == 10:
        mix(y, 0, felt(0.119, 297))
        set_down(y, 1, 0.096, 0.63)
    elif 11 <= n <= 16:
        k = (n - 11) % 5
        # A sharp piece-on-piece click, then a separate, heavier landing.
        latch(y, 0, WOOD[k] * 2.15, 0.86)
        mix(y, 0.008, impact(WOOD[k], 1.07, 0.51), 0.55)
        set_down(y, 5 - k, 0.064 + k * 0.005, 1.15)
        if n == 16:
            mix(y, 0.036, felt(0.105, 580), 1.25)
            latch(y, 0.125, 1670, 0.54)
    elif n in (17, 18):
        set_down(y, 5)
        set_down(y, 3, 0.103 if n == 17 else 0.162, 0.91)
        if n == 18:
            mix(y, 0.055, felt(0.115, 685), 1.3)
    elif n in (41, 42, 66, 67, 68, 69):
        if n == 41:
            latch(y, 0, 1890)
            latch(y, 0.039, 4210, 0.74)
            mix(y, 0.014, impact(460, 0.3), 0.33)
        elif n == 42:
            latch(y, 0, 1470)
            latch(y, 0.012, 910, 0.28)
        elif n == 66:
            mix(y, 0, impact(1340, 0.24, 0.43))
            latch(y, 0.008, 2130, 0.24)
        elif n == 69:
            mix(y, 0, felt(0.062, 679))
            mix(y, 0.019, impact(985, 0.32, 0.55), 0.54)
        else:
            air(y, 0, 0.164, n == 67, 0.14)
            latch(y, 0.096 if n == 67 else 0.004, 2910 if n == 67 else 1840, 0.37)
    else:
        kind, step, notes = CUES[n]
        lead = 0.044 if n in (19, 23, 52, 54, 61, 72, 81, 85, 86, 90) else 0
        if lead:
            air(y, 0, 0.159, True, 0.16)
        if n == 19:
            set_down(y, 0, 0, 0.56)
        if n in (20, 24, 27, 28, 55, 65):
            mix(y, 0, impact(341 + n * 4, 0.71, 1.18), 0.78)
        if n in (56, 58, 64, 75, 84):
            air(y, 0.037, 0.186, False, 0.12)
        if 43 <= n <= 50:
            latch(y, 0, 2000 + 111 * (n - 43), 0.57)
        if n in (48, 50, 71, 73, 77, 80, 82, 89):
            latch(y, step, 3490, 0.3)
        for i, note in enumerate(notes):
            if note < 0:
                continue
            tail = (
                0.19 if n in (37, 38, 49, 69, 70, 71, 72, 73, 76, 77, 78, 80) else 0.43
            )
            if n in (24, 25, 26, 29, 30, 48, 55, 65, 81, 82, 85, 86, 89, 90):
                tail = 0.74
            if i == len(notes) - 1 and tail > 0.6:
                mix(y, lead + step * i, voice(note - 12, tail, "felt"), 0.51)
                mix(y, lead + step * i, voice(note - 17, tail * 0.92, "harp"), 0.24)
            mix(
                y,
                lead + step * i,
                voice(
                    note, tail if i == len(notes) - 1 else min(tail, step * 2.62), kind
                ),
                0.65 + 0.28 * i / len(notes),
            )
    y = y[: np.flatnonzero(abs(y) > 1e-5)[-1] + 1]
    y = np.pad(y, (0, round(0.19 * SR)))
    y += oaconvolve(y, room(0.17 if n < 19 else 0.38))[: len(y)] * (
        0.12 if n < 19 else 0.17
    )
    y = y[: np.flatnonzero(abs(y) > 1e-4)[-1] + 1 + round(0.018 * SR)]
    # Roll off brittle transients without flattening the attack.
    y = filter_band(y, 68, 8300 if n < 19 else 7400)
    level = 0.39 if n < 19 else 0.24
    if n in (7, 8, 9, 42, 49, 66, 67, 68, 69, 78):
        level = 0.135
    if n <= 6 or 11 <= n <= 18:
        level = 0.53
    elif 21 <= n <= 24:
        level = 0.32
    elif n == 42:
        level = 0.075
    return (y / np.max(abs(y)) * level)[:, None]


def export(n, mixdown):
    path = ROOT / f"{n:03d}.mp3"
    channels = mixdown.shape[1]
    bitrate = "112k" if channels == 2 else "96k"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            str(channels),
            "-i",
            "pipe:0",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            "-write_xing",
            "1",
            "-map_metadata",
            "-1",
            str(path),
        ],
        input=mixdown.astype("<f4").tobytes(),
        check=True,
    )
    print(path.name, round(len(mixdown) / SR, 3), "s", path.stat().st_size, flush=True)


def render(first, last):
    global rng
    ROOT.mkdir(exist_ok=True, parents=True)
    for n in range(first, last + 1):
        rng = np.random.default_rng(27017 + n)
        export(n, effect(n) if n <= 90 else score(n))


# Chord voicings (bass / three inner voices). Bars of the lead line are
# written in MIDI pitches. A dash sustains the previous note; 0 is a rest.
CHORDS = {
    "D": (38, 57, 62, 66),
    "Dm": (38, 57, 62, 65),
    "Ds": (38, 57, 62, 67),
    "Bm": (35, 54, 59, 62),
    "B": (35, 54, 59, 63),
    "Bb": (34, 53, 58, 62),
    "C": (36, 55, 60, 64),
    "F": (41, 57, 60, 65),
    "G": (43, 55, 59, 62),
    "Gm": (43, 55, 58, 62),
    "Am": (33, 57, 60, 64),
    "A": (33, 57, 61, 64),
    "As": (33, 57, 62, 64),
    "Em": (40, 55, 59, 64),
    "E": (40, 56, 59, 64),
    "Eb": (39, 55, 58, 63),
    "Cs": (36, 55, 60, 65),
    "Fm": (41, 56, 60, 65),
}
# BPM, beats per bar, lead, backing, chord chart and phrasing.
SCORES = {
    91: (
        104,
        4,
        "horn",
        "bow",
        "Dm Bb C D",
        "62 - 69 74|77 74 - 70|67 - 72 76|78 - 74 -",
    ),
    92: (
        70,
        4,
        "felt",
        "air",
        "D G Bm As D G Em A Bm G D A Em G As A",
        "0 69 74 - 76 - 78 -|79 - - 78 76 - 71 -|74 - 69 - 66 - 71 -|69 - - 64 62 - 0 -|"
        "66 69 76 - 74 - - -|71 - 79 - 78 76 74 -|67 - - 71 76 - 78 -|76 - 73 - 69 - 0 -|"
        "78 - 83 - - 81 78 -|79 - 74 - 71 - 69 -|66 - - 69 74 - 76 -|73 - - 71 69 - - -|"
        "64 67 71 - 74 - 76 -|79 - 78 - 74 - 71 -|69 - - 74 76 - 69 -|73 - - - 0 - 64 69",
    ),
    93: (
        74,
        3,
        "harp",
        "air",
        "Am F C G Am F Em G C Em F G Am Em F G",
        "69 - 72 76 - 0|77 - - 76 72 -|67 - 72 - 76 -|74 - 71 - - 0|"
        "64 69 76 - 79 -|77 - 72 - - 69|67 - - 71 76 -|74 - - 0 71 -|"
        "72 76 79 - - 76|71 - 76 79 83 -|81 - 77 - - 72|74 - 79 - 71 -|"
        "76 - - 72 69 -|67 - 64 - - 0|65 69 72 - 77 -|74 - - 71 67 -",
    ),
    94: (
        93,
        4,
        "bow",
        "air",
        "Dm Bb Gm A Dm F Eb A Bb Gm A Dm Gm Eb As A",
        "62 - 69 67|65 - 62 -|58 62 67 -|64 - 61 -|65 69 74 -|72 - 69 65|67 70 75 -|73 - 69 -|"
        "70 - 77 74|79 - 74 -|76 - 73 69|74 69 65 -|67 62 58 -|63 - 67 -|69 74 64 -|61 - - 0",
    ),
    95: (
        128,
        4,
        "marimba",
        "bow",
        "Em Em C B Em G C B Am Em C B Em C Am B",
        "76 0 71 76 0 79 76 0|71 0 67 0 76 71 67 0|72 0 67 72 76 0 79 0|71 75 78 0 75 0 71 0|"
        "76 0 83 0 79 76 71 0|74 79 83 0 79 74 71 0|72 76 79 0 84 0 79 0|83 78 75 71 0 71 75 0|"
        "81 0 76 0 72 69 72 0|79 0 76 71 0 67 71 0|72 0 76 79 0 76 72 0|75 78 83 0 78 75 71 0|"
        "76 71 67 0 64 67 71 0|72 76 67 0 72 67 64 0|69 0 76 72 0 69 64 0|63 66 71 75 0 71 75 0",
    ),
    96: (
        115,
        4,
        "horn",
        "bow",
        "Dm F Bb C Gm A Ds D",
        "62 69 74 -|77 - 72 69|70 74 77 82|79 - 76 -|79 74 70 67|69 73 76 81|79 - 76 74|78 - 74 -",
    ),
    97: (
        123,
        3,
        "marimba",
        "harp",
        "G C D G Em C D G",
        "67 71 74 - 79 0|76 - 72 76 79 0|78 74 69 - 74 78|79 - 74 - 0 71|"
        "76 79 83 - 79 76|84 - 79 76 72 -|74 78 81 - 78 74|79 - - - - -",
    ),
    98: (
        61,
        3,
        "felt",
        "bow",
        "Dm Am Bb F Gm Dm A Dm",
        "74 - 69|72 - 64|65 - 62|60 - -|58 62 67|65 - 62|64 - 61|62 - -",
    ),
    99: (
        65,
        4,
        "glass",
        "air",
        "F C Gm Dm Bb F Cs F",
        "69 - 72 -|67 - 64 -|62 - 67 70|69 - - 65|65 70 74 -|72 - 69 -|67 65 60 -|65 - - -",
    ),
    100: (
        108,
        4,
        "horn",
        "bow",
        "G D Em C G C D B Em C Ds G",
        "67 - 74 79|78 74 69 -|71 76 79 83|84 - 79 -|83 79 74 71|72 76 79 -|81 - 78 74|75 78 83 -|"
        "88 - 83 79|84 - 79 76|74 79 81 -|83 - 79 -",
    ),
}


def drum(kind):
    t = seconds(0.73)
    if kind == "kick":
        return np.sin(TAU * (54 * t - 3.2 * np.exp(-32 * t))) * np.exp(
            -8 * t
        ) + 0.11 * noise(t, 230, 940) * np.exp(-90 * t)
    if kind == "brush":
        return noise(t, 4450, 12900) * np.exp(-34 * t)
    return (0.7 * noise(t, 780, 5800) + np.sin(TAU * 183 * t)) * np.exp(-18 * t)


def score(n):
    bpm, meter, lead, pad, changes, tune = SCORES[n]
    chords = changes.split()
    bars = tune.split("|")
    assert len(bars) == len(chords)
    beat = 60 / bpm
    bar = beat * meter
    looping = 92 <= n <= 95
    length = round(len(bars) * bar * SR)
    # Leave room for natural release and reverb before wrapping the loop.
    y = np.zeros((length + 4 * SR, 2))
    epic = n in (91, 96, 100)
    pulse = n in (94, 95)

    def place(time, x, gain, pan=0):
        for side, polarity in enumerate((-1, 1)):
            mix(y[:, side], time, x, gain * math.sqrt(0.5 + pan * polarity * 0.5))

    def note(at, pitch, dur, instrument, level, pan=0):
        place(at, voice(pitch, dur, instrument), level * rng.uniform(0.94, 1.06), pan)

    for i, (name, melody) in enumerate(zip(chords, bars)):
        bass, *chord = CHORDS[name]
        base = i * bar
        last = i == len(bars) - 1 and not looping
        scale = 0.85 + 0.15 * math.sin(math.pi * i / len(bars))
        note(base, bass, bar * 1.07, "bass", 0.42 * scale)
        for j, key in enumerate(chord):
            note(
                base + 0.017 * j,
                key,
                bar * 1.12,
                pad,
                (0.205 if pad == "air" else 0.147) * scale,
                (j - 1) * 0.53,
            )
        notes = melody.split()
        slot = bar / len(notes)
        for j, value in enumerate(notes):
            if value in ("-", "0"):
                continue
            count = 1
            while j + count < len(notes) and notes[j + count] == "-":
                count += 1
            at = base + slot * j + rng.uniform(0.004, 0.022)
            sustain = count * slot
            if lead in ("felt", "glass", "harp"):
                sustain += 0.49
            velocity = (
                0.51 if lead == "felt" else 0.34 if lead in ("horn", "bow") else 0.41
            )
            note(at, int(value), sustain, lead, velocity * scale, 0.105)
            if epic or n == 97 or (n == 92 and 8 <= i < 12):
                note(at + 0.013, int(value) - 12, sustain + 0.07, "felt", 0.26, -0.21)
            if epic and (i > len(bars) // 2 or last):
                note(at + 0.021, int(value), sustain + 0.25, "glass", 0.105, 0.38)
        if not last:
            arp = {
                92: [0, 2, 1, 2, 0, 1, 2, 1],
                93: [0, 1, 2, 1, 0, 2],
                94: [0, 2, 1, 0, 1, 2, 1, 2],
                95: [0, 1, 2, 1],
                97: [0, 2, 1],
                98: [0, 1, 2],
                99: [0, 1, 2, 1],
            }.get(n, [0, 1, 2, 0, 1, 2, 1, 0])
            for j, k in enumerate(arp):
                if n in (92, 93) and (j + i) % 7 == 3:
                    continue
                note(
                    base + j * bar / len(arp) + 0.014,
                    chord[k] + (12 if (j == len(arp) - 2 and i % 2) else 0),
                    0.79,
                    "harp" if n != 93 else "felt",
                    0.11 if not pulse else 0.145,
                    (-1) ** j * 0.42,
                )
        if epic or pulse or n == 97:
            for j in range(meter):
                at = base + j * beat
                if last and j > 0:
                    break
                if j == 0 or (pulse and j == 2) or (epic and j == 3):
                    place(at, drum("kick"), 0.67 if epic else 0.36)
                if epic and j == 2 or n == 97 and j == 1:
                    place(at, drum("snare"), 0.133, -0.28)
                if n != 94 or i >= 4:
                    place(at + beat * 0.5, drum("brush"), 0.042, 0.44)
                if pulse or epic:
                    note(at + 0.01, bass + 12, beat * 0.8, "harp", 0.28, -0.19)
                    if n == 95:
                        note(at + beat * 0.64, bass, 0.22, "bass", 0.26)
            if (i % 4 == 3 and not last) or (epic and i == 0):
                t = seconds(bar * 0.78)
                swell = noise(t, 1800, 8600) * np.sin(np.pi * t / (bar * 0.78)) ** 2
                place(base + 0.19 * bar, swell, 0.032, 0.23)
        if last:
            note(base + 0.007, bass + 12, bar + 0.75, "felt", 0.34)
            for j, key in enumerate(chord):
                note(
                    base + 0.06 * j, key + 12, bar + 0.96, "harp", 0.17, (1 - j) * 0.56
                )
    for ch in range(2):
        dry = y[:, ch]
        reverb = oaconvolve(dry, room(1.56 if epic else 1.81, ch))[: len(y)]
        y[:, ch] = filter_band(dry + 0.36 * reverb, 35, 15100)
    if looping:
        y[: 4 * SR] += y[length:]
        y = y[:length]
    else:
        y = y[: length + round(1.38 * SR)]
        y[-SR:] *= np.linspace(1, 0, SR)[:, None]
    y = np.tanh(0.13 * y / np.sqrt(np.mean(y * y)))
    return y * (0.73 / np.max(abs(y)))


if __name__ == "__main__":
    render(*(map(int, sys.argv[1:]) if len(sys.argv) > 1 else (1, 100)))
