import random
import subprocess
import tempfile
from pathlib import Path

import mido
import numpy as np
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FLUIDSYNTH = PROJECT_ROOT / "assets" / "fluidsynth" / "fluidsynth-v2.5.7-win10-x64-cpp11" / "bin" / "fluidsynth.exe"
SOUNDFONT = PROJECT_ROOT / "assets" / "GeneralUser_GS.sf2"
SAMPLE_RATE = 44100


def _midi_with_program(midi_in: Path, program: int, midi_out: Path, humanize: bool = True) -> None:
    mid = mido.MidiFile(str(midi_in))
    rng = random.Random(program)
    for track in mid.tracks:
        channels = {m.channel for m in track if m.type in ("note_on", "note_off") and not (m.type == "note_on" and m.velocity == 0)}
        if not channels:
            continue
        channel = sorted(channels)[0]
        track.insert(0, mido.Message("program_change", program=program, channel=channel, time=0))
        if humanize:
            for m in track:
                if m.type == "note_on" and m.velocity > 0:
                    m.velocity = max(1, min(127, int(m.velocity * (0.9 + rng.random() * 0.2))))
    mid.save(str(midi_out))


def render_midi(midi_in: Path, program: int, wav_out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_mid = Path(tmp) / "render.mid"
        _midi_with_program(midi_in, program, tmp_mid)
        cmd = [
            str(FLUIDSYNTH),
            "-ni",
            "-T", "wav",
            "-F", str(wav_out),
            str(SOUNDFONT),
            str(tmp_mid),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"FluidSynth failed: {e.stderr.decode(errors='replace')}") from e
    if not wav_out.exists():
        raise RuntimeError("FluidSynth produced no output file")


def mix_wavs(wav_paths: list, out_path: Path) -> None:
    arrays = []
    length = 0
    for p in wav_paths:
        if p is None:
            continue
        x, sr = sf.read(str(p), dtype="float32")
        if sr != SAMPLE_RATE:
            raise RuntimeError(f"unexpected sample rate {sr} in {p}")
        arrays.append(x)
        length = max(length, x.shape[0])

    if not arrays:
        raise RuntimeError("no audio to mix")

    mono = all(a.ndim == 1 for a in arrays)
    for i, a in enumerate(arrays):
        if a.ndim == 1:
            arrays[i] = np.stack([a, a], axis=-1)

    mixed = np.zeros((length, 2), dtype=np.float32)
    for a in arrays:
        if a.shape[0] < length:
            a = np.pad(a, ((0, length - a.shape[0]), (0, 0)))
        mixed += a[:length]

    peak = np.max(np.abs(mixed)) or 1.0
    if peak > 0.001:
        mixed = mixed * (0.9 / peak)

    sf.write(str(out_path), mixed, SAMPLE_RATE)
