# AI-Based Exterior House Renovation & Cost Estimation

A web prototype that takes one photo of a house exterior, lets the user choose paints and finishes for each part of the building, shows a before/after redesign, and produces an itemised, editable cost estimate with a downloadable PDF report.

Built by Soham Vaghasia for the E2M AI Engineer Intern assessment.

## Demo

- **Demo video (2-3 min):** [Watch on Google Drive](https://drive.google.com/file/d/1FqErk3FuucPzf_aY4rArKFQQiWSkNzKg/view?usp=drive_link)
- **Live app:** [LIVE_URL_HERE](https://e2m-assesment.vercel.app/)
  The backend runs on a free hosting tier. If the app has been idle, the first request can take about a minute while the server wakes up. Uploaded data on the free tier is temporary.


## Assessment deliverables

| Expected deliverable | Where to find it |
|---|---|
| System architecture | [Architecture](#architecture) |
| User workflow | [User workflow](#user-workflow) |
| Working prototype: image upload, material application, redesigned output, area estimation, cost estimation | Live app and the demo video; run locally with [Run it locally](#run-it-locally) |
| Documentation: how the estimation works | [How the estimate works](#how-the-estimate-works) |
| Documentation: limitations | [Limitations](#limitations) |

## User workflow

1. **Upload and quality check.** The photo is checked for size, blur and brightness. Photos that are too small are rejected; borderline ones get a warning.
2. **Scale.** The user taps the top and bottom of a door and enters its height (default 2.1 m). This gives metres per pixel for the photo.
3. **Regions.** A vision model proposes regions (windows, doors, balconies, pillars, gate, boundary walls, facade). The user reviews, accepts, deletes or reshapes them, or draws regions by hand.
4. **Design.** The user assigns a material (paint, texture or custom colour) to each region, either from dropdowns or by typing a sentence such as "warm white walls, charcoal gate, stone tiles on the boundary wall". Up to five designs per photo can be compared.
5. **Preview.** A before/after view with a slider. Shadows and structure are kept; only colour and texture change.
6. **Estimate and report.** Areas, material quantities with wastage and coverage, labour and cost per line, with rates the user can edit. A PDF report can be downloaded for each design.

Designs and edits are saved and can be reopened. Each browser gets an anonymous id, so users only see their own photos.

## How this covers the brief

| Requirement | Status |
|---|---|
| 5.1 Image quality check and rejection | Done. Rejects very small photos; warns on small size, blur and brightness. The blur check can raise a false warning on plain, smooth walls. |
| 5.2 Identify regions, user reviews and corrects | Partly automated. A vision model proposes boxes for windows, doors, balconies, pillars, gate, boundary walls and the facade; the user accepts, deletes or reshapes each one. Proposals are rectangles, and parapets and roof edges are not detected automatically (they can be drawn by hand). |
| 5.3 Materials, per-region choices, several designs | Done. 14 preset paints, a custom colour picker, 6 textures, up to five designs per photo, and switching between designs. |
| 5.4 Redesigned image that preserves structure, before/after | Done with OpenCV. See limitations for the realism trade-offs. |
| 5.5 Area estimation | Done. Approximate; based on a door of known height. |
| 5.6 Quantities with wastage and coverage | Done. |
| 5.7 Cost with editable rates | Done. Rates are placeholders and editable in the app. |
| 5.8 Downloadable report | Done. PDF with before/after images, itemised lines, assumptions and a disclaimer. |
| Usable by non-technical users | Guided step indicator, a text assistant for material choices, phone-width layout. |
| Reasonable speed | A render takes about a second on a laptop. The first request on free hosting is slow. |
| Save and re-edit | Done. Designs are stored and can be reopened. |
| Multiple users | Anonymous per-browser sessions separate users' photos. There are no accounts or logins. |

## Architecture

```
 Browser (React + Vite)
   |  X-User-Id header (anonymous per-browser id)
   v
 FastAPI backend
   |-- images.py      EXIF fix, strip metadata, resize, quality check
   |-- scale.py       metres per pixel from a door of known height
   |-- regions.py     polygon validation and areas (pixel space)
   |-- geometry.py    masks shared by render and estimate
   |-- render.py      OpenCV recolour / texture, before-after image
   |-- estimate.py    deterministic quantities and costs (rates.json)
   |-- report.py      PDF report (reportlab)
   |-- vision.py      OpenAI-compatible client (detection, assistant)
   |-- detection.py   clean up model boxes into region proposals
   |-- assistant.py   validate model output against the catalog
   v
 Local disk: photos, renders, db.json, usage.json   (backend/storage)
                |
                +--> external LLM API (only for detection and assistant)
```

**The key rule: the language model never produces a number that ends up in a design or an estimate.** The vision model proposes boxes and the text model proposes `{region, material}` choices from a fixed list. Both outputs are validated, shown to the user, and only applied when the user accepts. Rendering and estimation are plain deterministic code.

## How the estimate works

All areas are computed from the same masks that the renderer uses, so what you see is what is counted.

1. **Scale.** Door height in metres divided by the door's pixel height gives metres per pixel. Pixel areas convert with that factor squared.
2. **Net wall area.** Windows, doors, gates and other non-wall regions are cut out of walls. Where two regions overlap, the one created later owns the pixels, so nothing is counted twice.
3. **Quantities.**
   - Paint litres = area / coverage per litre x coats x (1 + wastage). Not rounded up, so the report shows the exact litres.
   - Tiles = ceil(area / tile area x (1 + wastage)).
   - Area-priced materials (stone, brick and similar) = square feet x (1 + wastage).
   - Labour uses net square feet, without wastage.
4. **Cost.** Quantity x editable rate per line. Every displayed total is the sum of the rounded lines, so the report always adds up on paper.
5. **Units.** 1 sq m = 10.7639 sq ft.

Worked example (also a test): a door of 2.1 m measured as 420 px gives 0.005 m per pixel. A wall of 600,000 px minus a 60,000 px cut-out is 13.5 sq m (145.31 sq ft) and needs 2.97 L of paint. 4 sq m of 600 x 600 mm tiles with 10% wastage is 13 tiles. The example grand total is 7640.47 (7640.4637 before rounding each line).

Rates in `rates.json` are **placeholder INR figures**, not market prices. They are versioned; editing them in the app saves a new version. Every report states that its rates are placeholders.

## Key decisions

- **OpenCV first, generative image models later.** The brief asks for the structure to be preserved and materials applied realistically. Recolouring in LAB colour space keeps the photo's lightness, so shadows and structure survive exactly. A generative model can redraw geometry, which is hard to check. I tried a Stable Diffusion web demo by hand for comparison and left it out of the prototype. See limitations for what this costs in realism.
- **LLMs only where judgement is needed, behind validation.** Detecting regions from pixels and reading free-text wishes are what a model is good at. Everything numeric stays deterministic and testable.
- **Provider-agnostic LLM client.** One OpenAI-compatible client, with base URL, model names and key in the environment, so the provider can be swapped without code changes.
- **Review before apply.** Model output is never saved automatically. Detected regions are proposals; assistant choices are editable rows.
- **Square padding for detection.** In testing, the vision model returned coordinates on a single 0-1000 scale based on the longer side, so boxes on non-square photos came out too high. The fix is to pad the photo to a square before sending it and map coordinates back. This was found with a real photo; a fake provider had hidden it.
- **Local disk storage instead of Supabase.** My first plan used Supabase. The brief does not require a database, and a hosted-storage migration late in the build was risky, so storage is local files plus a JSON file. A hosted database with real accounts is the next step.
- **Anonymous multi-user separation.** Each browser gets a random id sent as `X-User-Id`; the backend only serves a user's own photos. This separates users without passwords.

## How AI tools were used

| Tool | Use |
|---|---|
| DeepSeek V4 Flash, in OpenCode | Wrote nearly all of the code, step by step, from prompts I wrote |
| Claude | Reviewed designs and results, pointed out gaps, helped write prompts and this documentation |
| ChatGPT | Generated synthetic house photos for development testing |
| A Stable Diffusion inpainting web demo | Hand experiment to compare against the OpenCV render; not in the app |
| Qwen3.8-27B on Groq | Runtime model for region detection and the design assistant |

I made the architecture decisions, ran every step myself, and checked results against the brief. Prompts, what each produced, what I verified and where the AI was wrong are in [PROMPTS.md](PROMPTS.md).

## Evaluation

Testing is small and informal. Counts are of what I could check by eye; I do not claim an accuracy percentage.

| Photo | Source | Quality check | Regions found / missed / wrong | Door px (scale) | Notes |
|---|---|---|---|---|---|
| TODO | AI-generated | | | | |
| TODO | AI-generated | | | | |
| TODO | own photo | | | | |
| TODO | own photo | | | | |

Automated tests cover the estimation maths, geometry, rendering, quality checks, detection clean-up, assistant validation, user separation and the API. Areas from a single photo are approximate and are not a substitute for a site measurement.

## Limitations

- **One photo, approximate areas.** Areas assume a roughly straight-on camera and that the reference door lies in the same plane as the walls. Accuracy depends on how large the door is in pixels and how precisely it is tapped. Hidden surfaces (side and rear walls) cannot be measured.
- **Detection gives rectangles.** The facade box is a plain rectangle and can include sky or a neighbouring building; the user can reshape it. Parapets and roof edges are not detected automatically. Detection depends on a preview model that may change, and on free-tier rate limits.
- **Render realism.** The renderer keeps the photo's own brightness, so a dark paint on a light wall looks lighter than its swatch and a light paint on a dark wall looks muddy. Existing dirt and stains show through; a stain-cleanup slider reduces this but flattens the surface at high values. Textures are procedural, not to real-world scale, and have no perspective.
- **Placeholder rates.** Prices are illustrative, not quotes. The estimate is advisory only.
- **Storage and users.** Data lives on the local disk of the backend; on free hosting it can be lost on restart. There are no accounts; losing a browser's stored id means losing access to its photos.
- **Privacy.** When detection or the assistant is configured, the photo or text is sent to the configured LLM provider. Free tiers may use data for training, so use test photos with no people or personal details.
- **Overlap rule.** When regions overlap, the one created later wins, and the user controls this through the order in which regions are accepted or drawn.

## Run it locally

Requirements: Python 3.13 (the version pinned for deployment) and Node.js 18+. Commands below are for Windows PowerShell; on macOS or Linux use `source .venv/bin/activate` and `python` instead of `.venv\Scripts\python.exe`.

**Backend** (http://127.0.0.1:8000)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Frontend** (http://localhost:5173, proxies `/api` to the backend)

```powershell
cd frontend
npm install
npm run dev
```

**Tests**

```powershell
cd backend
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q

cd ..\frontend
npm test
```

Run the backend tests from the `backend` folder. Tests use temporary folders and never touch `backend/storage`.

## Configuration

The app runs without any keys. Without them, region detection and the design assistant answer "not configured", and everything else, including manual drawing, works. Never commit `backend/.env` and never put these values in the frontend.

| Variable | Purpose |
|---|---|
| `LLM_BASE_URL` | OpenAI-compatible API base URL (tested with `https://api.groq.com/openai/v1`) |
| `LLM_API_KEY` | API key for that provider |
| `VISION_MODEL` | Model that accepts images, used for region detection (tested with `qwen/qwen3.8-27b`) |
| `LLM_MODEL` | Text model for the design assistant (empty disables it) |
| `DETECT_DAILY_CAP`, `ASSISTANT_DAILY_CAP` | Calls allowed per UTC day, to stay inside free-tier limits |
| `VISION_MAX_OUTPUT_TOKENS`, `ASSISTANT_MAX_OUTPUT_TOKENS` | Output size limits per call |
| `ALLOWED_ORIGINS` | Comma-separated list of frontend origins allowed by CORS (defaults to localhost) |
| `STORAGE_DIR` | Where photos, renders and JSON files are stored (defaults to `backend/storage`) |
| `VITE_API_BASE_URL` (frontend, build time) | Backend base URL; unset means the local proxy is used |

## Deploy

The live app uses Render for the backend and Vercel for the frontend. The frontend calls the backend directly, so photo uploads do not pass through Vercel's request size limit.

**Backend on Render**

- Root directory: `backend`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Python version: pinned in `backend/.python-version`
- Health check path: `/api/health`
- Environment variables: `LLM_BASE_URL`, `LLM_API_KEY`, `VISION_MODEL`, `LLM_MODEL`, the two daily caps, and `ALLOWED_ORIGINS` set to the frontend URL (no trailing slash)

**Frontend on Vercel**

- Root directory: `frontend`
- Build command: `npm run build`, output directory: `dist` (configured in `frontend/vercel.json`)
- Environment variable: `VITE_API_BASE_URL` set to the Render URL, without a trailing slash and without `/api`. It is read at build time, so change it and redeploy.

Free-tier notes: the backend sleeps when idle, so the first request can take around a minute, and its disk is temporary. Keys live only in the Render dashboard; `.env` is never committed.

## Project layout

```
backend/
  app/            FastAPI app and modules (see Architecture)
  prompts/        versioned prompts for detection and the assistant
  tests/
  rates.json      default placeholder rates
  .env.example
frontend/
  src/            React components, API client, helpers and tests
  vercel.json
PROMPTS.md        prompts, results, verification and AI mistakes
```

## What I would do next

Hosted database and real accounts; a wall refinement step that cuts sky and neighbours out of the facade; matching paint brightness so dark colours look right on light walls; perspective-aware textures; a tested range of real photos with measured ground truth; a price catalogue with real local rates.
