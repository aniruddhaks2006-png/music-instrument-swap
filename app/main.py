import json
import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import pipeline, render
from .instruments import INSTRUMENTS, INSTRUMENT_BY_ID, KEEP_ORIGINAL, MUTE

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = PROJECT_ROOT / "sessions"
STATIC_DIR = Path(__file__).resolve().parent / "static"

SESSIONS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Music Instrument Swapper")

_worker_lock = threading.Lock()
_queue = []


def _session_dir(session_id: str) -> Path:
    sess = SESSIONS_DIR / session_id
    if not sess.exists():
        raise HTTPException(404, "session not found")
    return sess


def _load_state(sess: Path) -> dict:
    state_file = sess / "state.json"
    if not state_file.exists():
        return {"status": "processing", "stage": "starting", "message": "Queued...", "updated": time.time()}
    return json.loads(state_file.read_text())


def _target_lufs(sess: Path) -> float:
    """Target loudness = the original song's loudness (clamped to a sane range)."""
    target = -14.0
    meta_file = sess / "meta.json"
    if meta_file.exists():
        meta = json.loads(meta_file.read_text())
        target = float(meta.get("input_lufs", -14.0))
    return min(-9.0, max(-14.0, target))


def _background_worker():
    while True:
        job = None
        with _worker_lock:
            if _queue:
                job = _queue.pop(0)
        if job is None:
            time.sleep(0.5)
            continue
        session_id, denoise = job
        try:
            pipeline.process_session(session_id, denoise=denoise)
        except Exception:
            pass


_worker = threading.Thread(target=_background_worker, daemon=True)
_worker.start()


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/instruments")
def list_instruments():
    return {"instruments": INSTRUMENTS}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...), denoise: str = "true"):
    session_id = uuid.uuid4().hex[:12]
    sess = SESSIONS_DIR / session_id
    sess.mkdir()
    (sess / "stems").mkdir()
    (sess / "midi").mkdir()
    (sess / "rendered").mkdir()

    upload_path = sess / "upload.bin"
    with open(upload_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    (sess / "state.json").write_text(
        json.dumps({"status": "processing", "stage": "queued", "message": "Queued...", "updated": time.time()})
    )
    with _worker_lock:
        _queue.append((session_id, denoise.lower() == "true"))

    return {"session_id": session_id}


@app.get("/api/session/{session_id}")
def session_status(session_id: str):
    sess = _session_dir(session_id)
    state = _load_state(sess)

    analysis = None
    analysis_file = sess / "analysis.json"
    if analysis_file.exists():
        analysis = json.loads(analysis_file.read_text())

    stems = []
    for name in pipeline.STEM_NAMES:
        wav = sess / "stems" / f"{name}.wav"
        mid = sess / "midi" / f"{name}.mid"
        stems.append(
            {
                "key": name,
                "label": pipeline.STEM_LABELS.get(name, name),
                "audio_url": f"/api/session/{session_id}/audio/{name}" if wav.exists() else None,
                "has_midi": mid.exists(),
                "midi_url": f"/api/session/{session_id}/midi/{name}" if mid.exists() else None,
            }
        )

    result_url = None
    mix = sess / "mix.wav"
    if mix.exists():
        result_url = f"/api/session/{session_id}/result"

    return {**state, "session_id": session_id, "stems": stems, "result_url": result_url, "analysis": analysis}


@app.get("/api/session/{session_id}/audio/{stem}")
def stem_audio(session_id: str, stem: str):
    if stem not in pipeline.STEM_NAMES:
        raise HTTPException(404, "unknown stem")
    wav = _session_dir(session_id) / "stems" / f"{stem}.wav"
    if not wav.exists():
        raise HTTPException(404, "stem not ready")
    return FileResponse(wav, media_type="audio/wav")


@app.get("/api/session/{session_id}/midi/{stem}")
def stem_midi(session_id: str, stem: str):
    if stem not in pipeline.STEM_NAMES:
        raise HTTPException(404, "unknown stem")
    mid = _session_dir(session_id) / "midi" / f"{stem}.mid"
    if not mid.exists():
        raise HTTPException(404, "midi not ready")
    return FileResponse(mid, media_type="audio/midi")


@app.post("/api/session/{session_id}/preview")
async def preview(session_id: str, body: dict):
    sess = _session_dir(session_id)
    stem = body.get("stem")
    instrument_id = body.get("instrument")
    if stem not in pipeline.STEM_NAMES:
        raise HTTPException(400, "bad stem")
    if instrument_id == KEEP_ORIGINAL["id"]:
        return {"url": f"/api/session/{session_id}/audio/{stem}"}
    if instrument_id == MUTE["id"]:
        return {"url": None}
    instr = INSTRUMENT_BY_ID.get(instrument_id)
    if instr is None:
        raise HTTPException(400, "bad instrument")

    mid = sess / "midi" / f"{stem}.mid"
    if not mid.exists():
        raise HTTPException(404, "midi not ready")

    out = sess / "rendered" / f"{stem}_{instr['id']}.wav"
    if not out.exists():
        render.render_midi(mid, instr["program"], out)
    preview_out = out.with_name(out.stem + "_preview.wav")
    if not preview_out.exists():
        from .audiofx import master

        master(out, preview_out, target_lufs=_target_lufs(sess))
    return {"url": f"/api/session/{session_id}/preview/{stem}/{instr['id']}"}


@app.get("/api/session/{session_id}/preview/{stem}/{instrument_id}")
def preview_file(session_id: str, stem: str, instrument_id: str):
    rendered = _session_dir(session_id) / "rendered"
    preview = rendered / f"{stem}_{instrument_id}_preview.wav"
    if preview.exists():
        return FileResponse(preview, media_type="audio/wav")
    out = rendered / f"{stem}_{instrument_id}.wav"
    if not out.exists():
        raise HTTPException(404, "preview not found")
    return FileResponse(out, media_type="audio/wav")


@app.post("/api/session/{session_id}/mix")
async def make_mix(session_id: str, body: dict):
    sess = _session_dir(session_id)
    assignments = body.get("assignments") or {}
    master = body.get("master", True)

    wav_paths = []
    for stem in pipeline.STEM_NAMES:
        instrument_id = assignments.get(stem)
        if instrument_id is None:
            wav_paths.append(None)
            continue
        if instrument_id == KEEP_ORIGINAL["id"]:
            orig = sess / "stems" / f"{stem}.wav"
            wav_paths.append(orig if orig.exists() else None)
            continue
        if instrument_id == MUTE["id"]:
            wav_paths.append(None)
            continue
        instr = INSTRUMENT_BY_ID.get(instrument_id)
        if instr is None:
            raise HTTPException(400, f"bad instrument for {stem}")
        mid = sess / "midi" / f"{stem}.mid"
        if not mid.exists():
            raise HTTPException(404, f"midi not ready for {stem}")
        out = sess / "rendered" / f"{stem}_{instr['id']}.wav"
        if not out.exists():
            render.render_midi(mid, instr["program"], out)
        wav_paths.append(out)

    if not any(wav_paths):
        raise HTTPException(400, "nothing to mix (everything is muted)")

    raw_mix = sess / "mix_raw.wav"
    render.mix_wavs([p for p in wav_paths], raw_mix)

    mix_out = sess / "mix.wav"
    if master:
        from .audiofx import master

        master(raw_mix, mix_out, target_lufs=_target_lufs(sess))
    else:
        shutil.copyfile(raw_mix, mix_out)
    return {"url": f"/api/session/{session_id}/result"}


@app.get("/api/session/{session_id}/result")
def result_file(session_id: str):
    mix = _session_dir(session_id) / "mix.wav"
    if not mix.exists():
        raise HTTPException(404, "no mix yet")
    return FileResponse(mix, media_type="audio/wav", filename="instrument_swapped_mix.wav")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
