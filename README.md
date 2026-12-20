# e2m-assesment

 Demo Link - https://drive.google.com/file/d/1FqErk3FuucPzf_aY4rArKFQQiWSkNzKg/view?usp=sharing
AI house renovation planner: photo upload, quality check, scale, region outlining,
material designs with before/after renders, estimates, PDF reports, plus optional
region detection and a text design assistant.

## Deploy

### Backend on Render

- Root directory: `backend`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Python version is pinned in `.python-version` (`3.13.5`); dependencies in
  `backend/requirements.txt` are pinned as well.
- Environment variables:
  - `LLM_BASE_URL`, `LLM_API_KEY` — OpenAI-compatible provider for the vision and
    assistant calls (optional; the app still works without them).
  - `VISION_MODEL` — enables **Detect regions** when set.
  - `LLM_MODEL` — enables the **design assistant** when set.
  - Caps: `VISION_MAX_OUTPUT_TOKENS`, `DETECT_DAILY_CAP`,
    `ASSISTANT_MAX_OUTPUT_TOKENS`, `ASSISTANT_DAILY_CAP`. Daily caps are global
    across all users.
  - `ALLOWED_ORIGINS` — comma-separated frontend origins allowed by CORS, e.g.
    `https://your-frontend.vercel.app`. Leave blank for local development
    (`localhost`/`127.0.0.1` are allowed by default). CORS allows the `X-User-Id`
    header and exposes `Retry-After`.
  - `STORAGE_DIR` — folder for uploaded photos, renders, `db.json`, `usage.json`,
    textures and `rates.json`. Defaults to `backend/storage`; on Render set this to
    a mounted persistent disk if you need data to survive restarts.

`GET /api/health` returns `{"status": "ok"}` for health checks. No keys or `.env`
files are committed.

### Frontend on Vercel

- Root directory: `frontend`
- Build command: `npm run build`
- Output directory: `dist`
- Single-page app fallback: rewrite all paths to `/index.html`
  (`frontend/vercel.json` contains these settings).
- Environment variable: `VITE_API_BASE_URL` — full URL of the Render backend,
  e.g. `https://your-backend.onrender.com`. Every API call, including image blobs,
  render previews and report downloads, goes directly to this backend; there is no
  Vercel proxy, so large photo uploads do not hit Vercel body limits.
- When `VITE_API_BASE_URL` is unset, the frontend uses relative `/api` calls and
  works with the local Vite proxy (`http://127.0.0.1:8000`) for development.

**Free tier notes:** Render free-tier storage is temporary — uploaded photos,
renders, `db.json` and `usage.json` can be lost on redeploy/restart. Also, the first
request after idle can be slow while the backend wakes up (cold start).

There are no passwords or accounts; the browser keeps an anonymous user id in
local storage and sends it as `X-User-Id`. `.env` files and `backend/storage/` stay
in `.gitignore`.
