<p align="center">

https://github.com/user-attachments/assets/063b4e45-8b62-4a81-9f0e-e361ac0679f5


</p>

# Smart Lifestyle Tracker for Mental Health

A daily check-in app that turns a morning and an evening reflection into one simple score. Patients see whether they are staying in a healthy "green zone." Practitioners see who is slipping early enough to step in.

**Team:** Derek Ashdown, Cole Hanson, Doga Eski · **Proposer:** Megan Nickell · UMKC School of Science and Engineering
**Repo:** https://github.com/ashdoda/Smart_Lifestyle_Tracker

> **All data is synthetic.** 50 simulated patients built on a public fitness-tracker dataset. There is no real patient data anywhere in this project, and the app is a prototype with no real authentication.

---

## 1. Why it exists

Lifestyle habits (movement, nutrition, sleep, stress, social connection, substance use) shape long-term health. Between clinic visits, practitioners rarely see how patients are doing day to day, and patients lose momentum without feedback. The app is the bridge: a clear, shared picture of how lifestyle actions relate to mental health, so practitioners can build a bespoke plan for each patient.

## 2. What it does

| Feature | Details |
|---|---|
| **Question bank** | 95 first-person questions across six domains: physical activity, nutrition, mindfulness, sleep, social connection, avoiding harmful substances. Plus general goal questions asked of everyone. |
| **Check-ins** | A morning and an evening reflection, each in quick or full length. Follow-up questions appear only when relevant. |
| **Lifestyle Score** | One daily score from 0 to 100%. The green zone starts at 70%. |
| **Wearable data** | Step goals are checked automatically against watch step counts. |
| **Patient view** | Today screen, check-in flow, weekly graph (rolling line only, no raw daily scores), and **Pip**, a friendly companion to keep the experience engaging. |
| **Practitioner view** | Patient list with sparklines and alerts, per-patient report with domain breakdown, written responses, and per-question switches. |
| **Flags** | Late, batched, free miss used, 3 days below green, 3+ days missed. |
| **Assistant chat** | A chat box on the practitioner's patient page, powered by a local model. It opens with an automatic 30-day summary (did the patient improve, which check-ins were missed) and answers questions about that one patient. Every request is saved to an audit trail. See section 4. |

## 3. How scoring works

All numbers live in the database `settings` table and can be changed without code edits.

1. Each **graded answer** earns -1 (worst) to +1 (best): 0-10 answers use `(v-5)/5`; goal answers No/Some/Most/Yes map to `-1 / -1/3 / +1/3 / +1`; yes/no is `+1/-1`.
2. Skipped, blank, N/A or gibberish answers on a graded question count **-1**.
3. **Domain score** = plain average of its graded answers (morning and evening pooled). Every domain has equal weight.
4. **Daily score** = `50 + 50 × (mean of domain scores)` plus completion credit (2.5 quick, 3 full, scaled by answered/asked), clamped to 0-100.
5. **Green zone** starts at 70. The patient graph shows a 7-day rolling average.
6. A day with no check-in has no score. The sleep question answered this morning scores yesterday.
7. **Free miss:** declining a whole check-in is neutral once per slot per rolling 7 days. After that, every graded question counts -1.
8. **Check-in day** runs 4 AM to 4 AM. At 2 AM it is still "yesterday."

## 4. Assistant chat (local model + audit trail)

The practitioner's patient page has a chat box. When a patient opens, it shows an automatic **30-day summary**. The practitioner can then ask follow-up questions. It runs on a model on your own computer through [Ollama](https://ollama.com), so no patient data leaves the machine.

### What the summary reports

| Item | How it is worked out |
|---|---|
| Window | The last 30 finished check-in days (today is excluded; a patient enrolled less than 30 days ago uses their enrolment date). |
| Trend (overall and per area) | Straight-line change over the window on the 0-100 scale. **Improved** or **declined** if it moved 5 points or more, otherwise **steady**. |
| Not enough data | Fewer than 7 scored days gives a fixed "Not enough data" message. The model is not called, so it cannot guess. |
| Missed check-ins | Per slot (morning and evening): **missed entirely** (no completed check-in) and **completed with skipped questions** (a partial check-in). Also the number of **days with no check-in at all**. |
| Quick vs full | How many of the completed check-ins were the quick version and how many were full. |
| Question engagement | For up to 40 questions: times asked, answered and skipped, plus the average answer for numeric questions. |

The numbers are calculated by the backend in code. The model only puts them into words. It is told to report the data, not to diagnose or suggest treatment, and to say "There isn't data to determine that." when the data cannot answer a question. Patients' written (free-text) answers are **not** sent to the model.

### One patient at a time

The model only ever receives the data built for the patient on screen. It has no tools and no database access, so it cannot look anyone else up. The backend checks the patient exists, builds the data with queries filtered to that patient, and rejects unknown patients. Asking about another patient gets "I only have this patient's data."

### Audit trail (`V2/backend/audit.db`)

A separate SQLite file that the app can only add to. UPDATE and DELETE are blocked by database triggers.

| Table | Holds |
|---|---|
| `chat_audit` | One row per request: time, patient, provider, summary or question, model and settings, the **full prompt**, the **exact data sent**, the **model's output**, any error, and time taken. |
| `access_log` | One row each time a provider views a summary or asks a question about a patient. |

- Summaries are saved here and reused until the patient's data or the model changes, so reopening a patient is instant and consistent.
- The provider is a placeholder (`unassigned-provider`) until logins exist. Set `TRACKER_PROVIDER_ID` or send an `X-Provider-Id` header to change it.
- `python seed_demo.py --reset` deletes and recreates `audit.db`, so each demo rebuild starts with an empty trail.
- To look at it (run from `V2/backend`):

```
python -c "import sqlite3; c=sqlite3.connect('audit.db'); print(*c.execute('SELECT audit_id, created_at, patient_id, kind, model_name, latency_ms, error FROM chat_audit ORDER BY audit_id DESC LIMIT 10'), sep='\n')"
```

### Models and how to swap them

| Name in the picker | Ollama model | Notes |
|---|---|---|
| `qwen` (default) | `qwen2.5:7b` | Good all-round default. |
| `gpt-oss` | `gpt-oss:20b` | Faster for its quality on a 16 GB machine; reasoning set to low. |
| `phi4-mini` | `phi4-mini` | Smallest and fastest; try it on CPU-only machines. |

- **Switch in the app:** the dropdown in the chat header. It lists only the models you have downloaded (`ollama pull <model>`), and is hidden if only one is installed. Picking one starts a fresh conversation with that model. Every audit row records which model answered, so you can compare models afterward.
- **Switch the default:** set `TRACKER_CHAT_MODEL` (for example `gpt-oss`) before starting the backend.
- **Add a model:** add it to `CHAT_MODELS` in `V2/backend/app/config.py`, or set `TRACKER_CHAT_MODELS` to JSON such as `{"mine": {"tag": "llama3.2:3b"}}`.

| Setting | Default | Meaning |
|---|---|---|
| `TRACKER_OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama runs. |
| `TRACKER_CHAT_TEMPERATURE` | `0.2` | Low gives steadier summaries. |
| `TRACKER_CHAT_WARMUP` | `1` | Load the default model when the backend starts. Set `0` to turn off. |
| `TRACKER_AUDIT_DB` | `V2/backend/audit.db` | Where the audit trail is stored. |

### Setting up Ollama

1. Install Ollama (Windows: `winget install Ollama.Ollama`, Mac: `brew install ollama` or the installer from https://ollama.com). On Windows and Mac it starts in the background and sits in the system tray / menu bar. If it is not running, open the app or run `ollama serve` in its own terminal.
2. Download the model: `ollama pull qwen2.5:7b`
3. Check it: open http://localhost:11434 (it says "Ollama is running"), or http://127.0.0.1:8000/chat/status, which returns `"ok": true` once the model is installed.
4. Start the backend as usual. It loads the model in the background. The **first** reply after a cold start can take a minute or more; later ones are much faster. The model stays in memory for 30 minutes after each request.

If replies stay slow, the model is probably running on CPU. `ollama ps` shows whether it is on GPU or CPU. Try `phi4-mini` from the dropdown.

---

## 5. Architecture

```
Browser (HTML/CSS/JS, Vite dev server :5173)
        │  /api/*  (proxied by vite.config.js)
        ▼
FastAPI backend (:8000)  ──reads/writes──►  SQLite  V2/backend/app.db
        │            │
        │            ├──writes (insert-only)──►  SQLite  V2/backend/audit.db  (assistant audit trail)
        │            └──asks──►  Ollama (:11434)  local model: qwen / gpt-oss / phi4-mini
        │
        └── loads V2/database/scoring.py  (the single copy of the scoring rules)
```

| Layer | Tech |
|---|---|
| Frontend | Plain HTML/CSS/JavaScript, Vite 7 (no React/Vue) |
| Backend | Python, FastAPI, Uvicorn |
| Database | SQLite (`app.db` for the app, `audit.db` for the assistant audit trail) |
| Assistant | [Ollama](https://ollama.com) running local open models, called from FastAPI (no extra Python packages) |
| Tests | pytest (backend), Node test runner + Playwright (frontend) |

### Repository layout

```
Smart_Lifestyle_Tracker/
├── Quick-Start Set-up.md        short setup guide
└── V2/
    ├── backend/
    │   ├── app/                 config.py, db.py, questions.py, scoring.py, main.py,
    │   │                        chat.py (assistant), audit.py (audit trail)
    │   ├── seed_demo.py         builds app.db from sample.db, shifts dates to today, resets audit.db
    │   ├── tests/               58 tests (API + assistant; use throwaway databases)
    │   └── requirements.txt
    ├── database/
    │   ├── schema.sql           tables, flag views, indexes
    │   ├── questions_v2.csv     the 95-question bank (edit to change questions)
    │   ├── scoring.py           scoring rules (shared with the backend)
    │   ├── build_v2_db.py       full database build (research use)
    │   ├── check_v2_db.py       read-only sanity checks
    │   ├── sample.db            ready-made 50-patient database (committed)
    │   └── scripts/             data generators
    └── frontend/
        ├── *.html               login, patient-*, provider-* pages
        ├── public/              css and js
        ├── src/                 logic, adapter, backend client + unit tests
        └── package.json
```

---

## 6. Set up on any computer

### What you need

| Tool | Version | Notes |
|---|---|---|
| Python | **3.13 recommended**; 3.10+ should work | The seed script was verified on 3.10. The backend uses modern type syntax, so avoid anything older than 3.10. |
| Node.js | 20.19+ or 22.12+ | Install the LTS from https://nodejs.org (npm comes with it). Check with `node --version`. |
| Git | any recent | |

Check which Python you have:

| OS | Command |
|---|---|
| Windows | `py -0` lists every installed version, `python --version` shows the default |
| Mac / Linux | `python3 --version` |

Don't have one? Windows: `winget install Python.Python.3.13`, then **open a new terminal**. Mac: install from https://python.org or `brew install python@3.13`.

> **Pick the right launcher.** The commands below use `PY` as a placeholder for your Python command:
> - Windows: `py -3.13` (or just `py` if `py -0` shows only another 3.10+ version)
> - Mac / Linux: `python3` (or `python3.13`)

### Step 1: Get the code
```
git clone https://github.com/ashdoda/Smart_Lifestyle_Tracker.git
cd Smart_Lifestyle_Tracker
```

### Step 2: Create the database
`sample.db` is a fixed snapshot with old dates. `seed_demo.py` copies it to `app.db` and shifts every date so the last check-in is **yesterday**. Run from `V2/backend`. This step only needs Python's standard library, so no virtual environment is required.

Windows (PowerShell):
```
cd V2\backend
PY seed_demo.py --reset
```
Mac / Linux:
```
cd V2/backend
PY seed_demo.py --reset
```
Expected output: `app.db: 50 patients, check-ins 365 days back to <yesterday>; watch data ...`

### Step 3: Start the backend
Still in `V2/backend`.

Windows (PowerShell):
```
PY -m venv venv
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   # once, if activate is blocked
venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```
Mac / Linux:
```
PY -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```
Your prompt should show `(venv)`. Leave this terminal running. Confirm the backend is up at http://127.0.0.1:8000/docs.

### Step 4: Start the frontend (second terminal)
```
cd V2/frontend
npm install
npm run dev
```
Open http://127.0.0.1:5173 and pick a demo account on the login page.

> Start the **backend before the frontend**. The frontend sends `/api` requests to port 8000.

---

## 7. Keep the dates fresh (important)

`app.db` goes stale. The app treats "now" as the real clock, but the data is stored on fixed dates, so a database seeded days ago leaves today (and recent days) empty. This is why the database must be rebuilt whenever you want data to reach the present, and **always on demo day**.

1. Stop the backend (Ctrl+C). On Windows the script cannot replace `app.db` while the server has it open.
2. From `V2/backend`: `PY seed_demo.py --reset`
3. Restart the backend.

Notes:
- Check-in days run 4 AM to 4 AM, so before 4 AM the data ends two calendar days back rather than one.
- `--reset` deletes the existing `app.db` **and the assistant audit trail (`audit.db`)**. That is intended for demos, but never run it on data you want to keep.
- `app.db` and `demo.db` are git-ignored. Rebuilding them never creates changes to commit.
- Pretend it is another moment (demos and tests): `TRACKER_NOW=2026-11-10T08:00:00` (PowerShell: `$env:TRACKER_NOW="2026-11-10T08:00:00"`).
- Use a different database file: set `TRACKER_DB` to its path before starting the backend.

---

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `No suitable Python runtime found` with `py -3.13` | Python 3.13 isn't installed | Run `py -0`, then use `py` or the version it lists. Or `winget install Python.Python.3.13` and open a new terminal. |
| `venv\Scripts\activate` "module could not be loaded" | The venv was never created (earlier step failed) | Fix the Python step, re-run `PY -m venv venv`. |
| Activate blocked by execution policy | PowerShell script restrictions | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| App shows old or empty data | Stale `app.db` | Section 7. |
| Pages load but no data | Backend not running, or opened a `dist/` build | Start the backend first. Use `npm run dev`, not a plain build. |
| Port 8000 or 5173 already in use | Old server still running | Close the other terminal or use a different `--port` (and update `vite.config.js`). |
| Seed fails: "file in use" / permission | Backend still has `app.db` open | Stop the backend, then re-run. |
| `git status` shows dozens of modified files you didn't edit | Windows vs. Unix line endings (CRLF/LF) | `git config core.autocrlf true`, then `git restore .`. Long-term fix: commit a `.gitattributes` containing `* text=auto`. |
| `pip install` can't find a package | Wrong Python or venv not active | Check the `(venv)` prompt and `python --version`. |
| `can't open file '...seed_demo.py'` | Running from the repo's top folder | `cd V2\backend` first (the script is in `V2/backend`). |
| `uvicorn` is not recognized | Python's scripts folder is not on PATH | Run it through Python: `python -m uvicorn app.main:app --port 8000`. |
| `npm run dev`: no `package.json` | Running from the wrong folder | `cd V2/frontend` first. |
| Can't type in the backend or Vite terminal | A running server holds the terminal. This is normal. | Press Ctrl+C to stop it, or open another terminal for other commands. Don't type into a terminal that is running a server. |
| Chat shows "Not connected" | Ollama is not running | Open the Ollama app or run `ollama serve`. Check http://localhost:11434. |
| Chat says the model is not installed | Default model not downloaded | `ollama pull qwen2.5:7b` (`/chat/status` names the exact command). |
| Chat says "took too long ... may still be loading" | First request while the model loads into memory | Wait a minute and click Try again. If it keeps happening, use a smaller model (`phi4-mini`). |
| Chat answers "There isn't data to determine that." | The question is about something the assistant is not given (for example written answers or data older than 30 days) | See "What the summary reports" in section 4. |

## 9. Tests

```
# Backend (58 tests, throwaway databases, no Ollama needed) from V2/backend, venv active
pytest

# Frontend unit tests, no servers needed, from V2/frontend
npm run test:unit

# Frontend browser tests (backend + frontend running, Playwright installed)
pip install playwright
playwright install chromium
npm test
```
The browser tests add test patients to whatever database the backend is using. Point `TRACKER_DB` at a **copy**, not your only database. On Windows, set `$env:PYTHON="python"` first because the tests call `python3` by default.

## 10. Working on the database

- **Change questions:** edit `V2/database/questions_v2.csv`, then rebuild.
- **Change scoring numbers** (green zone, skip value, free-miss window, credits): update the `settings` table (`GET/PUT /admin/settings`), then `POST /admin/rescore`.
- **Change scoring rules:** edit `V2/database/scoring.py`. The backend loads this exact file, so the rules live in one place.
- **Sanity-check a database:** `PY check_v2_db.py sample.db` from `V2/database` (read-only, 9 checks including an independent SQL recomputation of the scores).
- **Full research build** (about 2 minutes, ~880 MB `v2.db`, git-ignored): see `V2/database/README.md`.

## 11. Known limits

- No login or authorization (demo accounts only). Anyone who can reach the API can read or change any patient. The assistant audit trail records a placeholder provider for the same reason, and the patient ID sent by the browser is not verified against a logged-in provider.
- The audit trail is wiped on every demo rebuild (`seed_demo.py --reset`). Keep a copy of `audit.db` first if you need it.
- The assistant's wording comes from a small local model. The numbers it quotes come from the backend, but check them against the report before relying on them. It does not see patients' written answers.
- Sub-questions (show-if), weekly scoring and the 24-hour edit window are stored but not fully enforced yet.
- The patient-graph start rule (`graph_min_days`, currently 1) and whether late-popup answers count as "batched" are still undecided.
- The frontend sends the calendar date; between midnight and 4 AM the correct check-in day comes from `GET /patients/{id}/now`.
- Not a clinical tool. The score counts how many lifestyle questions earned points; it is not a measure of mood or clinical health.

## 12. Further development (from the poster)

- Role-based secure login.
- Encrypted storage and API calls to meet privacy requirements (HIPAA, HITECH) **before any real patient data is used**.
- Pilot with real patients and practitioners to refine the questions and the green-zone threshold.
- Push notifications and reminders.
- Direct wearable integration (Apple Health, Fitbit) for steps and sleep.
- Provider-added custom questions and secure messaging.
- Link Pip's mood to the patient's progress.
- Local LLM so a practitioner can query a patient's data. *(Prototype built, see section 4. Next: provider login, written answers, evaluating models.)*
- Machine-learning model to predict mood from recorded actions.

## 13. Key API routes

Docs with every route: http://127.0.0.1:8000/docs

| Route | Purpose |
|---|---|
| `GET /health`, `GET /config` | liveness, green-zone settings |
| `GET /patients/{id}/now` | today's state, what's editable, which popup to show |
| `GET\|PUT /patients/{id}/checkins/{day}/{period}` | read or save a check-in |
| `POST /patients/{id}/checkins/{day}/{slot}/decline` | patient declines: free miss or counted at -1 |
| `GET /patients/{id}/graph` | patient graph (rolling line only) |
| `GET /admin/overview`, `GET /admin/patients/{id}/flags` | practitioner dashboard and flags |
| `GET\|PUT /admin/settings`, `POST /admin/rescore` | change scoring numbers and recompute |
| `GET /patients/{id}/chat/summary` | the 30-day summary (made once per data version and model, then reused; `?model=`, `?refresh=true`) |
| `POST /chat` | ask a question about one patient: `{message, patient_id, history, model?}` |
| `GET /chat/models`, `GET /chat/status` | models for the picker; is Ollama up and the default model installed |
