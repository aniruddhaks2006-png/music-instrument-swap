"""Stage 1 - AI Analysis: decode musical structure (tempo, key, chords, instrument guess)."""

from pathlib import Path

import numpy as np
import soundfile as sf

SAMPLE_RATE = 44100
_ANALYZE_SR = 22050
_MAX_SECONDS = 40
_ANALYZE_HOP = 4096

MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_CHORD_TEMPLATES = [
    (f"{NOTE_NAMES[r]}{q}", np.roll(t, r))
    for r in range(12)
    for q, t in (("maj", np.array([1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0], dtype=np.float64)),
                 ("min", np.array([1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0], dtype=np.float64)))
]


def _load_mono(wav_path: Path) -> np.ndarray:
    x, sr = sf.read(str(wav_path), dtype="float32")
    if x.ndim == 2:
        x = x.mean(axis=1)
    if sr != _ANALYZE_SR:
        import scipy.signal

        x = scipy.signal.resample_poly(x, _ANALYZE_SR, sr)
    max_len = _ANALYZE_SR * _MAX_SECONDS
    return x[:max_len]


def detect_key(chroma_mean: np.ndarray) -> tuple:
    best_key = "C major"
    best_corr = -np.inf
    for i in range(12):
        r_major = np.roll(MAJOR_PROFILE, i)
        r_minor = np.roll(MINOR_PROFILE, i)
        for label, profile in (("major", r_major), ("minor", r_minor)):
            corr = float(np.corrcoef(chroma_mean, profile)[0, 1])
            if corr > best_corr:
                best_corr = corr
                best_key = f"{NOTE_NAMES[i]} {label}"
    return best_key, round(best_corr, 3)


def detect_chords(chroma, hop_s: float) -> list:
    frame_chords = []
    for frame in chroma.T:
        scores = np.array([float(np.dot(frame, t)) for _, t in _CHORD_TEMPLATES])
        frame_chords.append(_CHORD_TEMPLATES[int(np.argmax(scores))][0])

    segments = []
    for c in frame_chords:
        if segments and segments[-1][0] == c:
            segments[-1][1] += hop_s
        else:
            segments.append([c, hop_s])
    top = sorted(segments, key=lambda s: s[1], reverse=True)[:4]
    return [t[0] for t in top]


def guess_instrument(stem: str, notes, centroid: float) -> tuple:
    """Heuristic instrument estimate per stem: (label, default_instrument_id)."""
    pitch_range = None
    note_count = len(notes)
    median_pitch = None
    if notes:
        pitches = sorted(n["pitch"] for n in notes)
        median_pitch = pitches[len(pitches) // 2]
        pitch_range = (min(pitches), max(pitches))

    if stem == "vocals":
        return "Voice / melody", "flute", note_count, pitch_range, median_pitch
    if stem == "drums":
        return "Percussion", "__keep__", note_count, pitch_range, median_pitch
    if stem == "bass":
        return "Bass", "electric_bass", note_count, pitch_range, median_pitch
    if median_pitch is not None and median_pitch >= 72 and centroid > 2500:
        return "Violin / strings", "violin", note_count, pitch_range, median_pitch
    if centroid > 1800:
        return "Guitar / plucked", "steel_guitar", note_count, pitch_range, median_pitch
    return "Piano / keys", "acoustic_grand_piano", note_count, pitch_range, median_pitch


def _centroid(x: np.ndarray, sr: int) -> float:
    import scipy.signal

    f, t, Zxx = scipy.signal.stft(x, fs=sr, nperseg=1024, noverlap=768)
    mag = np.abs(Zxx)
    freqs = f[:, None]
    total = mag.sum(axis=0) + 1e-10
    return float((freqs * mag).sum(axis=0).mean() / total.mean())


def analyze(wav_path: Path, stems: dict, midi_map: dict) -> dict:
    """Full analysis of a session. stems: {name: wav_path}; midi_map: {name: midi_path}."""
    import librosa

    x = _load_mono(wav_path)
    sr = _ANALYZE_SR

    chroma = librosa.feature.chroma_stft(y=x, sr=sr, hop_length=_ANALYZE_HOP)
    chroma_mean = chroma.mean(axis=1)
    key, key_corr = detect_key(chroma_mean)

    tempo, _ = librosa.beat.beat_track(y=x, sr=sr)
    tempo = float(np.ravel(tempo)[0])

    hop_s = _ANALYZE_HOP / sr
    chords = detect_chords(chroma, hop_s)

    import mido

    per_stem = {}
    for name, midi_path in midi_map.items():
        notes = []
        if midi_path and midi_path.exists():
            mid = mido.MidiFile(str(midi_path))
            for track in mid.tracks:
                for msg in track:
                    if msg.type == "note_on" and msg.velocity > 0:
                        notes.append({"pitch": msg.note, "velocity": msg.velocity})
        centroid = 0.0
        if name in stems and stems[name].exists():
            stem_x, stem_sr = sf.read(str(stems[name]), dtype="float32")
            if stem_x.ndim == 2:
                stem_x = stem_x.mean(axis=1)
            if stem_sr != sr:
                import scipy.signal

                stem_x = scipy.signal.resample_poly(stem_x, sr, stem_sr)
            centroid = _centroid(stem_x[: sr * _MAX_SECONDS], sr)
        label, default_instr, n, pitch_range, median_pitch = guess_instrument(name, notes, centroid)
        per_stem[name] = {
            "detected": label,
            "default_instrument": default_instr,
            "note_count": n,
            "pitch_range": pitch_range,
            "median_pitch": median_pitch,
        }

    return {
        "bpm": round(tempo, 1),
        "key": key,
        "key_confidence": key_corr,
        "chords": chords,
        "stems": per_stem,
    }
