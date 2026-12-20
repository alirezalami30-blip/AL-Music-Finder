# AL Music Finder

A self-hostable audio fingerprint recognition API for clips the user owns or is authorized to process.

## What it does
- Accepts an audio file upload (and common video containers containing audio).
- Uses FFmpeg/fpcalc (Chromaprint) to calculate an acoustic fingerprint.
- Queries AcoustID for track metadata.
- Returns a match score and available recording/artist metadata.

It does **not** download or extract copyrighted music from YouTube, Instagram, or other platforms. For social-media links, upload a clip you own or have permission to process. It does not provide copyrighted MP3 files; use official listening links or authorized audio sources.

## Deployment
Deploy this repository as a Docker web service (for example, on a host that supports Docker). Set the environment variable:

- `ACOUSTID_APP_KEY`: your own AcoustID application key.

The free AcoustID service is non-commercial and rate-limited. Free hosting may sleep, restart, or impose usage limits; unlimited uptime is not guaranteed.

## API
- `GET /` health and setup status
- `POST /identify` multipart form upload using field name `file`

Maximum upload size is configurable with `MAX_UPLOAD_MB` (default 18 MB).
