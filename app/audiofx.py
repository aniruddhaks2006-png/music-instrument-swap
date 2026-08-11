"""AI-assisted audio cleanup: noise reduction, note cleaning, mastering."""

from pathlib import Path

import noisereduce as nr
import numpy as np
import pyloudnorm
import scipy.signal
import soundfile as sf

SAMPLE_RATE = 44100
TARGET_LUFS = -14.0

_loudness_meter = pyloudnorm.Meter(SAMPLE_RATE)


def reduce_noise(wav_in: Path, wav_out: Path, prop_decrease: float = 0.7) -> Path:
    """Spectral-gating noise reduction (Audacity-style). Applied before transcription."""
    x, sr = sf.read(str(wav_in), dtype="float32")
    if x.ndim == 2:
        x = x.mean(axis=1)
    reduced = nr.reduce_noise(
        y=x,
        sr=sr,
        stationary=True,
        prop_decrease=prop_decrease,
        n_std_thresh_stationary=1.5,
        n_jobs=1,
    )
    sf.write(str(wav_out), reduced, sr)
    return wav_out


def clean_midi(midi_data, min_velocity: float = 0.18, min_length_s: float = 0.08):
    """Remove spurious 'noise notes' from transcription (faint, ultra-short blips)."""
    for instrument in midi_data.instruments:
        kept = []
        for note in instrument.notes:
            velocity = note.velocity / 127.0
            duration = note.end - note.start
            if velocity < min_velocity:
                continue
            if duration < min_length_s:
                continue
            kept.append(note)
        instrument.notes[:] = kept
    return midi_data


def master(wav_in: Path, wav_out: Path, target_lufs: float = TARGET_LUFS) -> Path:
    """Master the final mix: high-pass rumble filter + EBU R128 loudness + soft limiter."""
    x, sr = sf.read(str(wav_in), dtype="float32")
    if x.ndim == 1:
        x = np.stack([x, x], axis=-1)

    sos = scipy.signal.butter(2, 25.0 / (sr / 2), btype="high", output="sos")
    x = scipy.signal.sosfilt(sos, x, axis=0)

    try:
        lufs = _loudness_meter.integrated_loudness(x)
        if not np.isfinite(lufs):
            lufs = -40.0
    except Exception:
        lufs = -40.0
    x = pyloudnorm.normalize.loudness(x, lufs, target_lufs)

    peak = np.max(np.abs(x)) or 1.0
    if peak > 0.92:
        x = x * (0.92 / peak)

    sf.write(str(wav_out), x, sr)
    return wav_out
