# InteractIQ frontend

Local class-session UI for screen/tab recording and automatic analytics.

## Start

From the repository root, with the Python environment active:

```bash
pip install -e ".[api,dev]"
interactiq-api
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

The Vite dev server proxies `/api` to `http://127.0.0.1:8000`. Leave `VITE_API_BASE_URL` empty for same-origin hosting.

## Environment

| Variable | Default | Meaning |
|----------|---------|---------|
| `VITE_API_BASE_URL` | empty | Frontend API origin. Empty means same-origin `/api`. |
| `VITE_GOOGLE_CLIENT_ID` | empty | Google OAuth client ID for Drive import |
| `INTERACTIQ_DATA_DIR` | `data/sessions` | Private session, recording, and report storage |
| `INTERACTIQ_API_HOST` | `127.0.0.1` | API bind host |
| `INTERACTIQ_API_PORT` | `8000` | API port |
| `INTERACTIQ_ASR_MODEL` | `nano` | `nano` or experimental `full` |
| `INTERACTIQ_MAX_UPLOAD_MB` | `250` | Upload size limit |
| `INTERACTIQ_MIN_DURATION_S` | `0.8` | Reject shorter recordings |
| `INTERACTIQ_GOOGLE_CLIENT_ID` | empty | Enables authorized Drive import |
| `INTERACTIQ_PUBLIC_BASE_URL` | empty | Permanent public hostname after DNS is configured |

FFmpeg must be on `PATH` to convert browser recordings.

## Delete a session

Open History and choose Delete. That removes the session metadata, uploaded recording, converted WAV, and analytics files from `INTERACTIQ_DATA_DIR`.
