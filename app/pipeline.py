import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
import pyloudnorm
import soundfile as sf
import torch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VENDOR_DIR = PROJECT_ROOT / "vendor" / "basic-pitch-torch"
sys.path.insert(0, str(VENDOR_DIR))

from demucs.api import Separator, save_audio
from basic_pitch_torch.inference import predict

from .audiofx import clean_midi

SAMPLE_RATE = 44100
STEM_NAMES = ["vocals", "drums", "bass", "other"]
STEM_LABELS = {
    "vocals": "Vocals",
    "drums": "Drums",
    "bass": "Bass",
    "other": "Other (piano, guitar, synth...)",
}
TRANSCRIBE_STEMS = ["vocals", "drums", "bass", "other"]

_separator = None
_separator_lock = threading.Lock()


def get_separator() -> Separator:
    global _separator
    with _separator_lock:
        if _separator is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
            _separator = Separator(model="htdemucs", device=device, progress=False)
        return _separator


def to_wav(src: Path, dst: Path) -> None:
    src = str(src)
    dst = str(dst)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", src, "-ar", str(SAMPLE_RATE), "-ac", "2", dst],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"ffmpeg failed: {e.stderr.decode(errors='replace')}") from e


def separate(input_wav: Path, out_dir: Path) -> dict:
    sep = get_separator()
    _, separated = sep.separate_audio_file(str(input_wav))
    stems = {}
    for name in STEM_NAMES:
        wav_path = out_dir / f"{name}.wav"
        save_audio(separated[name], str(wav_path), samplerate=SAMPLE_RATE)
        stems[name] = wav_path
    return stems


_transcribe_lock = threading.Lock()
_bp_model_path = str(VENDOR_DIR / "assets" / "basic_pitch_pytorch_icassp_2022.pth")


def transcribe_stem(wav_path: Path, midi_out: Path) -> None:
    with _transcribe_lock:
        _, midi_data, _ = predict(
            str(wav_path),
            model_path=_bp_model_path,
            onset_threshold=0.35,
            frame_threshold=0.25,
            minimum_note_length=127.70,
        )
    clean_midi(midi_data)
    midi_data.write(str(midi_out))


def process_session(session_id: str, state_cb=None, denoise: bool = True) -> None:
    sess = PROJECT_ROOT / "sessions" / session_id
    stems_dir = sess / "stems"
    midi_dir = sess / "midi"

    def set_state(stage, message, stem=None):
        state = {
            "status": "processing",
            "stage": stage,
            "message": message,
            "stem": stem,
            "updated": time.time(),
        }
        (sess / "state.json").write_text(json.dumps(state))
        if state_cb:
            state_cb(state)

    try:
        set_state("converting", "Converting to WAV...")
        input_wav = sess / "input.wav"
        if not input_wav.exists():
            to_wav(sess / "upload.bin", input_wav)

        if denoise:
            set_state("denoising", "Removing background noise (AI spectral gating)...")
            denoised = sess / "denoised.wav"
            from .audiofx import reduce_noise

            reduce_noise(input_wav, denoised)
            input_wav = denoised

        set_state("measuring", "Measuring original loudness...")
        x, sr = sf.read(str(input_wav), dtype="float32")
        if x.ndim == 1:
            x = np.stack([x, x], axis=-1)
        input_lufs = float(pyloudnorm.Meter(sr).integrated_loudness(x))
        if not np.isfinite(input_lufs):
            input_lufs = -14.0
        (sess / "meta.json").write_text(json.dumps({"input_lufs": round(input_lufs, 2)}))

        set_state("separating", "Separating into vocals / drums / bass / other (Demucs AI)...")
        stems = separate(input_wav, stems_dir)
        set_state("transcribing", "Transcribing stems to MIDI notes...")
        for name in TRANSCRIBE_STEMS:
            set_state("transcribing", f"Transcribing {STEM_LABELS.get(name, name)}...", stem=name)
            transcribe_stem(stems[name], midi_dir / f"{name}.mid")

        set_state("analysing", "Analysing song structure (tempo, key, chords, instruments)...")
        from .analysis import analyze

        analysis = analyze(
            input_wav,
            stems,
            {name: midi_dir / f"{name}.mid" for name in STEM_NAMES},
        )
        (sess / "analysis.json").write_text(json.dumps(analysis))

        (sess / "state.json").write_text(
            json.dumps({"status": "ready", "stage": "done", "message": "Ready", "updated": time.time()})
        )
    except Exception as e:
        (sess / "state.json").write_text(
            json.dumps({"status": "error", "stage": "failed", "message": str(e), "updated": time.time()})
        )
        raise
