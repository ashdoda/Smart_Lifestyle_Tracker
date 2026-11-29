# Quick-Start Set-up

Smart Lifestyle Tracker: a FastAPI backend, a SQLite database, a Vite frontend and a local AI assistant, all inside `V2/`.

**You need:** Python 3.13, Node.js 20.19+ (or 22.12+) and, for the chat box, Ollama (links at the end). Start in the repo's top folder (the one that contains `V2`). You'll use **two terminal windows**: one for the backend, one for the frontend. A terminal that is running a server can't take new commands. That is normal. Press Ctrl+C to stop it.

> **Windows tip:** if `py -3.13` or `python3.13` gives errors, use plain `python` instead. It works best on most machines.

## 1. Database

Nothing to build or download. `V2/database/sample.db` is the ready-made database (50 patients, 400 days of check-ins and steps). This step copies it to your own `app.db` and moves the dates so check-ins run 365 days back to yesterday and steps run from 365 days back to 35 days ahead. It also creates an empty `audit.db` for the assistant's audit trail.

Windows (PowerShell):

```
cd V2\backend
py -3.13 seed_demo.py --reset
```

Mac:

```
cd V2/backend
python3.13 seed_demo.py --reset
```

The script lives in `V2/backend`. Running it from the top folder gives "can't open file".

Run it again any time to start clean, and again on demo day to refresh the dates. **This also wipes the audit trail.**

## 2. Backend (same terminal)

Windows (PowerShell):

```
py -3.13 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Mac:

```
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Leave it running. Use `python -m uvicorn`, not just `uvicorn`, which often isn't on the PATH. Check it at http://127.0.0.1:8000/docs.

## 3. Frontend (second terminal)

```
cd V2/frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173 (it goes straight to the login page) and pick a demo account.

## 4. Assistant chat (needed for the chat box on a patient's page)

The chat box uses a model running on your own computer through Ollama. Do this once. You can use the rest of the app without it, and the chat box will show "Not connected".

1. Install Ollama.
   - Windows (PowerShell): `winget install Ollama.Ollama`, then open a new terminal.
   - Mac: `brew install ollama`, or the installer from https://ollama.com.
2. Download the default model (about 4.7 GB): `ollama pull qwen2.5:7b`
3. Make sure Ollama is running. On Windows and Mac it starts by itself (look for the icon in the system tray or menu bar). If it isn't, open the Ollama app or run `ollama serve` in its own terminal.
4. Check it: http://127.0.0.1:8000/chat/status should show `"ok": true`.
5. Open a patient as a practitioner. The chat box shows a 30-day summary automatically, and you can ask questions about that patient.

**The first reply is slow** (a minute or more) while the model loads into memory. The backend loads it at startup, so start the backend a minute before a demo. If it says "took too long", wait and click Try again.

**Swap models for testing:** the dropdown in the chat header lists only the models you have downloaded, so it stays hidden until you pull a second one: `ollama pull gpt-oss:20b` or `ollama pull phi4-mini` (reload the page afterward). On a slow or CPU-only machine, `phi4-mini` is the fastest.

**Audit trail:** every summary and question is saved to `V2/backend/audit.db` (the prompt, the data sent, the answer, the model). See section 4 of the main `README.md` for how to read it.

## Quick checks

| Check | Where | Good result |
|---|---|---|
| Backend is up | http://127.0.0.1:8000/docs | API page loads |
| Ollama is up | http://localhost:11434 | "Ollama is running" |
| Model is installed | http://127.0.0.1:8000/chat/status | `"ok": true` |
| App is up | http://127.0.0.1:5173 | Login page |

## Notes

- Node.js: install the LTS version from https://nodejs.org/ (npm comes with it). Check with `node --version`. You can install it from any folder.
  - Windows (PowerShell): `winget install OpenJS.NodeJS.LTS`, then open a new terminal window and run `node --version`.
- Start order: backend first, then the frontend (it sends `/api` requests to port 8000). Ollama must be running before you open a patient.
- Run backend commands from `V2/backend` and frontend commands from `V2/frontend`. Running them from the top folder gives "no such file" errors.
- To restart the backend, click its terminal, press Ctrl+C, then run the `python -m uvicorn ...` line again. Don't open a second backend on the same port.
- If PowerShell blocks `activate`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
- API docs: http://127.0.0.1:8000/docs
- All data is synthetic. The app has no real login yet, and the audit trail records a placeholder provider.
- More detail (scoring, the assistant, troubleshooting) is in the main `README.md`, and in the README inside `backend`, `database` and `frontend`.
