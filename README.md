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

## Sign-in

Every page and API call needs a signed-in user; the server works out who you are from the
token (an employee id sent by the browser is ignored). Floor staff use `/employee/talk`,
`/employee/shipments`, `/employee/stock`; managers also get `/manager/overview`, `/money`,
`/stock`, `/insights`, `/policies`. Employees can't open manager pages or call manager APIs.

**Simple mode (default, `AUTH_MODE=simple`)**: login ID + PIN. PINs are stored hashed
(PBKDF2); the server signs a token valid for one shift (`TOKEN_HOURS`, default 12) with
`AUTH_SECRET`, which must be a long random value outside development.
Demo logins are defined in `backend/seed/seed.py` (`EMPLOYEES`): two floor staff and one
manager. Change or remove them before real use.

**Firebase mode (`AUTH_MODE=firebase`)**: email/password through Firebase Auth.

1. Firebase console: create (or reuse your GCP) project, then Authentication > Sign-in method >
   enable **Email/Password**. Add a user for each employee; the email must match
   `employees.email` (the demo seed uses `@example.com` addresses; set real ones).
2. Project settings > Your apps > add a **Web app**; copy `frontend/.env.example` to
   `frontend/.env.local` and fill the `VITE_FIREBASE_*` values. Rebuild the frontend.
3. Server `.env`: `AUTH_MODE=firebase`, `FIREBASE_PROJECT_ID=<project id>`. For Google
   credentials, locally set `GOOGLE_APPLICATION_CREDENTIALS` to a service-account JSON
   (Project settings > Service accounts); on Cloud Run the service account is used automatically.
4. On first sign-in the server links the Firebase user to the employee by email.

## Memory and reconnects

- **Voice agent:** one Gemini Live session per conversation, with function calling. Our rules engine and the draft, read-back, confirm steps decide what is saved.
- **Conversation memory:** a LangGraph graph (`backend/app/agent/memory.py`) with one thread per worker (`employee:<id>`), checkpointed in Postgres (LangGraph's `checkpoints` tables, created on first use).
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
