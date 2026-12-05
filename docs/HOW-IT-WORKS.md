# How KaamAI works, end to end

This guide explains every feature in KaamAI: what it does for the user, how it is built, and
where the code is. Read it top to bottom once. After that, use it as a map. The
[README](../README.md) covers running the app and deploying it. [EVALUATION.md](EVALUATION.md)
has the measured accuracy, latency and cost, and [DEMO.md](DEMO.md) has the demo script.

---

## 1. The idea in one paragraph

Workers in small Indian warehouses and kirana wholesalers write dispatches, receipts and
payments in paper registers, often late and often wrong. KaamAI lets them **say** it instead,
in Hindi, Marathi, English or Hinglish, over a phone, on a noisy loading dock. The AI
understands the request, checks the stock and the business rules, **reads the action back**,
and saves it only after the worker says a clear **"haan"**. Managers watch all of this live on
a desk. They approve what is over the limits and look at money, stock, reorders and insights.

The idea behind every design choice: **the model proposes, code decides.** Gemini works out
*what* the worker wants. Plain, tested Python decides *whether it is allowed* and does the
writing.

---

## 2. The big picture


![Architecture: phone and desk talk to one FastAPI container on Cloud Run, which uses Gemini, Postgres, Redis and Cloud Storage](img/architecture.svg)
```
 Phone / tablet (React)                      Cloud Run container (FastAPI)                  Google
 ┌──────────────────────┐   /ws/voice    ┌─────────────────────────────────────┐      ┌──────────────┐
 │ Floor screen          │◀─────────────▶│ voice/live_proxy.py                  │◀────▶│ Gemini Live  │
 │  mic 16 kHz PCM  ───▶ │  audio + JSON │  • bridges audio both ways           │      │ (voice+tools)│
 │  ◀── 24 kHz speech    │               │  • runs tool calls ──▶ tools/*       │      └──────────────┘
 │  camera frames ───▶   │               │                         │            │      ┌──────────────┐
 └──────────────────────┘               │   rules/engine.py ◀──────┤            │      │ Gemini text  │
 ┌──────────────────────┐   REST + SSE   │   tools/pending.py (draft→confirm)   │◀────▶│ & vision     │
 │ Manager desk          │◀─────────────▶│ api/routes.py, api/team.py, api/ui.py│      │ (llm.py)     │
 │  live feed (SSE)      │  /api/events  │ events.py (live feed, Redis pub/sub) │      └──────────────┘
 └──────────────────────┘               │ auth.py, tenancy.py, permissions.py  │      ┌──────────────┐
                                         └───────┬───────────────┬──────────────┘      │ Translation, │
                                                 │               │                     │ Firebase Auth│
                                         ┌───────▼─────┐  ┌──────▼──────┐              └──────────────┘
                                         │ Postgres 16 │  │ Redis 7     │
                                         │ records,    │  │ session     │
                                         │ audit, LLM  │  │ state, event│
                                         │ memory      │  │ bus         │
                                         └─────────────┘  └─────────────┘
```

| Layer | Technology | Where |
|---|---|---|
| Web app | React 19, TypeScript, Vite, Tailwind v4, a small custom router | `frontend/src/` |
| API and voice socket | Python 3.12, FastAPI, async SQLAlchemy 2, Pydantic | `backend/app/` |
| Voice AI | Gemini Live (`gemini-3.1-flash-live-preview`) with function calling, through the `google-genai` SDK | `voice/live_proxy.py` |
| Text and photo AI | Gemini flash / flash-lite, a model list for each kind of job | `llm.py` |
| Conversation memory | LangGraph with Postgres checkpoints | `agent/memory.py` |
| Database | Postgres 16 (pgvector for SOP search), Alembic migrations `0001`–`0008` | `models.py`, `alembic/` |
| Fast state and events | Redis: voice session state plus pub/sub across instances | `session_state.py`, `events.py` |
| Sign-in | Firebase Auth (Google or email) and/or store code + login ID + PIN | `auth.py`, `frontend/src/auth.tsx` |
| Hosting | Cloud Run, Cloud SQL, Memorystore, Cloud Storage, Secret Manager (asia-south1) | `infra/deploy.ps1`, `Dockerfile` |

There is **one container**. It serves the API, the voice WebSocket and the built web app on a
single HTTPS origin, so there are no CORS or cookie problems on phones.

---

## 3. The core loop: speak → read back → "haan" → saved

This is the heart of the product. Everything else builds on it.

![The core loop: worker speaks, Gemini calls a tool, the rules engine checks it, a draft is read back, the worker says haan, the server checks the words, and it is saved](img/core-loop.svg)

### 3.1 Audio in and out (`frontend/src/audio.ts`, `useVoice.ts`, `backend/app/voice/live_proxy.py`)

1. The browser captures the mic with `noiseSuppression` and `echoCancellation`. An
   AudioWorklet turns it into **16 kHz mono PCM16**, sent as binary frames over `/ws/voice`.
2. The backend opens **one Gemini Live session per conversation** and forwards the audio.
   The API key and the tools never reach the browser.
3. Gemini answers with **24 kHz PCM16** speech. The browser plays it, and text events
   (`transcript`, `tool_call`, `tool_result`, `pending_action`, `interrupted`,
   `turn_complete`, `ready`, `error`) drive the screen.
4. **Two mic modes:**
   - *Hands-free*: Gemini detects the end of the turn after a pause (`VOICE_SILENCE_MS`, 600 ms).
   - *Hold-to-talk*: releasing the button ends the turn at once. This is faster and better in
     loud noise.
5. **Barge-in:** if the worker talks over the AI, Gemini sends `interrupted` and the browser
   drops its queued audio at once (measured at 240–370 ms).
6. A typed text box works as a fallback (`{"type":"text"}`).

### 3.2 Tools (`backend/app/tools/`)

Gemini can only act by calling **typed tools**. Each tool is registered with
`@tool(name, description, InputModel, risk)` in `tools/registry.py`. It has:

- a **Pydantic input model**, which becomes the JSON schema Gemini sees;
- a **risk class** (low / medium / high);
- an async handler that runs inside one DB transaction. Every call is validated, checked
  against the caller's permissions, written to `audit_events` and published to the live feed.

| Group | Tools | File |
|---|---|---|
| Look-ups (run at once) | `check_stock`, `get_order`, `get_shipment`, `get_balance`, `get_money_owed`, `get_payable`, `get_last_price`, `get_profit`, `get_today_summary`, `get_low_stock`, `get_pending_approvals`, `get_reorder_suggestions`, `search_sops` | `inventory.py`, `orders.py`, `shipment.py`, `ledger.py`, `purchases.py`, `reports.py`, `sops.py` |
| Writes (drafted only) | `create_shipment`, `update_dispatch_status`, `record_delivery`, `create_order`, `receive_stock`, `record_payment`, `record_expense`, `pay_supplier`, `undo_transaction` | same, plus `undo.py` |
| Draft control | `confirm_action`, `cancel_action`, `amend_pending_action` | `actions.py` |
| Camera | `look_and_count`, `report_damage` | `vision.py` |

**Hearing uncertainty:** every write tool takes `uncertain_fields` (`WriteArgs`). If Gemini
says it isn't sure it heard the quantity, nothing is drafted, and the AI must ask again.

**Entity resolution** (`resolve.py`): floor words like "chawal", "parle wala" and "तांदूळ" map to one
product. It tries an exact alias first, then a fuzzy match (rapidfuzz). Seeded products carry
Hindi and Marathi aliases.

### 3.3 Draft → read-back → confirm (`tools/pending.py`, `confirm.py`, `tools/actions.py`)

Write tools **never change business data**. Instead:

1. `draft()` runs the **rules engine** (section 4). The result is one of:
   - `block`: the AI gets a reason to say aloud, and nothing is saved.
   - `approval`: the draft will go to a manager.
   - `allow`.
2. If it is not blocked, a `PendingAction` row is created with a human summary ("Order 4521:
   45 cartons Glucose Biscuits to Pune… Rs 21,600"). The tool returns that summary, and the AI
   **reads it back**.
3. **Corrections:** a new draft for the same thing in the same turn replaces the old one. That is
   how "40… nahi, 45" works. `amend_pending_action` edits a draft ("isko 35 kar do"). Drafts
   made in one turn form a **batch** ("dispatch karo aur payment bhi likho") and are confirmed
   together in one transaction.
4. When the worker answers, Gemini calls `confirm_action`. **The server double-checks the
   worker's actual words** (`STRICT_CONFIRM`). `confirm.is_affirmative()` reads the live
   transcript of the worker's latest turn:
   - It must contain a yes word ("haan", "ho", "theek", "kar do", "हाँ", "होय"…).
   - It must contain no no-word ("nahi", "ruko", "नको"…).

   Even if the model "decides" to confirm, a "nahi" can't save anything.
5. On confirm, the action's **executor** (`@executor(kind)`) runs inside one transaction. For
   example: create the shipment, reserve stock, write the linked ledger entry. Then the
   `pending_action` event is sent with status `committed`.

**Session state** (`session_state.py`, Redis) keeps the turn counter, the last shipment and
the last pending action. That lets "isko deliver mark karo" ("mark this one delivered") find
the right shipment.

### 3.4 Language (`agent/language.py`, `agent/system_prompt.md`)

- The voice model tends to drift: once it has spoken Hindi, it keeps answering in Hindi. So code
  detects the language of each worker turn from word lists (instant and predictable).
- Every tool result carries `reply_language`, so the read-back is spoken in the worker's own
  language.
- The system prompt sets the persona, the read-back policy, "never commit without
  `confirm_action`", and how to speak rupees (`money.inr()` → "Rs 1,78,000", Indian grouping).

---

## 4. Safety: rules, approvals, undo, audit

### 4.1 Rules engine (`rules/engine.py`, `rules/rules.yaml`)

`evaluate(db, kind, payload, member)` is deterministic Python. It returns **allow**,
**approval** or **block**, with a reason the AI says aloud.

| Action | Blocked when | Needs approval when |
|---|---|---|
| Any | the caller's position lacks the permission (`not_permitted`) | — |
| Shipment | duplicate (same order + same items within 30 min), item not on the order, order already fully shipped, more than the order has left | value above the dispatch limit (Rs 50,000 by default); restricted SKU (ghee, milk powder) |
| Payment received | amount ≤ 0; more than the party owes | above the payment limit |
| Expense | amount ≤ 0; unknown category | above the expense limit |
| Receive stock | quantity or rate ≤ 0 | rate more than 10% above or 30% below the last purchase (likely a typo); buying at or above the selling price; total above the receive limit |
| Supplier payment | amount ≤ 0; more than we owe | above the limit |
| New customer order | quantity ≤ 0 | always for floor staff (`orders_need_approval`) |

**Limits are layered:** position limits override store settings, which override `rules.yaml`.

### 4.2 Approvals (`approvals.py`, desk Overview)

- An over-limit draft creates an `ApprovalTask`, and the worker hears "manager approval
  pending".
- The task appears **live** on the desk. Approving runs the **same executor** a confirm would,
  after **re-checking the rules** (the stock may have moved).
- Approving and rejecting are both reported **by voice** to the worker if they are still
  connected.
- `approve_up_to` caps what each approver may approve.

### 4.3 Undo (`tools/undo.py`)

Undo is for managers only, within `undo_window_days` (7). Nothing is deleted:

- stock moves back;
- ledger entries are reversed by new entries that point at the originals;
- the audit log keeps both.

### 4.4 Audit and the live feed (`models.AuditEvent`, `events.py`, `/api/events`)

- Every tool call, draft, commit, block and decision is written to `audit_events`.
- Each event is also published to a live **Server-Sent Events** stream. Every event is stamped
  with its store, and each listener hears only its own store.
- **Across instances:**
  - Each instance delivers an event to its own listeners first.
  - It then shares the event over **Redis pub/sub** (`kaam:events`), so desks connected to other
    Cloud Run instances see it too.
  - Each live voice call registers which instance holds it (`kaam:live:<session>`). A manager's
    decision taken on instance B is sent to instance A on that instance's own channel
    (`kaam:to:<instance>`) and spoken there. Closing calls when access is removed uses
    `kaam:kick`.

![Two Cloud Run instances: A holds the voice call, B serves the desk; events and the manager's decision travel between them over Redis pub/sub](img/scaling.svg)


---

## 5. Stores, people, permissions, sign-in


![Every request: who is it, which store, still a member, position permissions, store filter; and rupee limits layered position over store over rules.yaml](img/access.svg)
### 5.1 Many stores, kept apart by construction (`tenancy.py`)

- Every business table uses the `StoreScoped` mixin (`store_id`).
- The current store sits in a **context variable** for the request or voice session.
  SQLAlchemy adds `WHERE store_id = …` to **every** ORM select, update and delete on those
  tables, and stamps new rows with it.
- **It fails closed:** touching a scoped table with no store set raises an error. Seeding and
  migrations opt out explicitly with `unscoped()`.
- `tests/test_isolation.py` seeds two stores with the same SKUs and order numbers, and checks
  that neither side can see the other.

### 5.2 Positions and permissions (`permissions.py`, `api/team.py`, `frontend/src/team.tsx`)

**Fixed permissions:**

| Area | Permissions |
|---|---|
| Floor work | dispatch, deliver, receive stock, create order |
| Money | record payment, record expense, pay supplier, see money, see costs |
| Approvals | approve, undo |
| Running the store | manage team, manage positions, manage store |

**Positions:**

- A store starts with **Owner, Manager and Floor worker**.
- Supervisor, Accountant and Driver are presets one tap away. The owner can also build their own.
- Each position has rupee limits. `TOOL_PERMISSION` maps each tool to the permission it needs,
  so the voice agent obeys the same rules as the screens.

**Guardrails:**

- A store always keeps an owner.
- Only an owner hands out owner powers.
- Nobody can change their own access.
- Every change is audited.
- Removing someone's access takes effect on their next request and **closes their open voice
  call**.

### 5.3 Getting people in (`onboarding.tsx`, `api/team.py`)

- **Owner:** signs in, then `/start` sets up the store name and city, the floor language and an
  optional sample catalogue.
- **QR poster or 6-letter store code:** opens `/join/<code>`. The person signs in and asks to
  join, and a manager lets them in and picks their position.
- **Invite link:** one-time, valid for 7 days, with a "Share on WhatsApp" button.
- **Shared floor phones:** login ID + PIN. PINs are hashed with PBKDF2, and the token lasts one
  shift and is tied to its store.

### 5.4 Sign-in (`auth.py`)

`AUTH_MODE` is `simple` (PIN), `firebase` (Google or email) or `both`:

- The token says **who** the person is.
- The store comes from the `X-Store` header (or `?store=` on the socket and the feed).
- **Membership is checked on every request.** IDs sent by the browser are never trusted on
  their own.

---

## 6. Business features

### 6.1 Orders, shipments, deliveries (`tools/orders.py`, `tools/shipment.py`)

**The flow:** sales order → shipment (reserves stock, writes a receivable) → dispatched → delivered,
failed or partly delivered.

- An order number is allocated only when the order is actually **saved**, so the AI can never
  quote a number for an order that doesn't exist.
- Orders taken by floor staff always need a manager.

### 6.2 Buying stock and bills (`tools/purchases.py`, `bills.py`)

- `receive_stock` records the rate, compares it with the last purchase, updates the
  **average cost** (used for profit) and tracks what we owe the supplier.
- **Bill photo:** Gemini vision reads the supplier, bill number and lines, and matches each line
  to a product. The result only **prefills** the receive form. Nothing is saved until the person
  confirms. Photos are stored as `Attachment`s (Cloud Storage in production).

### 6.3 Money and profit (`tools/ledger.py`, `pnl.py`)

- **Ledger:** payments received, expenses, supplier payments, receivables and payables.
- **Profit & loss:** sales at the price charged, minus cost of goods at the average cost when
  they left, minus expenses. Periods follow IST, so "today" means today in the warehouse.

### 6.4 SOP answers (`knowledge.py`, `tools/sops.py`, `seed/sops/*.md`)

- SOP documents are split into passages and embedded with `gemini-embedding-001` into pgvector.
- `search_sops` answers **only from those passages, and names the source**. If nothing is close
  enough, it says so instead of guessing.

### 6.5 Camera check (`tools/vision.py`, `frontend/src/camera.tsx`)

- While the camera is on, the browser sends about one JPEG frame a second over the voice
  socket, so Gemini Live *sees* the goods.
- `look_and_count` takes the latest frame and asks **two vision models in parallel** to count:
  - If they agree (within 5% or 1 unit), the count is reported with "sure".
  - If not, both numbers are reported and the AI says "count again".
- `report_damage` records a damage note.
- **Neither tool changes stock or money.** The photo is kept as evidence, the count is compared
  with the order or read-back, and any fix goes through the usual draft → confirm.

### 6.6 Paper register import (`importer.py`, `frontend/src/importer.tsx`)

1. Photograph the old **stock register** or **khata** (up to 10 pages).
2. **Gemini reads each page in parallel** (up to 4 at a time). A page that fails is shown as
   "Page N could not be read", and the import continues.
3. Each row is matched to a product or party. The person checks **every row**.
4. Only then does one transaction save it:
   - a stock register sets each product's stock (and its cost, if we had none);
   - a khata sets opening balances.

   One audit entry points back at the photos.

### 6.7 Smart reorder (`reorder.py`, `rules/festivals.yaml`, `frontend/src/reorder.tsx`)

1. **Numbers in code:** sales over the last 28 days, stock on hand, what is already on order, the
   last supplier and rate, and the lead time. The base quantity covers the lead time plus two
   weeks.
2. **Gemini (reason tier) adjusts:** with the festival calendar, the city and Google Search, it
   may raise or lower a quantity with a one-line reason ("Ganpati in 9 days"). The change is
   **clamped between none and twice the base**.
   Large catalogues are split by supplier and planned in parallel (up to 3 calls at a time).
3. A person approves each purchase order. Sending it to the supplier is their job.
4. The page shows which model planned it.

### 6.8 Insights and analytics (`analytics.py`, `/api/analytics`, desk Insights)

The audit log is aggregated into:

- commands per day, saved versus blocked;
- voice versus tap;
- the reasons for blocks;
- the top products moved.

The charts use violet for saved and red for blocked, a pair that passed the colour-blindness
check.

### 6.9 Screens in English, Hindi, Marathi (`translate.py`, `glossary.py`, `frontend/src/i18n.tsx`)

1. Short, common labels come from a **hand-picked glossary**, because machine translation gets
   "Store" and "PIN" wrong.
2. Longer text goes to **Google Cloud Translation v3**. Results are cached in memory and in the
   `translations` table, so each phrase is translated once for everyone.

### 6.10 Light and dark (`frontend/src/theme.tsx`, `index.css`)

Design tokens (hazard yellow, ink, floor grey, paper, stamp violet, go green, hold red) have
light and dark values. The theme switch is on every screen.

---

## 7. Memory and reconnects (`agent/memory.py`, `agent/checkpoint.py`)

- **The graph:** one LangGraph **thread per worker per store**, checkpointed in Postgres.

  ```
  record turn → remember → (END | summarize when > 30 messages → END)
  ```

- **What it stores:** each turn as LangChain messages (what was said, the tool calls with their
  results, the reply), a rolling summary written by a **lite** model, and the Gemini Live
  **resumption handle**.
- **Briefing at session start:** what is true now, from the database (approvals waiting or
  decided, shipments on the move, open drafts), plus the memory, labelled "not proof" so the
  agent never repeats an unchecked number.
- **Reconnects:** a dropped socket reconnects with `?resume=<session>` and retries for about a
  minute. The same server session continues, so drafts and "isko" still work.
  - Within `LIVE_RESUME_MINUTES` (30), Gemini resumes the conversation from the handle.
  - Otherwise a fresh session starts with the briefing.
  - Gemini's `go_away` message triggers the same reconnect.
- On Windows, psycopg async can't run, so a thread-backed saver uses the same tables.

---

## 8. Models and cost (`llm.py`, `config.py`)

| Job | Setting | Models, tried in order |
|---|---|---|
| Live voice | `GEMINI_LIVE_MODEL` | `gemini-3.1-flash-live-preview`, minimal thinking for speed |
| Conversation notes | `GEMINI_MODELS_LITE` | flash-lite models, then flash |
| Bills, registers, camera | `GEMINI_MODELS_VISION` | `gemini-3.5-flash`, then fallbacks |
| Reorder planning | `GEMINI_MODELS_REASON` | `gemini-3.8-flash`, then `gemini-3.5-flash` |
| SOP embeddings | `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` |

- `llm.generate(tier, …)` moves on to the next model after a 429, 500 or 503.
- A model that answers 429 (quota) is skipped for 10 minutes. This is a per-model circuit
  breaker.
- **Measured cost:** about **Rs 6.50 per voice shipment** (Rs 3.96 Gemini + Rs 2.53
  infrastructure at 150 shipments a day). See [EVALUATION.md](EVALUATION.md#cost).

---

### 8.1 AI credits (`credits.py`)

Each store has AI credits, so Gemini spend is limited per store.

- **Free trial:** a new store gets 500 credits that end after 14 days (`credit_trial`, `credit_trial_days`).
- **Top-ups:** added credits never expire. Until online payments arrive, an admin adds them with
  `python -m app.credits grant <STORE_CODE> <credits> --note "..."` (a negative number takes some away).
- **Prices** (`credit_prices`): a voice reply 1, a camera count or damage photo 2, a bill reading 2, a register
  page 1, a Gemini reorder plan 5. Taps, typing, approvals and desk pages are free.
- **Charged after success:** `ensure()` runs before an AI action and `spend()` after it works, so a failed
  reading costs nothing. The trial is used first. Every change is a row in `credit_ledger`.
- **Running out:** the balance may go 50 below zero (`credit_grace`) so a shift isn't cut off mid-dispatch.
  Then AI pauses: voice calls are refused (or end after one spoken line), photo reading returns 402, and
  the desk and floor say so. Work by hand keeps saving.
- **Reorder:** a Gemini look is reused for 6 hours, so opening the page again costs nothing.
- **The desk:** the AI credits page shows the balance, trial days left, prices, 14 days of use and recent
  changes; a banner warns when credits are low, the trial is ending, or AI is paused.

---

## 9. The web app (`frontend/src/`)

| Route | Screen | Main files |
|---|---|---|
| `/` | Public homepage (signed out) or your home page | `Home.tsx`, `DeskDemo.tsx` |
| `/login` | Google, email, or store code + PIN | `Login.tsx`, `auth.tsx`, `firebase.ts` |
| `/start`, `/join/:code`, `/invite/:token`, `/stores` | Onboarding and store switching | `onboarding.tsx`, `store.tsx` |
| `/employee/talk` | **Floor screen**: big mic, status, transcript, read-back card (draft / committed / cancelled / blocked), camera, typed fallback | `App.tsx`, `voice-ui.tsx`, `useVoice.ts`, `audio.ts`, `camera.tsx` |
| `/employee/shipments`, `/employee/stock` | Lists for the floor | `pages.tsx`, `stockwatch.tsx` |
| `/manager/overview` | Live feed, approval queue, today's totals, "Ask the desk" | `Desk.tsx`, `ask.tsx` |
| `/manager/money`, `stock`, `reorder`, `import`, `insights`, `policies`, `team`, `store` | Desk pages, each gated by its own permission | `Desk.tsx`, `sheets.tsx`, `reorder.tsx`, `importer.tsx`, `team.tsx` |

- **Router:** `router.tsx` is a small history-based router. `?next=` only accepts same-site paths.
- **Shared UI:** `ui.tsx` holds buttons, stamps and cards.
- **Layout:** the desk has a sidebar on wide screens and tabs on phones.

### The homepage (`Home.tsx`)

- **Hero:** a phone mockup playing `public/home/floor-call.mp4`, a **real 39 s recorded call**
  (more on how it was made below). It plays muted on a loop, and the Sound button replays it with
  audio. Under reduced motion it doesn't autoplay. If the video fails, the drawn version is shown
  instead.
- **Rest of the page:** feature sections with stock photos, and a laptop mockup holding
  **`DeskDemo.tsx`**, an interactive desk on **sample data only** (nothing is saved). It has
  live floor events, Approve and Reject, Ask, Money, Stock, Reorder, Insights and Team.

---

## 10. Infrastructure (`infra/deploy.ps1`, `Dockerfile`, `docker-compose.yml`)

| Piece | Setting |
|---|---|
| Cloud Run `kaamai` | min 1 / max 5 instances, 1 CPU, 1 GiB, concurrency 40, 3600 s timeout (long voice calls), CPU boost, session affinity |
| Cloud SQL `kaamai-db` | Postgres 16, db-g1-small (50 connections; pool 4 + overflow 2 per instance keeps 5 instances under it) |
| Memorystore `kaamai-redis` | Redis 7, basic, 1 GB, over the VPC |
| Cloud Storage | uploads bucket mounted at `/mnt/uploads` |
| Secret Manager | `DATABASE_URL`, `GEMINI_API_KEY`, `AUTH_SECRET` |
| Cloud Run job `kaamai-seed` | migrations and demo data |

- **Scaling out:** the app is stateless across instances:
  - voice state is in Redis;
  - memory and resumption handles are in Postgres;
  - live events and approvals cross instances over Redis pub/sub.
- **Caching:** hashed web assets are served with a one-year immutable cache, and `index.html`
  with `no-cache`.
- **Local setup:** `docker compose up -d` gives Postgres on 5433 (including the `kaamai_test`
  database) and Redis on 6380.

---

## 11. Testing and evaluation

- **Unit and integration tests** (`backend/tests/`, about 150 tests, run against `kaamai_test`):
  - rules and confirm flow;
  - orders, purchases, reports;
  - store isolation, team and auth;
  - translation, language detection, memory;
  - the cross-instance event bus;
  - the LLM fallback and breaker;
  - importer and vision.
- **`scripts/live_smoke.py`:** drives a real Gemini Live session with typed turns (dispatch →
  read-back → "haan" → committed).
- **Voice bench** (`backend/bench/`):
  - Synthetic Gemini voices in four languages are streamed into the real `/ws/voice`.
  - A seeded dock-noise generator mixes them from quiet down to 0 dB SNR.
  - It covers hands-free and push-to-talk, and measures accuracy, latency, barge-in and cost.
  - Results are in `bench/results/`, with the write-up in [EVALUATION.md](EVALUATION.md).
- **Headline results:**
  - 30 of 32 hands-free runs in noise were exactly right, and every miss stopped safely at a
    read-back.
  - First reply audio arrived in about 2.1 s (p50), or 1.8 s with push-to-talk.

---

## 12. The homepage film (`media/floor-demo/`)

The hero video is **not** a mock-up animation of made-up events. It was made like this:

1. **Record a real run.** `recording/record.py` starts the bench server on the **test
   database**. It streams cached Hinglish clips into `/ws/voice` and saves every event
   (`events.json`) and every chunk of Gemini's spoken reply with its play time.
2. **Build the film.** `recording/build.py`:
   - mixes the worker's clips and the reply audio into `assets/conversation.wav` at their real
     times;
   - computes a loudness envelope for the mic ring;
   - fills `floor.template.html` with the transcript bubbles, the read-back card, the DISPATCHED
     stamp at the real commit time and the HOLD card for the blocked duplicate.
3. **Render.** HyperFrames (HTML + GSAP, rendered frame by frame) produces a 600×1200, 39.4 s,
   2 MB MP4.

Nothing is sped up or reordered. Edit it in the HyperFrames desktop app (`npx hyperframes open
media/floor-demo`), or re-run `build.py` and render.

---

## 13. One command, traced through every layer

*"Order 4521 ke 40 cartons Pune dispatch karo… nahi, 45"* → *"haan"*:

1. **Floor screen:** the mic streams PCM to `/ws/voice`. `auth.py` has already checked the
   token, the store and the membership, and `tenancy` pins the store for the session.
2. **`live_proxy`:** forwards the audio to Gemini Live. The transcript events show the worker's
   bubble.
3. **Gemini calls `create_shipment`** (order 4521, 40 cartons), then again with 45 in the same turn.
   The second draft replaces the first.
4. **Rules engine:** permission ok, not a duplicate, on the order, quantity within what is left,
   value Rs 21,600 under the Rs 50,000 limit → **allow**.
5. **A `PendingAction` draft is saved.** The tool result carries the summary and
   `reply_language`. Gemini reads it back in Hinglish, and the card shows "Waiting for haan".
6. **The worker says "haan".** Gemini calls `confirm_action`, and `confirm.is_affirmative()`
   checks the transcript.
7. **The executor runs** in one transaction: shipment 1 created, stock reserved, ledger written,
   audit row written. A `committed` event goes to the floor screen (stamp) and, through
   `events.py` and Redis, to every desk of that store.
8. **Memory:** LangGraph records the turn for this worker. Redis notes "last shipment = 1".
9. **Repeat.** If the worker asks for the same dispatch again, the rules engine blocks it as
   `duplicate`. The AI explains why, and the desk feed shows the block.

---

## 14. How it was built (commit history)

| Commit | What arrived |
|---|---|
| `5536af1` Day 1 | Voice core: the Gemini Live bridge, tools, draft → read-back → confirm, floor screen |
| `93a4975` Day 2–3 | Ops tools (ledger, purchases, reports, SOPs, undo), manager desk, sign-in, orders, conversation memory |
| `604ffad` | Cloud Run deploy, Firebase sign-up, replies in the worker's language, evaluation bench |
| `890d8b3` | Many stores: owners, positions with limits, join by QR or invite |
| `d3dcb4e` | Screens in English, Hindi and Marathi (Cloud Translation plus glossary) |
| `20ce85a` | Camera check, paper register import, smart reorder |
| `3519d4e` | Desk sidebar, light and dark screens |
| `f618b36` | Scaling across instances (Redis event bus), a Gemini model per job, parallel calls |
| *(not committed yet)* | Public homepage with the real-call video and the interactive sample desk |

---

## 15. Where to start reading the code

1. `backend/app/tools/registry.py` → `tools/pending.py` → `rules/engine.py` → `confirm.py`: the
   safety core.
2. `backend/app/voice/live_proxy.py`: how voice, tools and memory meet.
3. `backend/app/tenancy.py`, `auth.py`, `permissions.py`: who may do what, where.
4. `frontend/src/useVoice.ts` → `App.tsx` → `voice-ui.tsx`: the floor screen.
5. `frontend/src/Desk.tsx`: the manager desk.
