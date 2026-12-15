"""Inspect actual decoded MP3 samples, not just container metadata."""

from hashlib import sha256
from pathlib import Path
from subprocess import check_output

import numpy as np


def verify():
    root = Path(__file__).resolve().parents[1] / "game/static/nex/audio"
    hashes = set()
    assert sorted(root.glob("*.mp3")) == [root / f"{i:03d}.mp3" for i in range(1, 101)]
    durations = [0.0, 0.0]
    peaks = []
    rms = []
    for i in range(1, 101):
        path = root / f"{i:03d}.mp3"
        layout = check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_name,sample_rate,channels",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
        ).strip()
        channels = 1 if i <= 90 else 2
        assert layout == f"mp3,44100,{channels}", (path, layout)
        audio = check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(path),
                "-f",
                "f32le",
                "-ac",
                str(channels),
                "-ar",
                "44100",
                "pipe:1",
            ]
        )
        digest = sha256(audio).digest()
        assert digest not in hashes, path
        hashes.add(digest)
        signal = np.frombuffer(audio, dtype="<f4").reshape(-1, channels)
        duration = len(signal) / 44100
        durations[channels - 1] += duration
        peak = float(np.max(abs(signal)))
        energy = float(np.sqrt(np.mean(signal**2)))
        peaks.append(peak)
        rms.append(energy)
        assert np.isfinite(signal).all() and 0.05 < peak < 1 and energy > 0.002, (
            path,
            peak,
            energy,
        )
        assert 0.045 < duration < 3 if i <= 90 else 9 < duration < 60, (path, duration)
        if i > 90:
            assert np.std(signal[:, 0] - signal[:, 1]) > 0.003
            if 92 <= i <= 95:
                assert np.max(abs(signal[0] - signal[-1])) < 0.08, (
                    path,
                    signal[0],
                    signal[-1],
                )
    print(
        len(hashes),
        "different decoded clips, total bytes",
        sum(p.stat().st_size for p in root.glob("*.mp3")),
    )
    print(
        "FX and music durations",
        durations,
        "peak range",
        min(peaks),
        max(peaks),
        "minimum RMS",
        min(rms),
    )


if __name__ == "__main__":
    verify()
