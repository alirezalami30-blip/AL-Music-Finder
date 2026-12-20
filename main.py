import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile

app = FastAPI(title="AL Music Finder", version="0.1.0")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "18"))
MAX_BYTES = MAX_UPLOAD_MB * 1024 * 1024
ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"


@app.get("/")
async def health():
    return {
        "ok": True,
        "service": "AL Music Finder",
        "fingerprinting": shutil.which("fpcalc") is not None,
        "acoustid_configured": bool(os.getenv("ACOUSTID_APP_KEY")),
        "max_upload_mb": MAX_UPLOAD_MB,
    }


@app.post("/identify")
async def identify(file: UploadFile = File(...)):
    app_key = os.getenv("ACOUSTID_APP_KEY")
    if not app_key:
        raise HTTPException(status_code=503, detail="Server is not configured: ACOUSTID_APP_KEY is missing.")

    if not shutil.which("fpcalc"):
        raise HTTPException(status_code=503, detail="Chromaprint fpcalc is not installed.")

    suffix = Path(file.filename or "audio.bin").suffix[:12] or ".bin"
    temp_path = None
    size = 0

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            temp_path = tmp.name
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(status_code=413, detail=f"File is larger than {MAX_UPLOAD_MB} MB.")
                tmp.write(chunk)

        if size == 0:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")

        proc = subprocess.run(
            ["fpcalc", "-json", "-length", "120", temp_path],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if proc.returncode != 0:
            raise HTTPException(status_code=400, detail="Could not read audio from this file. Try a common audio/video format.")

        try:
            fingerprint_data = json.loads(proc.stdout)
            duration = int(float(fingerprint_data["duration"]))
            fingerprint = fingerprint_data["fingerprint"]
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            raise HTTPException(status_code=422, detail="Could not create an audio fingerprint.")

        if duration < 5 or not fingerprint:
            raise HTTPException(status_code=422, detail="The clip is too short or contains no usable audio.")

        payload = {
            "duration": duration,
            "fingerprint": fingerprint,
            "meta": "recordings+releasegroups+compress",
        }
        headers = {"Acoustid-App-Key": app_key}
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(ACOUSTID_URL, data=payload, headers=headers)

        if response.status_code == 429:
            raise HTTPException(status_code=429, detail="Recognition service is busy. Please wait and try again later.")
        response.raise_for_status()
        data = response.json()

        if data.get("status") != "ok":
            raise HTTPException(status_code=502, detail="The recognition provider returned an error.")

        matches = data.get("results", [])
        if not matches:
            return {"ok": True, "found": False, "message": "No matching track was found in the available fingerprint database."}

        best = max(matches, key=lambda item: float(item.get("score", 0)))
        recordings = best.get("recordings", [])
        recording = recordings[0] if recordings else {}
        artists = recording.get("artists", [])
        artist_names = [a.get("name") for a in artists if a.get("name")]

        return {
            "ok": True,
            "found": bool(recording),
            "score": best.get("score"),
            "title": recording.get("title"),
            "artist": ", ".join(artist_names) if artist_names else None,
            "duration_seconds": recording.get("duration"),
            "recording_id": recording.get("id"),
            "releasegroups": recording.get("releasegroups", []),
            "message": None if recording else "A fingerprint match was found, but track metadata is unavailable.",
        }

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=408, detail="Audio processing took too long.")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Could not reach the music recognition service.")
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
        await file.close()
