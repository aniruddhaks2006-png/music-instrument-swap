#!/usr/bin/env python3
"""Download the FluidSynth binary and GeneralUser GS SoundFont into assets/."""

import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

FLUIDSYNTH_URL = "https://github.com/FluidSynth/fluidsynth/releases/download/v2.5.7/fluidsynth-v2.5.7-win10-x64-cpp11.zip"
SOUNDFONT_URLS = [
    "https://archive.org/download/free-soundfonts-sf2-2019-04/GeneralUser%20GS%20v1.471.sf2",
    "https://github.com/ROCKNIX/generaluser-gs/raw/main/GeneralUser%20GS%20v1.471.sf2",
]
SOUNDFONT_DEST = ASSETS / "GeneralUser_GS.sf2"


def download(url: str, dest: Path) -> None:
    print(f"  downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "music-instrument-swap/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        shutil.copyfileobj(resp, f, length=1024 * 256)


def ensure_fluidsynth() -> None:
    if shutil.which("fluidsynth"):
        print("[ok] fluidsynth found on PATH")
        return
    if sys.platform == "win32":
        if (ASSETS / "fluidsynth").exists():
            print("[ok] fluidsynth already in assets/fluidsynth")
            return
        ASSETS.mkdir(exist_ok=True)
        zip_path = ASSETS / "fluidsynth.zip"
        print("[*] downloading FluidSynth (Windows x64)...")
        download(FLUIDSYNTH_URL, zip_path)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(ASSETS / "fluidsynth")
        zip_path.unlink()
        exe = next((ASSETS / "fluidsynth").rglob("fluidsynth.exe"), None)
        if exe:
            print(f"[ok] fluidsynth -> {exe}")
        else:
            print("[!] extracted zip but fluidsynth.exe not found")
    else:
        print("[!] install FluidSynth with your package manager, e.g.")
        print("    sudo apt install fluidsynth    (Debian/Ubuntu)")
        print("    brew install fluidsynth        (macOS)")


def ensure_soundfont() -> None:
    if SOUNDFONT_DEST.exists():
        print("[ok] GeneralUser GS already downloaded")
        return
    ASSETS.mkdir(exist_ok=True)
    print("[*] downloading GeneralUser GS SoundFont (~30 MB)...")
    last_err = None
    for url in SOUNDFONT_URLS:
        try:
            download(url, SOUNDFONT_DEST)
            if SOUNDFONT_DEST.stat().st_size > 10_000_000:
                print(f"[ok] soundfont -> {SOUNDFONT_DEST}")
                return
            SOUNDFONT_DEST.unlink()
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise SystemExit(f"failed to download soundfont: {last_err}")


if __name__ == "__main__":
    ensure_fluidsynth()
    ensure_soundfont()
