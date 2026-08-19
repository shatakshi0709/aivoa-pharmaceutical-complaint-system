# AIVOA Complaint System

## A. Project purpose

An AI-assisted Customer Complaint Management System for pharmaceutical API
(Active Pharmaceutical Ingredient) and FDF (Finished Dosage Form)
manufacturing, built around a real Quality Management System (QMS) complaint
workflow: log a complaint (by hand or from a PDF), get AI-assisted triage,
have a human QA reviewer verify and commit it, and keep a durable,
queryable record of everything that happened.

## B. Problem statement

Pharmaceutical QMS complaint intake is manual and slow: a reviewer reads a
customer email or scanned PDF, retypes the same fields onto a form, decides
on a category/severity/risk assessment from experience, and — often with no
system-level record — recommends a next action. Two things make this risky:
data entry errors from manual retyping, and no auditable trail of who
decided what and when. This system keeps the human decision-making (nothing
here auto-approves a complaint) but removes the manual retyping and adds a
durable audit/ledger trail the old process never had.

> **AI output is advisory and does not constitute a final regulatory
> decision.** Every AI suggestion must be reviewed and explicitly accepted,
> modified, or rejected by an authenticated QA reviewer before a complaint
> can be committed.

## C. Architecture

```
                         ┌─────────────────────────┐
   React + Redux  ────►  │   FastAPI (backend/app)  │
   (frontend/src)        │                          │
                         │  routes/  → services/    │
                         │              │            │
                         │              ▼            │
                         │        app/ai/ (LangGraph │
                         │        + Groq provider)   │
                         └──────────────┬───────────┘
                                        │
                                        ▼
                              PostgreSQL (Docker)
                     complaints, ai_analyses, documents,
                     copilot_messages, audit_events,
                     qms_ledger_entries, users
```

Every backend route delegates to a `services/` function; the AI package
(`app/ai/`) is only ever called from `app/services/ai_service.py` and
`app/services/copilot_service.py` — nothing else touches Groq or LangGraph
directly. The frontend never talks to Postgres or Groq directly, only to the
FastAPI JSON API.

## D. Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Redux Toolkit, Vite, TypeScript (new code) + JavaScript (original Phase 1 components, intentionally left as-is) |
| Backend | FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic |
| Database | PostgreSQL (Docker) |
| AI orchestration | LangGraph (`StateGraph`) |
| LLM provider | Groq (configurable — see [Environment variables](#h-environment-variables)) |
| Auth | JWT (PyJWT), bcrypt password hashing |
| PDF | `pypdf` (text layer), `pypdfium2` + `pytesseract` (OCR fallback) |
| Testing | `pytest` (backend), `vitest` + Testing Library (frontend) |

## E. Folder structure

```
backend/
  app/
    ai/            LangGraph workflow, prompts, LLM provider abstraction, Copilot intent parser
    api/routes/     auth.py, complaints.py, copilot.py, uploads.py
    core/           config (env settings), security (JWT/password), deps (auth/RBAC dependencies)
    database/       SQLAlchemy engine/session setup
    models/         one file per table (complaint, user, document, ai_analysis,
                     copilot_message, audit_event, qms_ledger)
    schemas/        Pydantic request/response models, one file per resource
    services/       business logic — the only layer that touches models directly
  alembic/versions/ migration history (no create_all() in normal operation)
  tests/            one file per concern (test_complaints.py, test_ai_service.py,
                     test_copilot.py, test_audit_trail.py, test_qms_ledger.py, ...)

frontend/
  src/
    auth/           AuthContext, ProtectedRoute
    components/      ComplaintForm, AIReviewPanel, AivoaCopilot, AuditTimeline,
                     DocumentUpload/List, AppLayout
    pages/          LoginPage, ComplaintListPage, ComplaintFormPage
    services/       one API client module per resource area (complaintApi, documentApi, authApi)
    store/          Redux Toolkit slice (complaintSlice.js)
```

## F. Local setup

### Prerequisites

- Python 3.13, Node 20+, Docker (for Postgres)
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) engine, for the scanned-PDF fallback: `brew install tesseract` (macOS) or `apt-get install tesseract-ocr` (Debian/Ubuntu). Not required for text-based PDFs — only used when a PDF has no extractable text layer.

### 1. Database

```bash
docker compose up -d postgres
```

### 2. Backend

```bash
cd backend
python -m venv ../.venv && source ../.venv/bin/activate   # or your preferred venv location
pip install -r requirements.txt

cp .env.example .env
# Fill in JWT_SECRET_KEY, and GROQ_API_KEY if you want real AI analysis —
# see the Environment variables table below for what each one does.

alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

API docs (Swagger UI) are then available at `http://localhost:8000/docs`.

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env   # VITE_API_BASE_URL should point at the backend above
npm run dev
```

App runs at `http://localhost:5173`.

## G. Docker / PostgreSQL setup

`docker-compose.yml` runs **only Postgres** — the backend and frontend run
locally via `uvicorn`/`vite` (see above), not as containers.

```bash
docker compose up -d postgres   # start
docker compose config           # validate the compose file itself
docker compose ps               # check health status
docker compose down             # stop (add -v to also drop the data volume)
```

The container listens on host port **5433** (not the Postgres default 5432,
to avoid colliding with a locally-installed Postgres) with credentials that
must match `backend/.env`'s `POSTGRES_*` values exactly — see the table
below. The healthcheck (`pg_isready -U aivoa_user -d aivoa`) must use the
same user configured in the `environment:` block above it in the compose
file — a prior mismatch there has been fixed.

## H. Environment variables

`backend/.env` (copy from `backend/.env.example`, never commit the real file
— it's gitignored):

| Variable | Required | Default / example | Purpose |
|---|---|---|---|
| `POSTGRES_DB` | yes | `aivoa` | Database name |
| `POSTGRES_USER` | yes | `aivoa_user` | Database user |
| `POSTGRES_PASSWORD` | yes | `aivoa_password` | Database password |
| `POSTGRES_HOST` | yes | `localhost` | Database host |
| `POSTGRES_PORT` | yes | `5433` | Database port (matches `docker-compose.yml`) |
| `JWT_SECRET_KEY` | strongly recommended | *(none)* | Signs auth tokens. If left blank, a random secret is generated per-process (tokens won't survive a restart) — fine for a quick local check, never for anything shared. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `JWT_ALGORITHM` | no | `HS256` | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | no | `480` | Token lifetime |
| `INITIAL_ADMIN_EMAIL` | no | *(blank = skip)* | If set together with the password below, bootstraps one `ADMIN` account on startup if it doesn't already exist |
| `INITIAL_ADMIN_PASSWORD` | no | *(blank = skip)* | Password for the bootstrap admin account |
| `INITIAL_ADMIN_NAME` | no | `System Administrator` | Display name for the bootstrap admin |
| `GROQ_API_KEY` | no | *(blank)* | Enables real AI analysis and Copilot responses. Without it, `/analyze` returns a controlled `503` and the Copilot degrades gracefully — complaints can still be created, reviewed, and committed manually |
| `GROQ_MODEL` | no | `openai/gpt-oss-20b` | Which Groq-hosted model to call. **The assignment's originally-specified model, `gemma2-9b-it`, has since been decommissioned by Groq** (confirmed via Groq's `/models` API — it's no longer in their lineup). `GROQ_MODEL` is fully configurable via this one variable; no code change is needed to point at a different model. Check [console.groq.com/docs/models](https://console.groq.com/docs/models) for the current lineup |
| `UPLOAD_DIR` | no | `./uploads` | Where uploaded PDFs are stored on disk (gitignored, not served directly — see [PDF workflow](#j-pdf-workflow)) |
| `MAX_UPLOAD_SIZE_MB` | no | `10` | Upload size limit enforced server-side |
| `CORS_ORIGINS` | no | `http://localhost:5173` | Comma-separated list of allowed frontend origins |

`frontend/.env` (copy from `frontend/.env.example`):

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Base URL the frontend calls, e.g. `http://localhost:8000/api` |

There is no separate `DATABASE_URL` variable — the backend builds the
Postgres connection string internally from the individual `POSTGRES_*`
variables above (`app/database/config.py`).

## I. Complaint workflow

Five states, each transition role-gated and enforced **server-side** —
`status` is not a client-editable field on `PATCH /api/complaints/{id}`
under any circumstances:

```
PENDING_TRIAGE
      │  POST /analyze (QA_REVIEWER/ADMIN)
      │  status flips to AI_PROCESSING and is committed to the DB
      │  BEFORE the LangGraph call starts, so it reflects real progress
      ▼
AI_PROCESSING ──(failure)──► reverts to whatever status it had before
      │  (success)
      ▼
AI_ANALYZED
      │  POST /mark-ready (QA_REVIEWER/ADMIN) — human confirms review is done
      ▼
READY_TO_COMMIT
      │  POST /commit (QA_REVIEWER/ADMIN)
      │  creates the QMS ledger entry + flips status, atomically
      ▼
COMMITTED   (terminal — cannot be re-analyzed, re-marked-ready, or re-committed)
```

Notes:
- `/commit` **requires** `READY_TO_COMMIT` — it no longer auto-analyzes on
  the caller's behalf (an earlier iteration of this project did; that
  behavior was intentionally removed once the explicit `/mark-ready` gate
  was added, so a commit can never happen without a completed human review
  step in between).
- A complaint can be re-analyzed from `AI_ANALYZED` or `READY_TO_COMMIT`
  (fresh AI suggestions), which moves it back through `AI_PROCESSING` and
  requires `/mark-ready` again before it can be committed.
- Complaint numbers (`CMP-0001`, ...) come from a Postgres sequence, so
  concurrent creates can never collide.
- Complaints are **soft-deleted** (`DELETE /api/complaints/{id}`, ADMIN
  only) — the row stays with `is_deleted=true` for audit purposes and
  disappears from normal list/get calls; admins can pass
  `?include_deleted=true` to see them.

## J. PDF workflow

```
PDF upload
   │  extension + Content-Type + %PDF- magic-byte validation (not just filename)
   │  size limit enforced (MAX_UPLOAD_SIZE_MB)
   │  stored under a generated uuid4 filename — original name/path never
   │  reused, path-traversal-proofed with resolve()/is_relative_to()
   ▼
Text extraction (pypdf)
   │
   ├─ text layer found ──────────────────────► status = TEXT_EXTRACTED
   │
   └─ no text layer (scanned/image PDF)
         ▼
      OCR fallback (pypdfium2 renders pages → pytesseract reads them)
         ├─ text recovered ──────────────────► status = TEXT_EXTRACTED
         ├─ nothing found / OCR engine down ──► status = EXTRACTION_FAILED
         └─ encrypted, can't open ────────────► status = PASSWORD_PROTECTED
                                                  (or CORRUPTED if unparseable)
   ▼
Extracted text feeds into the same LangGraph AI extraction pipeline as
the complaint's own text (see below) when /analyze is run
   ▼
Human review: AI-suggested fields (sourced from the PDF) appear in the AI
Review panel with Accept/Modify/Reject — only applied to the visible
complaint form when a reviewer explicitly accepts them
```

Extraction never crashes the API — any failure mode is stored as a status +
`extraction_error` message on the `Document` row, and the upload endpoint
always returns `201`, never a `500`.

## K. LangGraph AI workflow

`backend/app/ai/graph.py` compiles a real `langgraph.graph.StateGraph` with
nine single-responsibility nodes (`backend/app/ai/nodes.py`) — not one giant
LLM call:

1. `prepare_input` — gather complaint text + extracted document text (no filesystem paths)
2. `normalize_text` — whitespace cleanup + safe truncation (complaint text capped at 4,000 chars, document text at 6,000)
3. `extract_fields` — **LLM call**: structured field extraction
4. `classify_complaint` — **LLM call**: category + severity from a controlled vocabulary
5. `assess_severity` — derives severity from step 4's result (no extra LLM call — same judgment, no wasted duplicate call)
6. `assess_risk` — **LLM call**: risk level + rationale
7. `generate_recommendation` — **LLM call**: suggested next action from a controlled vocabulary
8. `compute_confidence` — deterministic aggregation of the four stage confidences
9. `finalize_review_state` — assembles the evidence summary

Every LLM-calling node retries once on failure (timeout, rate limit,
malformed JSON, invalid enum value), then falls back to a safe default and
records what went wrong in `validation_errors` — one bad stage degrades
gracefully rather than failing the whole analysis or persisting invalid AI
output. Empty input skips the LLM stages entirely.

**Provider abstraction**: `backend/app/ai/llm_provider.py` defines an
`LLMProvider` protocol (`complete_json(system_prompt, user_prompt, stage)`);
`GroqProvider` is the only implementation today, but nothing else in the
codebase imports the Groq SDK directly — swapping providers means writing
one new class here. The API key is read from environment config only, never
hardcoded, never returned in any API response, and a missing/invalid key
raises a typed `LLMConfigError` rather than crashing.

## L. AI classification, severity, risk, recommendation

All LLM output is validated through Pydantic models
(`backend/app/ai/state.py`) before it's ever used or persisted:

- `ExtractionResult` — structured fields + `confidence` + `evidence` + `uncertain_fields`
- `ClassificationResult` — `category` (controlled `ComplaintCategory` enum: Product Defect - Discoloration, Foreign Matter Contamination, Packaging Defect, Labeling Issue, Stability Concern, Process Deviation, Other) + `severity` (`SeverityLevel`: Minor/Moderate/Major/Critical)
- `RiskAssessmentResult` — `risk_level` (`RiskLevel`: Low/Moderate/High/Critical) + `rationale` + `evidence`
- `RecommendationResult` — `recommendation` (controlled `RecommendationCategory`: Request additional information, QA review required, Batch investigation, Manufacturing investigation, Medical/safety escalation, Product quality investigation) + `rationale`

Rolled up into `AIAnalysisResult` with an overall confidence, evidence
summary, model/provider, and `analysis_version` ("v1" — bump it when prompt
text changes materially). Persisted to the `ai_analyses` table.

## M. Human-in-the-loop workflow (Accept / Modify / Reject)

The AI **never** writes to a complaint's business fields directly and
**never** calls commit itself. After `/analyze`, suggestions sit in
`ai_analyses` and the AI Review panel — a QA reviewer acts on each one:

| Action | What happens | Audit event |
|---|---|---|
| **Accept** | The AI's value is sent as-is via `PATCH /api/complaints/{id}?review_action=accept` — the existing update endpoint, no separate route | `HUMAN_REVIEW` with `review_action: accept`, `fields_changed` |
| **Modify** | The reviewer edits the value first, then the same `PATCH ... ?review_action=modify` applies it | `HUMAN_REVIEW` with `review_action: modify`, `fields_changed` |
| **Reject** | Nothing is applied — the suggestion is dismissed. The frontend still notifies the backend (`PATCH ...?review_action=reject&rejected_field=...` with an **empty body**) purely to record that a human reviewed and declined it; no complaint field or status is ever touched by a reject | `HUMAN_REVIEW` with `review_action: reject`, and the rejected field name if known |

Only `QA_REVIEWER`/`ADMIN` can reach any of these (backend-enforced via
`ensure_can_edit_complaint`, independent of what the frontend shows).
`POST /mark-ready` is the explicit "I'm done reviewing" gate — only
reachable from `AI_ANALYZED`, and required before `/commit` will accept the
complaint.

## N. AIVOA Copilot

A chat-style assistant (`frontend/src/components/AivoaCopilot.jsx`,
`POST /api/copilot/message`) for editing/asking about **one complaint at a
time** — not a general chatbot. Every message is parsed by the same
LangGraph LLM-provider abstraction used for analysis
(`backend/app/ai/tools.py::parse_copilot_message`), into one of a fixed set
of intents:

| Intent | Example | Behavior |
|---|---|---|
| `UPDATE_FIELD` | "Change the severity to Major" | Updates exactly that field via the same validated path as a manual PATCH |
| `UPDATE_MULTIPLE_FIELDS` | "The customer is ABC Formulations Ltd., the batch is MFH260602, and the affected quantity is 25 kg." | Updates all matched fields in one call |
| `ASK_MISSING_INFORMATION` | "What information is missing?" | Answers from the complaint's actual current field values, never invented |
| `EXPLAIN_CLASSIFICATION` | "Why was this classified as Critical?" | Answers from the complaint's real, current AI analysis — if the actual classification doesn't match what the user asked about, it says so rather than agreeing |
| `EXPLAIN_RISK` | "Why is the risk assessment High?" | Same, grounded in the real stored risk data |
| `CLARIFICATION_NEEDED` | "Make this complaint better.", "Delete all complaints from the database." | Anything ambiguous, unsupported, or destructive is refused with a clarifying question — **never** treated as a field update |
| `GENERAL_HELP` | "What can you do?" | Canned capability summary |

**Safety**: the LLM's proposed field names are always filtered through a
hard server-side whitelist (`allowed_copilot_updates()`) before anything is
applied — even a compromised/hallucinating model proposing an out-of-list
"field" (e.g. attempting to touch `id` or `is_deleted`) is silently dropped.
There is no code path from the Copilot to raw SQL; the only mutation
primitive available to it is the same `ComplaintUpdate`-validated service
function used by manual edits.

**Redux integration**: `sendCopilotMessageAction` (a thunk in
`complaintSlice.js`) posts the message, then replaces `currentComplaint`
with the full updated complaint object returned by the backend — the
visible form re-renders immediately with no page reload. Both the user's
message and the assistant's reply are pushed into `copilotMessages` for the
chat UI.

Every message pair is persisted to `copilot_messages` (not summarized), and
any actual field change additionally logs a `COPILOT_UPDATE` audit event —
see [Audit Trail](#p-audit-trail).

## O. QMS Ledger

`COMMITTED` is not just a status flip — a durable ledger record
(`qms_ledger_entries`, one row per complaint, DB-unique on `complaint_id`)
is created in the **same transaction** as the commit:

1. Verify the caller is `QA_REVIEWER`/`ADMIN` and the complaint is `READY_TO_COMMIT`
2. Capture the complaint's own current field values as `complaint_snapshot` — since AI analysis never writes those fields directly, this is by construction the human-reviewed final state, not raw AI output
3. Capture the latest `ai_analyses` row as `ai_analysis_snapshot`, kept separate from the snapshot above so the two are never confused
4. Create the ledger row and derive `ledger_reference` (`QMS-000042` style) from its own primary key
5. Flip `status` to `COMMITTED`
6. Log a `QMS_COMMITTED` audit event
7. A single `db.commit()` — if anything above raised, none of it persists (verified by `test_transaction_failure_leaves_no_partial_commit` in `test_qms_ledger.py`, which simulates a mid-commit failure and confirms neither a status change nor a ledger row survives)

`GET /api/complaints/{id}/ledger` returns the reviewer's identity
(`committed_by_user_id`/`committed_by_name`), `committed_at`,
`ledger_reference`, and both snapshots. `404` if the complaint has never
been committed.

## P. Audit Trail

Every meaningful action writes a row to `audit_events` (id, complaint_id,
actor_user_id, event_type, JSONB `details`, created_at):

| Event type | Fired from |
|---|---|
| `COMPLAINT_CREATED` | Complaint creation |
| `DOCUMENT_UPLOADED` | PDF upload |
| `DOCUMENT_EXTRACTION_COMPLETED` | After extraction (or OCR) finishes, regardless of outcome |
| `AI_PROCESSING_STARTED` | The instant `/analyze` flips status to `AI_PROCESSING`, before the LangGraph call |
| `AI_ANALYSIS_COMPLETED` | After a successful analysis (classification/severity/risk_level/confidence only — no raw complaint/document text is duplicated into the audit row) |
| `FIELD_UPDATED` | A plain manual `PATCH` (no `review_action`) |
| `COPILOT_UPDATE` | The Copilot actually changes a field |
| `HUMAN_REVIEW` | Accept, Modify, or Reject of an AI suggestion |
| `READY_FOR_COMMIT` | `/mark-ready` |
| `QMS_COMMITTED` | `/commit` |

`GET /api/complaints/{id}/audit?order=asc|desc` returns events with a
resolved `actor_name` (never a raw user id only), following the same
visibility rule as the complaint itself. No filesystem paths, no secrets,
and no full conversation transcripts are ever stored in `details` — only
structured, purpose-relevant metadata (e.g. `fields_changed`, not the full
field values; a document's `filename`, never its storage path).

In the UI, `frontend/src/components/AuditTimeline.tsx` renders this as a
chronological timeline (event label, actor, timestamp, a short
human-readable description per event type) on the complaint detail page —
never a raw JSON/debug dump.

## Q. API endpoints

**Auth** (`/api/auth`)

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/register` | none | Creates a `SUBMITTER` account, returns a token |
| POST | `/login` | none | Returns a token for an existing account |
| GET | `/me` | any | Current user's profile |
| POST | `/admin/users` | ADMIN | Creates a user with any role |

```http
POST /api/auth/register
Content-Type: application/json

{"email": "jane@example.com", "password": "password123", "full_name": "Jane Doe"}
```
```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user": {"id": 1, "email": "jane@example.com", "full_name": "Jane Doe", "role": "SUBMITTER", "is_active": true, "created_at": "2026-08-19T00:00:00Z"}
}
```

**Complaints** (`/api/complaints`)

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `` | any | SUBMITTER sees only their own; reviewer/admin see all |
| POST | `` | any | `status` in the body is ignored — always created as `PENDING_TRIAGE` |
| GET | `/{id}` | owner or reviewer/admin | |
| PATCH | `/{id}` | owner (while `PENDING_TRIAGE`) or reviewer/admin | Optional `?review_action=accept\|modify\|reject` + `&rejected_field=` — see [Human-in-the-loop](#m-human-in-the-loop-workflow-accept--modify--reject) |
| POST | `/{id}/analyze` | QA_REVIEWER, ADMIN | `PENDING_TRIAGE\|AI_ANALYZED\|READY_TO_COMMIT` → `AI_PROCESSING` → `AI_ANALYZED` |
| POST | `/{id}/mark-ready` | QA_REVIEWER, ADMIN | `AI_ANALYZED` → `READY_TO_COMMIT` |
| POST | `/{id}/commit` | QA_REVIEWER, ADMIN | `READY_TO_COMMIT` → `COMMITTED`, creates the ledger entry |
| GET | `/{id}/audit` | owner or reviewer/admin | Audit history, `?order=asc\|desc` |
| GET | `/{id}/ledger` | owner or reviewer/admin | Ledger record; `404` if not yet committed |
| DELETE | `/{id}` | ADMIN | Soft delete |

```json
// POST /api/complaints/{id}/commit response
{
  "complaint_id": 1,
  "status": "committed",
  "db_status": "COMMITTED",
  "ledger_reference": "QMS-000042",
  "committed_at": "2026-08-19T12:00:00Z"
}
```

**Documents** (`/api/uploads`)

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/complaint/{complaint_id}` | owner or reviewer/admin | `multipart/form-data`, field name `file`, PDF only |
| GET | `/complaint/{complaint_id}` | owner or reviewer/admin | List documents for a complaint |
| GET | `/{document_id}` | owner or reviewer/admin | Metadata + extracted text |
| GET | `/{document_id}/download` | owner or reviewer/admin | Streams the original PDF bytes |
| DELETE | `/{document_id}` | uploader or reviewer/admin | |

```bash
curl -X POST http://localhost:8000/api/uploads/complaint/1 \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@complaint-evidence.pdf;type=application/pdf"
```
```json
{
  "id": 5, "complaint_id": 1, "uploaded_by_user_id": 3,
  "original_filename": "complaint-evidence.pdf", "content_type": "application/pdf",
  "file_size": 48213, "status": "TEXT_EXTRACTED", "extraction_error": null,
  "created_at": "2026-08-19T12:05:00Z", "extracted_text": "..."
}
```

**Copilot**

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/api/copilot/message` | owner or reviewer/admin | `{"complaint_id": 1, "message": "..."}` |

```json
// response
{
  "intent": "UPDATE_MULTIPLE_FIELDS",
  "message": "Updated customer name → \"ABC Formulations Ltd.\"; batch lot number → \"MFH260602\"; affected quantity → \"25 kg\".",
  "updates_applied": {"customer_name": "ABC Formulations Ltd.", "batch_lot_number": "MFH260602", "affected_quantity": "25 kg"},
  "complaint": { "...": "full updated complaint object" }
}
```

## R. RBAC

| Role | Can do |
|---|---|
| `SUBMITTER` | Create complaints; view/edit **their own** complaints (only while `PENDING_TRIAGE`); upload documents to their own complaints; use the Copilot on their own complaints (read-only queries any time, field updates only while `PENDING_TRIAGE`) |
| `QA_REVIEWER` | View/edit any complaint; run `/analyze`, `/mark-ready`, `/commit`; manage documents on any complaint |
| `ADMIN` | Everything `QA_REVIEWER` can do, plus soft-delete complaints/documents and create users with elevated roles |

All authorization is enforced server-side (`app/core/deps.py::require_roles`,
`app/services/complaint_service.py::ensure_can_edit_complaint`) — the
frontend hides buttons a role can't use, but the API independently rejects
disallowed requests regardless of what the client sends.

## S. Testing

```bash
# Backend (uses the real Postgres DB from docker-compose; tables are wiped between tests)
cd backend && pytest tests/ -q

# Frontend
cd frontend && npm test          # vitest
cd frontend && npm run typecheck # tsc --noEmit
cd frontend && npm run build     # typecheck + production build
```

Current verified results: **Backend 124/124 passing**, **Frontend 74/74
passing**, TypeScript clean, production build successful. Backend tests use
an autouse `FakeLLMProvider` fixture (`tests/conftest.py`) — the automated
suite never makes a real network call to Groq.

## T. Limitations

- **`GROQ_MODEL`**: the assignment's originally-specified `gemma2-9b-it` has
  been decommissioned by Groq (confirmed against their live `/models`
  endpoint). It's fully configurable via one environment variable; this repo
  currently defaults to `openai/gpt-oss-20b`, verified working, but you
  should re-check [console.groq.com/docs/models](https://console.groq.com/docs/models)
  periodically.
- **OCR**: `pytesseract` + `pypdfium2`, capped at the first 20 pages per
  document, English-only language data by default (`brew install
  tesseract-lang` for others). No image preprocessing (deskew/denoise) —
  accuracy depends on scan quality.
- **No bonus features implemented**: duplicate-complaint detection, CAPA
  recommendation, root-cause recommendation, and complaint summarization
  were not built (out of scope for this pass).
- **Groq rate limits / outages**: `/analyze` and the Copilot degrade
  gracefully (a controlled `503` or a clarifying-question reply) rather than
  crashing, but there's no retry-with-backoff beyond the single in-graph
  retry per stage.
- **Single-node deployment assumption**: no background job queue — PDF
  extraction and AI analysis both run synchronously within the request that
  triggered them. Fine at this scale; would need a task queue for
  large-PDF or high-volume production use.
- **This repository is not yet its own standalone Git repository** on this
  machine — see project notes for GitHub setup (handled separately from this
  README).
