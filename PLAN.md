# KaamAI — 4-day build & deploy plan

## Context
KaamAI is a voice-first operations agent for MSME warehouses (Hindi / Marathi / English / Hinglish). Sources: `D:\downloads\KaamAI_Idea_Submission.pptx` (11 slides: idea, 20 features in 3 phases, wireframes, tech stack, demo plan) and the "KaamAI – Architecture & Solution Design" doc (6 layers, request flow, tool risk classes, data model, trust model, Cloud Run deployment). `D:\kaamAI` is empty — greenfield, solo builder.

**Goal by end of Day 4:** Phase 1 + Phase 2 complete, Phase 3 in thin form, deployed on Google Cloud Run, demo script working end to end:
*Hinglish dispatch with a mid-sentence correction → a blocked duplicate → a manager approval appearing live on the dashboard.*

## Architecture decisions (locked to keep 4 days realistic)
- **Monorepo** `D:\kaamAI`: `backend/` (Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, Pydantic tool schemas), `frontend/` (Vite + React + TS + Tailwind PWA — Vite over Next.js: a static build served from Cloud Run/Firebase Hosting, no SSR needed), `infra/` (Dockerfiles, `cloudbuild.yaml`, deploy script), `seed/` (SKUs with Hindi/Marathi aliases, stock, orders, sample SOP PDFs).
- **Voice path:** browser mic (WebAudio, 16 kHz PCM via AudioWorklet) → FastAPI WebSocket `/ws/voice` → **Gemini Live API** (`google-genai` SDK, native-audio model) with function declarations → audio back over the same socket. Backend proxies Live so the API key and tools stay server-side.
- **Tool layer:** one registry `backend/app/tools/` — each tool = Pydantic input model + handler + `risk` (low / medium / high) from the doc's table. Every call goes `rules.check() → draft → read-back → commit` (writes only after the `confirm_action` tool is called on a spoken "haan").
- **Rules engine:** declarative YAML (`backend/app/rules/rules.yaml`: max dispatch value, restricted SKUs, approver roles) evaluated by plain Python — the model proposes, code disposes.
- **Data:** Postgres (+ pgvector) for all entities in the doc's data model + `pending_actions`; Redis for session state (current shipment, last txn, pending slots) and idempotency keys.
- **Dashboard:** Server-Sent Events `/events` streamed from an in-process pub/sub fed by the audit log writer.
- **Auth:** Firebase Auth (email/password demo users) with roles `employee` / `manager`; backend verifies ID token.
- **Deploy:** Cloud Run (backend, min-instances=1 during demo to avoid cold-start on the WebSocket), Cloud SQL Postgres (smallest tier, pgvector enabled), Memorystore for Redis (Basic, 1 GB) reached via Cloud Run Direct VPC egress — all-GCP, matching the deck. Budget: $100 hackathon credits; Cloud SQL + Memorystore + Run + Gemini for ~2 weeks is roughly $30–50, so set a billing budget alert at $60 and stop Cloud SQL/Memorystore after judging. Frontend on Firebase Hosting. Secrets in Secret Manager.

## Day-by-day

### Day 1 — Foundations + "speak and it works" (Phase 1 core)
1. No GCP yet (credits not in). Get a free Gemini API key from Google AI Studio — enough for Live API dev. Everything runs locally; code stays cloud-ready (config via env vars, `DATABASE_URL` / `REDIS_URL`, no local-only paths).
2. Scaffold monorepo, `docker-compose.yml` (postgres+pgvector, redis) for local dev.
3. DB models + Alembic migration for Employee, Product(aliases), Inventory, Shipment, Delivery, LedgerEntry, ApprovalTask, AuditEvent, DocumentChunk, PendingAction. Seed script with ~30 SKUs incl. "chawal", "atta", brand nicknames.
4. Gemini Live proxy WebSocket: audio in/out, barge-in (forward client interruption, drop queued audio on `interrupted`). System prompt: persona, language mirroring, read-back policy, "never commit without confirm_action".
5. Tools: `check_stock`, `get_shipment`, `create_shipment` (draft), `update_dispatch_status`, `record_delivery`, `confirm_action`, `cancel_action`. Entity resolution: alias → SKU (exact, then trigram fuzzy).
6. Minimal employee screen: big mic button, live transcript, last-action card.
**Exit check:** locally say "Order 4521 ke 40 cartons Pune dispatch karo" → read-back → "haan" → shipment row + stock reserved. (Features 1, 2, 3, 4, 6, 7, 8, 16.)

### Day 2 — Safe and intelligent (Phase 2)
1. Rules engine + exception detection: duplicate shipment (same order ref open), qty > available, unknown SKU, invalid ledger entry → structured `blocked` result the model speaks.
2. Approvals: over-threshold → `ApprovalTask`, employee told "manager approval pending"; manager approve/reject endpoint resumes or cancels the pending action and pushes a spoken/visible update.
3. Ledger tools `record_payment`, `record_expense`; shipment commit auto-writes linked ledger entry.
4. Multi-step orchestration: plan executed inside one DB transaction with idempotency key; partial failure rolls back.
5. Voice correction: Redis session state re-injected each turn; `amend_pending_action` tool so "iska quantity 35 kar do" edits the draft.
6. Confidence gate: tool args carry `uncertain_fields`; system prompt + server check force one clarifying question.
7. Audit writer on every tool call → SSE stream. Manager dashboard: live activity feed, approval queue, today's shipments/stock.
**Exit check:** demo script runs fully on localhost. (Features 5, 9–14, 18.)

### Day 3 — Phase 3 lite + deploy early
1. Morning: **GCP setup + deploy first** (credits should be in by now; if not, see fallback below) — create project, link billing, budget alert, enable Run / SQL / Memorystore / Secret Manager / Artifact Registry / Cloud Build, Firebase project. Start Cloud SQL and Memorystore creation first (10–15 min each), meanwhile Dockerfile, Cloud Build → Artifact Registry → Cloud Run; Cloud SQL via connector, run migrations + seed as a Cloud Run job; Firebase Hosting for frontend; HTTPS WebSocket verified from a phone on mobile data.
2. Firebase Auth + role guard (employee vs manager screens).
3. SOP RAG (15): upload 2–3 PDFs → chunk → Gemini embeddings → pgvector; `search_sops` tool answers with source citation, refuses when no hit.
4. Undo (17): `undo_transaction` = compensating entries (restock, reverse ledger), manager role only, logged.
5. Noise (19): browser `noiseSuppression/echoCancellation` constraints + push-to-talk toggle + "say again" on low confidence.
6. Analytics (20): one dashboard panel — commands/day, blocked vs committed, approvals, top SKUs (SQL views).
**Exit check:** full demo works on the deployed URL from a phone.

### Day 4 — Harden, test, demo
1. Test pass: pytest for rules engine, tool handlers, transaction rollback, idempotency; scripted voice tests by replaying recorded WAVs (Hindi, Marathi, Hinglish, noisy) through the WS endpoint.
2. Latency tuning: regional deploy (asia-south1 Mumbai), min-instances=1, stream audio chunks ≤100 ms.
3. Failure UX: WS reconnect, Live session resumption, clear error voice lines.
4. Polish UI to match deck wireframes (slide 6), PWA manifest/install.
5. Freeze by mid-day; rehearse demo 3×; record a backup demo video; README with architecture diagram + run/deploy steps; cost note from GCP calculator.

## If credits still haven't arrived on Day 3
Keep building locally and demo from a laptop over an HTTPS tunnel (cloudflared) so the phone mic works; Dockerfiles and `cloudbuild.yaml` are ready, so the Cloud Run deploy is ~1 hour whenever credits land. Firebase Auth runs on the free plan, so it doesn't wait on credits.

## Cut lines if behind schedule
Drop in this order: analytics panel → undo → Firebase Auth (use a role switcher) → RAG. Never cut: read-back, rules/duplicate block, approval flow, live dashboard — they are the demo.

## Critical files (to be created)
- `backend/app/voice/live_proxy.py` — Gemini Live session, WS bridge, barge-in
- `backend/app/tools/registry.py` + one module per tool group (shipment, inventory, delivery, ledger, knowledge, approval)
- `backend/app/rules/engine.py`, `rules.yaml`
- `backend/app/agent/system_prompt.md`, `session_state.py` (Redis)
- `backend/app/audit/log.py`, `events.py` (SSE)
- `frontend/src/pages/Floor.tsx`, `Dashboard.tsx`, `audio/worklet.ts`
- `infra/Dockerfile`, `infra/cloudbuild.yaml`, `infra/deploy.ps1`

## Verification
- Local: `docker compose up`, `pytest backend`, run demo script by voice in the browser.
- Deployed: open Firebase Hosting URL on a phone, run the three-beat demo script; check Cloud Run logs and the dashboard show every tool call, the blocked duplicate and the approval.

## Needs from you before Day 1
Day 1: Gemini API key from AI Studio, Docker Desktop running; 2–3 sample SOP PDFs (or I generate them). Day 3: GCP project with the hackathon credits applied.
