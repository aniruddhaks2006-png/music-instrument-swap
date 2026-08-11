# Music Instrument Swapper

> **⚠️ Work in Progress** — active development, expect rough edges and missing features.

Upload a song → AI splits it into stems (vocals / drums / bass / other) → each stem is
transcribed to notes → pick an instrument for each stem from **36 instruments** → get a
re-instrumented mix. Turn the vocals into a flute, the bass into a violin, the guitar into a
marimba — whatever you want.

![flow](docs/flow.png)

## How it works — a 3-stage AI pipeline

1. **Analyse** — the song's musical structure is decoded: **tempo (BPM)**, **key**, **top chords**,
   and a per-stem **instrument estimate** (voice, percussion, bass, guitar/plucked, piano/keys,
   strings) with note counts and pitch ranges. Shown in the UI before conversion.
2. **Decode** — [Demucs](https://github.com/facebookresearch/demucs) (Meta's AI) splits the track
   into `vocals`, `drums`, `bass`, `other` stems, then
   [Basic Pitch](https://github.com/spotify/basic-pitch) (Spotify, PyTorch port vendored in
   `vendor/`) converts each stem's audio into MIDI notes.
3. **Convert** — [FluidSynth](https://www.fluidsynth.org) + the
   [GeneralUser GS](https://www.schristiancollins.com/generaluser.php) SoundFont render each MIDI
   with any of 36 General MIDI instruments (with subtle velocity humanization so it doesn't sound
   robotic), then everything is summed, normalized, and exported as a mastered WAV.

> Honest limitation: no AI today can cleanly split a *mixed* song into separate "piano" and
> "violin" tracks, and true neural timbre transfer (WaveTransfer, Polyphonia) is GPU-only research
> code that the papers show still degrades audio. This project therefore separates by *category*
> (vocals/drums/bass/other), transcribes each category's notes, and re-synthesizes them with the
> instrument you choose. For songs that are mostly a single instrument per stem, results are great;
> dense mixes are approximate.

## AI cleanup built in

- **AI noise reduction** — spectral-gating (`noisereduce`) removes hiss / background hum from the
  upload *before* separation, so the transcription hears fewer noise blips.
- **Note cleaning** — faint, ultra-short "noise notes" from the transcriber are filtered out of
  each MIDI, so re-instrumented stems sound musical instead of blippy.
- **AI mastering** — the final mix is loudness-normalized to **-14 LUFS** (broadcast/streaming
  standard) with a rumble high-pass filter and soft limiter, so it doesn't sound thin or quiet.

Both cleanup steps are toggleable in the UI (denoise at upload, mastering at render).

> Honest limitation: no AI today can cleanly split a *mixed* song into separate "piano" and
> "violin" tracks. Instead this project separates by *category* (vocals/drums/bass/other) and lets
> you re-instrument each category's notes. For songs that are mostly a single instrument per stem,
> results are great; dense mixes are approximate.

## Setup

Requirements: **Python 3.10–3.14**, **FFmpeg** on PATH, ~2 GB free disk.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# or: source .venv/bin/activate   # macOS / Linux

pip install -r requirements.txt
```

The FluidSynth binary and GeneralUser GS SoundFont are **not** in this repo. Download them with:

```bash
python scripts/download_assets.py
```

This fetches:
- FluidSynth 2.5.7 (Windows x64) → `assets/fluidsynth/`
- GeneralUser GS v1.471 SoundFont → `assets/GeneralUser_GS.sf2`

The first run also downloads the Demucs `htdemucs` model (~80 MB) automatically.

## Run

```bash
run.bat                # Windows
# or:
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000, upload a song, wait a few minutes (CPU-only is slow — a GPU makes it
much faster), then re-instrument each stem:

- **Keep Original Audio** — use the real separated stem
- **Mute** — drop it from the mix
- any of the 36 instruments — synthesize the stem's notes with that sound

Use **Solo preview** to audition one stem, then **Render Mix** and download the result.

## Instrument list (36)

Piano (acoustic, electric, harpsichord, music box, vibraphone, marimba, organ, accordion),
Guitar (nylon, steel, clean electric, distortion, banjo, sitar), Bass (acoustic, electric, slap,
synth), Strings (violin, viola, cello, harp, ensemble), Brass (trumpet, trombone, French horn,
tuba), Woodwind (sax, oboe, clarinet, flute, pan flute), Percussion (timpani, steel drums,
kalimba), plus Synth Lead.

## Project structure

```
app/
  main.py          FastAPI routes (upload, status, preview, mix, download)
  pipeline.py      Demucs separation + MIDI transcription
  render.py        FluidSynth rendering + WAV mixing
  instruments.py   36-instrument catalog
  static/          Web UI (HTML/CSS/JS)
assets/            FluidSynth binary + SoundFont (downloaded, gitignored)
vendor/
  basic-pitch-torch/   PyTorch Basic Pitch (patched for SciPy >= 1.13)
sessions/          Per-upload working files (gitignored)
scripts/
  download_assets.py   Downloads FluidSynth + SoundFont
```

## License

The app code is MIT. Model weights and SoundFont are under their own licenses (Demucs MIT,
Basic Pitch Apache-2.0, GeneralUser GS public domain / freeware).
