# Current InteractIQ architecture

## Runtime

```text
React dashboard
    → login / session persistence
    → FastAPI same-origin /api
        → JWT validation and classroom authorization
        → consent + classroom + lesson metadata
        → private session directory
        → private Supabase Storage
        → FFmpeg/soundfile → mono 16 kHz WAV
        → classroom-analytics CLI
            Silero VAD
            Cohere Transcribe 2 Nano
            SpeechBrain ECAPA
            custom average-linkage clustering
            teacher-first roles
            question heuristics
        → speaker intelligence, lesson alignment, optional YuNet video
        → Supabase PostgreSQL
        → server PDF + React report, comparison, and correction screens
```

## Packages

- `src/classroom_analytics/`: CLI pipeline
- `src/classroom_analytics/api/`: FastAPI session service, auth, persistence, storage, PDF
- `frontend/`: React dashboard with protected routes
- `db/migrations/`: Supabase SQL schema and RLS
- `deploy/`: systemd and tunnel helpers

## Persistence

Media stays out of PostgreSQL. Local private session directories remain the working store for recordings and analysis artifacts. Relational metadata, profiles, classroom membership, and report references are written through SQLAlchemy to Supabase PostgreSQL when `INTERACTIQ_DATABASE_URL` is set. SQLite remains the local fallback.

Anonymous speaker IDs are session-scoped predictions. They are not verified identities and are not reused as real-world student IDs across sessions.

## Authorization

Frontend route guards are not sufficient. FastAPI resolves the authenticated user, then checks classroom ownership, membership, and role before returning session data. Students cannot open private recordings or analytics. Legacy sessions created before auth have no owner and are admin-only.

RLS is enabled on application tables. The backend database-owner connection bypasses RLS, so API checks remain mandatory.

## Analysis contract

The production path remains CPU-only and offline at analysis time. The default ASR model is Nano. Speaker count is automatic. Video analysis is optional and off unless `INTERACTIQ_ENABLE_VIDEO=1`. Lesson scores are lexical alignment indicators, not proof of learning. Face tracks are anonymous detections, not identities.

## Deployment today

EC2 runs `interactiq-api` on `127.0.0.1:8000` and a Cloudflare Quick Tunnel. FastAPI serves `frontend/dist`. Authentication is enabled on the live host. The public hostname remains `https://caribbean-specifies-vast-sentence.trycloudflare.com` while the current tunnel process stays up.
