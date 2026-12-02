# KaamAI

Voice-first operations agent for MSME warehouses: speak in Hindi, Marathi, English or Hinglish,
KaamAI checks stock and rules, reads the action back, and writes it only after a spoken "haan".

See [PLAN.md](PLAN.md) for the 4-day build plan.

## Run locally

Needs Docker, Python 3.12 (via `uv`) and Node 20+.

```powershell
docker compose up -d                      # Postgres :5433, Redis :6380
cd backend
copy .env.example .env                    # then set GEMINI_API_KEY (https://aistudio.google.com/apikey)
uv venv --python 3.12; uv pip install -r requirements-dev.txt
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m seed.seed         # demo employees, products, orders (resets data)
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

```powershell
cd frontend; npm install; npm run dev     # http://localhost:5173
```

## Check it

- `cd backend; .venv\Scripts\python -m pytest` — tool, rules and confirm-flow tests (uses `kaamai_test` DB).
- `cd backend; .venv\Scripts\python -m scripts.live_smoke` — drives the real Gemini Live session with typed
  turns: dispatch order 4521 → read-back → "haan" → committed.

## How a command flows

1. Mic audio (16 kHz PCM) streams over `/ws/voice` to the backend, which holds the Gemini Live session.
2. Gemini calls typed tools (`app/tools/`). Write tools only **draft** a `PendingAction` and return a read-back.
3. The agent reads it back; `confirm_action` commits only if the employee's *next* utterance
   (from the live transcript) is a clear yes (`app/confirm.py`). Every call lands in `audit_events`.

## Layout

- `backend/app/tools/` — tool registry, inventory/shipment tools, draft → confirm executors
- `backend/app/voice/live_proxy.py` — browser ↔ Gemini Live bridge, barge-in, transcripts
- `backend/app/agent/system_prompt.md` — persona, language and read-back rules
- `backend/seed/seed.py` — demo data incl. Hindi/Marathi product aliases
- `frontend/src/` — floor screen (`App.tsx`), mic/playback (`audio.ts`), socket hook (`useVoice.ts`)
