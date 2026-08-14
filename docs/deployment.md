# Deploying OpenRx

## The short answer

**One Render service can host API + UI** (recommended). Vercel is optional.

```
Browser
   │
   └── open-rx.onrender.com     Render     Docker: FastAPI + built Vite SPA
                                          (persistent disk for SQLite / caches)
```

Same origin → set:
`OPENRX_APP_BASE_URL=https://YOUR-SERVICE.onrender.com` and
`OPENRX_CORS_ORIGINS` to that same URL (or leave CORS extras empty; localhost
dev origins remain allowed).

### Optional: Vercel for the frontend only

You can still split hosts (Vercel static + Render API). Vercel **cannot** run
this backend (bundle size, tesseract, writable SQLite). See Part 2 below.

### Why the backend can't go on Vercel

Four hard blockers, not preferences:

| Blocker | Detail |
|---------|--------|
| **Bundle size** | Vercel serverless functions cap at 250 MB uncompressed. `sentence-transformers` pulls PyTorch — the CPU build alone is ~200 MB, the default CUDA build ~2.5 GB. Add PyMuPDF (~50 MB) and you're over before your own code lands. |
| **System binaries** | `pytesseract` is a wrapper around the `tesseract` executable. Vercel's Python runtime gives you no `apt-get`, so OCR intake cannot work. |
| **Read-only filesystem** | Everything except `/tmp` is read-only, and `/tmp` is wiped per invocation. |
| **Stateful writes** | The app writes ~10 SQLite databases at runtime — clinician auth, patient auth, sessions, rate limits, clinician registry, patient handoff, plus API caches. On serverless, **every cold start would delete every account.** |

Don't fight this. Vercel is excellent at the thing you're using it for.

---

## ⚠ Before you deploy anything: the database problem

Run this and note the answer:

```bash
git ls-files data/db/ | wc -l     # → 0
```

**No database is in version control.** `.gitignore` excludes `data/db/*.db`. A
fresh clone on any host starts with an empty `data/db/`, and these four are not
API caches — they're reference data the engines read from:

| Database | Size | Rebuilds itself? |
|----------|------|------------------|
| `openrx_references.db` | 140 KB | ✅ `ensure_reference_db()` seeds from `data/reference/` JSON on boot |
| `openrx_costplus.db` | 6.1 MB | ✅ `ensure_costplus_products()` loads on first pipeline run |
| `openrx_dose_rules.db` | 2.1 MB | ⚠️ needs `scripts/refresh_dose_rules_from_dailymed.py` |
| `openrx_guidelines.db` | 2.1 MB | ❌ **offline build only** — `scripts/build_guideline_index.py` (crawl → chunk → embed) |

**The guideline RAG index will not exist in production unless you put it there.**
If you skip this, the app still runs and findings still emit — you just silently
lose guideline enrichment, which is a headline feature in your video. Step 6
covers it.

---

## Part 1 — Deploy the backend (Render)

Render because it gives you a persistent disk on a normal container with the
least ceremony. Railway and Fly.io work identically; only the dashboard differs.

### Step 1 — Commit the deploy files

Already created for you:

- `Dockerfile` — Python 3.12, tesseract, **CPU-only torch** (saves ~2.3 GB)
- `.dockerignore` — keeps `.venv`, `node_modules`, tests and PDFs out of the image
- `frontend/vercel.json` — SPA rewrites (Part 2)

```bash
git add Dockerfile .dockerignore frontend/vercel.json docs/deployment.md
git commit -m "Add deployment configuration"
git push origin main
```

### Step 2 — Create the service

1. [render.com](https://render.com) → **New** → **Web Service**
2. Connect your GitHub repo, pick the branch
3. Settings:
   - **Runtime:** `Docker`
   - **Dockerfile Path:** `./Dockerfile` (multi-stage: builds the Vite UI, then the API)
   - **Health Check Path:** `/api/health` (JSON). `/` also works — it serves the SPA when present.
   - **Instance Type:** see the sizing note below — **512 MB will OOM if you keep RAG**
   - **Disk mount:** `/app/data/db` (1 GB)
   - Env: `OPENRX_APP_BASE_URL` / `OPENRX_CORS_ORIGINS` = `https://YOUR-SERVICE.onrender.com`
     plus `OPENRX_SESSION_SECURE=1` and the auth DB paths under `/app/data/db/...`

### Step 3 — Instance sizing (pick one)

**Path A — full app, RAG included.** Torch needs headroom; the MiniLM model
loads into memory on first retrieval.
→ **2 GB RAM minimum.** Render Standard, ~$25/mo.

**Path B — lean demo, RAG disabled.** Drop `sentence-transformers` from
`requirements.txt` and delete the torch line from the `Dockerfile`. Deterministic
engines, DailyMed, openFDA, Cost Plus, auth and the clinician workspace all still
work. You lose guideline enrichment only.
→ **512 MB is fine.** Render Starter, ~$7/mo. Image builds in a third of the time.

> Not the free tier. Free services sleep after 15 minutes and cold-start in
> ~50 seconds. If that happens mid-demo you will be talking over a spinner.

### Step 4 — Add the persistent disk

**Advanced** → **Add Disk**:

- **Mount Path:** `/app/data/db`
- **Size:** 1 GB

Skip this and every account, saved review and handoff vanishes on each deploy.

### Step 5 — Environment variables

```bash
GROQ_API_KEY=<your key>
OPENRX_CORS_ORIGINS=https://YOUR-PROJECT.vercel.app
OPENRX_APP_BASE_URL=https://YOUR-PROJECT.vercel.app
# Required for Vercel↔Render cookie auth (sets Secure + SameSite=None).
OPENRX_SESSION_SECURE=1

# Auth + registry SQLite onto the persistent disk
OPENRX_CLINICIAN_AUTH_DB=/app/data/db/clinician_accounts.db
OPENRX_CLINICIAN_REGISTRY_DB=/app/data/db/clinician_registry.db
OPENRX_PATIENT_AUTH_DB=/app/data/db/patient_accounts.db
OPENRX_PATIENT_HANDOFF_DB=/app/data/db/patient_clinician_handoff.db
OPENRX_HANDOFF_NOTES_DIR=/app/data/db/handoff_notes
OPENRX_PLATFORM_AUTH_DB=/app/data/db/platform_accounts.db
OPENRX_SCREENING_SESSION_DB=/app/data/db/screening_sessions.db
```

You don't know the Vercel URL yet — put a placeholder and fix it in Part 3.

Optional, if you want email verification and OAuth live:
`OPENRX_SMTP_HOST`, `OPENRX_SMTP_FROM`, `OPENRX_SMTP_PASSWORD`,
`OPENRX_GOOGLE_CLIENT_ID`, `OPENRX_APPLE_CLIENT_ID`.
Otherwise set `OPENRX_AUTH_DEV_MODE=1` — **demo only, it bypasses real auth.**

### Step 6 — Seed the guideline index

The RAG index can't build itself in a container (it needs a crawl). Build it
locally once, then upload:

```bash
# locally, venv active
PYTHONPATH=. python scripts/build_guideline_index.py
ls -la data/db/openrx_guidelines.db
```

Then either:

- **Render Shell** (Standard plan and up) → `scp`/`curl` the file to `/app/data/db/`, or
- host the file somewhere reachable and add a one-line fetch to container start, or
- **simplest:** force-add it to git. It's 2.1 MB, it's derived data, and it's a
  deliberate exception to your `.gitignore`:
  ```bash
  git add -f data/db/openrx_guidelines.db
  git commit -m "Ship prebuilt guideline RAG index for deployment"
  ```

Same trick applies to `openrx_dose_rules.db` (2.1 MB) if you don't want to run
the DailyMed refresh on the server.

### Step 7 — Deploy and verify

```bash
curl https://YOUR-SERVICE.onrender.com/
# {"message":"OpenRx API is running","llm_available":true}
```

`llm_available: false` means `GROQ_API_KEY` didn't take.

---

## Part 2 — Deploy the frontend (Vercel)

### Step 8 — Import the project

1. [vercel.com/new](https://vercel.com/new) → import the repo
2. **Root Directory: `frontend`** ← the single most common mistake. The repo root
   is a Python project; Vercel must be pointed at the Vite app.
3. Framework Preset: **Vite** (auto-detected)
4. Leave build command and output directory alone — `vercel.json` sets them

### Step 9 — Environment variable

**Settings → Environment Variables**, for Production, Preview and Development:

```
VITE_API_URL = https://YOUR-SERVICE.onrender.com
```

No trailing slash. This is baked in **at build time**, not read at runtime —
changing it later requires a redeploy, not just a save.

### Step 10 — Deploy

Vercel builds and gives you `https://your-project.vercel.app`.

### Why `vercel.json` matters here

Your app has real client-side routes (`frontend/src/router/AppRouter.jsx`):

```
/sign-in/verify-email
/sign-in/reset-password
/patient/screening/:instrumentId/session/:sessionId
/knowledge-management/*
```

Without the SPA rewrite, every one of those **404s on direct hit**. That includes
the link inside your account-verification emails — the one path a new user is
guaranteed to arrive on cold. The rewrite is not optional.

---

## Part 3 — Wire them together

### Step 11 — Fix CORS

Back in Render, set the real URL and redeploy:

```bash
OPENRX_CORS_ORIGINS=https://your-project.vercel.app
OPENRX_APP_BASE_URL=https://your-project.vercel.app
```

`backend/api.py` reads this as a comma-separated list. To allow preview
deployments too:

```bash
OPENRX_CORS_ORIGINS=https://your-project.vercel.app,https://your-project-git-main-you.vercel.app
```

Vercel preview URLs are generated per-branch, so there's no wildcard that covers
them. If you need previews working against the API, add them as they appear.

### Step 12 — End-to-end check

1. Open the Vercel URL → landing screen renders
2. Patient → **Continue as a guest** → intent list
3. Type `warf` in medication search → **autocomplete returns results**
   (if empty, the API isn't reachable — open DevTools → Network and look for CORS)
4. Run a review → findings render with `Medication Safety · DailyMed` provenance
5. Clinician → NPI gate → verify a real NPI → NPPES match card
6. Hard-refresh on `/sign-in` → loads instead of 404 (confirms the rewrite)

---

## Known gaps in a fresh deployment

| Gap | Effect | Fix |
|-----|--------|-----|
| No `openrx_spl_bulk.db` | Autocomplete falls back to the live DailyMed API — slower, needs network | Acceptable. The bulk DB is too large to ship. |
| Empty API caches | First lookups take seconds | Hit the main flows once after deploy to warm them |
| `openrx_dose_rules.db` absent | Renal/hepatic dose rules thin out | Force-add to git, or run the refresh script |
| Cost Plus first load | One slow request on the first cost lookup | Warm it once |

## First-deploy troubleshooting

| Symptom | Cause |
|---------|-------|
| Build OOMs or times out | The CUDA torch build got pulled. Confirm the CPU `--index-url` line ran before `requirements.txt`. |
| `502` after deploy | Container didn't bind `$PORT`. Render injects it; the `CMD` handles it. Check logs. |
| Autocomplete empty, no errors | CORS. The browser blocks it silently-ish — check the Network tab. |
| Accounts gone after redeploy | Disk not mounted at `/app/data/db`, or the auth DB env vars are missing. |
| `/sign-in` 404s on refresh | `vercel.json` not picked up — Root Directory isn't set to `frontend`. |
| Findings render with no guideline evidence | `openrx_guidelines.db` never made it to the server (Step 6). |

---

## ⚠ Before you put this on a public URL

This is a **demo deployment, not a clinical one.**

1. **Don't accept real patient data.** The moment a stranger types a real
   medication list into a public URL, you are holding health information with no
   BAA, no encryption at rest, no audit retention policy, and no HIPAA posture.
2. **Put a banner on the landing page** — demonstration software, not medical
   advice, do not enter real personal health information. Cheap to add, and it's
   the difference between a student project and a liability.
3. **Turn off `OPENRX_AUTH_DEV_MODE` in production.** It bypasses authentication.
4. **Consider gating it entirely** — HTTP basic auth in front of the Vercel
   deployment, credentials in your SPARC submission. You need the judges to reach
   it, not the open internet.

For the video, a gated deployment is strictly better: it's live and real, without
inviting strangers to enter their prescriptions into a student project.
