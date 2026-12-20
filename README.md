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
cd frontend; npm install; npm run dev     # http://localhost:5173 -> sign in
```

## Stores, people and positions

KaamAI runs many stores side by side. Each store has its own stock, orders, money, approvals,
documents and team; nothing crosses between them.

- **Stores keep apart by construction.** Every business table has `store_id`. The store for a
  request (or voice session) is held in a context variable, and SQLAlchemy adds
  `WHERE store_id = ...` to every query on those tables (`backend/app/tenancy.py`). A query with
  no store set fails instead of returning everything. `tests/test_isolation.py` seeds two stores
  with the same SKUs and order numbers and checks screens and voice tools from both sides.
- **One person, any number of stores.** The same Google or email account can belong to several
  stores; the top bar switches between them. Each store decides on its own who is in.
- **Positions instead of fixed roles.** A store starts with Owner, Manager and Floor worker; the
  owner adds more (Supervisor, Accountant, Driver are one tap) and chooses, per position, what it
  may do (dispatch, receive stock, record payments, see balances, see costs and profit, approve,
  undo, manage the team...) and rupee limits: above a limit an action waits for approval, and
  "approve up to" caps what that position may approve. Position limits beat the store's limits,
  which beat `backend/app/rules/rules.yaml`.
- **Guardrails.** A store always keeps an owner; only an owner hands out owner powers; nobody
  changes their own access; every change is in the audit log. Taking someone's access away works
  on their next request and closes an open voice call at once.

### Getting people in

- **Owner:** sign in with Google or email, then `/start`: store name and city, the floor's
  language, and optionally a sample catalogue. The Team page then helps invite people.
- **QR poster or store code:** the Store page prints an A4 poster with a QR code and the store's
  6-letter code. Scanning it opens `/join/<code>`: sign in, give your name and language, and a
  manager lets you in from the Team page, choosing your position.
- **Invite link:** a manager types a name, a phone or email and a position; KaamAI makes a
  one-time link (valid 7 days) with a "Share on WhatsApp" button. Opening it lets the person
  straight in.
- **Shared floor phones:** a manager sets a login ID and PIN for someone on the Team page. On the
  phone: store code (remembered after the first time), login ID, PIN. PINs are hashed (PBKDF2)
  and the token lasts one shift (`TOKEN_HOURS`), for that store only.

Demo data (`python -m seed.seed`, which wipes the database): **KaamAI Demo Warehouse, Pune**
(code `PUNE01`: an owner, a manager, two floor workers) and **Nashik Fresh Mart** (code `NASHK2`:
an owner and a floor worker). Logins and PINs are in `backend/seed/seed.py`; change or remove
them before real use.

### Sign-in modes (`AUTH_MODE`)

- `simple`: store code, login ID and PIN only.
- `firebase`: Firebase Auth (email/password and Google). Set `FIREBASE_PROJECT_ID`,
  `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN` and `FIREBASE_APP_ID` in `backend/.env` (the
  browser reads them from `/api/auth/config`). Locally, point `GOOGLE_APPLICATION_CREDENTIALS`
  at a service-account JSON; on Cloud Run the service account is used.
- `both` (recommended): Firebase accounts for everyone, PINs for shared floor phones.

## Memory and reconnects

- **Voice agent:** one Gemini Live session per conversation, with function calling. Our rules engine and the draft, read-back, confirm steps decide what is saved.
- **Conversation memory:** a LangGraph graph (`backend/app/agent/memory.py`) with one thread per worker per store (`store:<store>:employee:<id>`), checkpointed in Postgres (LangGraph's `checkpoints` tables, created on first use).
  - Each finished turn is stored as LangChain messages: what the worker said, each tool call with its result, and the reply.
  - When a thread grows past 30 messages, a `summarize` node condenses the older turns with Gemini, falling back to other models if one is busy.
  - On Linux this uses `AsyncPostgresSaver`. On Windows, psycopg's async mode can't run, so the same tables are used through a thread-backed saver.
- **Briefing at session start:** the agent gets what is true now, read from the database (approvals waiting or decided, shipments on the move, open drafts), plus the memory. The memory is labelled "not proof", so the agent never repeats an unverified number.
- **Reconnects:** if the connection drops, the browser reconnects with `?resume=<session>` and retries for about a minute.
  - The server keeps the same session, so drafts and "isko" still work.
  - If the conversation is recent (`LIVE_RESUME_MINUTES`, default 30), Gemini resumes it using the stored handle.
  - Otherwise a fresh Gemini session starts with the briefing.
- **Turning it off:** set `MEMORY_ENABLED=false`.

## Check it

- `cd backend; .venv\Scripts\python -m pytest` — tool, rules and confirm-flow tests (uses `kaamai_test` DB).
- `cd backend; .venv\Scripts\python -m scripts.live_smoke` — drives the real Gemini Live session with typed
  turns: dispatch order 4521 → read-back → "haan" → committed.

## Deploy to Google Cloud

`infra/deploy.ps1` sets up everything in one region (default `asia-south1`, Mumbai):

| Piece | What runs there |
|---|---|
| Cloud Run service `kaamai` | One container (`Dockerfile`): the API, the `/ws/voice` socket and the built web app, all on one HTTPS origin. Min and max are 1 instance, because live dashboard events fan out in-process. |
| Cloud SQL `kaamai-db` | Postgres 16 for the records, audit log and conversation memory |
| Memorystore `kaamai-redis` | Redis for live voice-session state, reached over the default VPC |
| Cloud Storage `<project>-kaamai-uploads` | Bill photos, mounted into the container at `/mnt/uploads` |
| Secret Manager | `DATABASE_URL`, `GEMINI_API_KEY` (copied from `backend/.env`), `AUTH_SECRET` (generated) |
| Cloud Run job `kaamai-seed` | Migrations and demo data |

```powershell
./infra/deploy.ps1 -Project <your-project-id>
```

Redeploy after a code change:

```powershell
./infra/deploy.ps1 -Project <your-project-id> -Step deploy
```

Reset the demo data, which wipes the database:

```powershell
./infra/deploy.ps1 -Project <your-project-id> -Step seed
```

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

## License

Copyright (c) 2026 Arpan Agrawal. All rights reserved. KaamAI is **not open source**: the code is
public for viewing only, and may not be used, copied, modified or distributed without written
permission. See [LICENSE](LICENSE).
