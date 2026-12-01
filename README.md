# Nexus: A Unified AI-Driven Framework for Intelligent Task Management, Knowledge Retrieval, and Workflow Automation

A complete full-stack web application built with **React (Vite)** and **FastAPI**. Everything lives in one workspace:

| Feature | Where in the app |
|---|---|
| 👤 Authentication, roles & admin management | Login / Register, Profile, **Admin Panel** (admin only) |
| 🎯 Goal & task management | **Goals** (goals group tasks, with progress and forecasts) and **Tasks** (CRUD, priority, deadline, status, subtasks) |
| 🤖 AI-powered task planning | *AI breakdown* on Tasks, *Plan with AI* on each goal |
| 📄 Document Q&A | **Document Q&A**: upload PDF/TXT/DOCX and ask questions, answers cite their sources |
| 🧠 Knowledge retrieval / RAG | Retrieve relevant chunks, then the LLM answers only from them |
| 🔎 Semantic search | **Semantic Search**: meaning-based search over all chunks, ranked by similarity, no LLM needed |
| 🔗 Vector database / retrieval | FAISS index per user, cosine similarity; stats in the Admin Panel |
| 🤖 AI agent / workflow automation | **AI Agent**: understands a goal, plans steps, picks tools, keeps session memory, can create tasks |
| 📊 Analytics & predictions | **Analytics**: charts, completion velocity, backlog forecast, deadline risk per task, goal forecasts |
| 💾 Document/data storage | SQLite database + uploaded files + vector indexes (sizes shown in the Admin Panel) |
| 🌐 Backend API | FastAPI REST API with Swagger docs at http://127.0.0.1:8000/docs |

---

## What's new in v3: the AI decision layer

v3 adds one loop on top of the existing features: **observe, understand, retrieve context, analyse, predict, recommend, ask approval, execute, monitor, adapt.** Every existing page and feature is kept. Nothing the AI suggests changes your data until you press **Approve & apply**, and the AI has no delete action at all.

| Feature | Where | How it works |
|---|---|---|
| AI Command Center | Dashboard (top) | Attention needed, recommended next action, deadline risk, important changes and recommendations, with Create plan / Start task / Reschedule / Generate tasks / Ask AI buttons |
| Explainable priority | Priority chip on Dashboard and Tasks (click it) | Score built from named factors (overdue, deadline, priority, blocks others, goal, age, in progress) with a "why" and a confidence. Tasks has an **AI order** toggle |
| Deadline risk probability | Dashboard, Analytics, Goals | Monte Carlo simulation of 400 possible futures using your real pace, estimate accuracy and dependencies. Labelled *AI estimate* |
| What-If Simulator | AI Intelligence → What-If Simulator | Delay / skip / add a task, change daily hours, move a deadline or goal date, compare before and after |
| Goal → execution | Goals → *Execution plan*, *Adaptive replan* | Phases, milestones and capacity-aware deadlines; replans when risk rises. Shown as a proposal you approve or edit |
| Document → workflow | Document Q&A → lightbulb icon | Each upload is analysed in the background: requirements, deadlines, deliverables, risks, and which requirements are not yet a task. *Create plan from document* builds a proposal |
| Ask Nexus (cross-context Q&A) | Dashboard search box | Answers "what should I work on", "am I on track", "what is blocking me" from tasks, goals, documents and history, with evidence links |
| AI Planner | AI Intelligence → AI Planner | Editable time-blocked daily plan, weekly review with detected patterns, progress coach |
| Meetings | AI Intelligence → Meetings | Paste or dictate notes; decisions, action items with owners and dates, open questions and follow-ups become a proposal |
| AI Memory | AI Intelligence → AI Memory | Everything the AI remembers (decisions, preferences, notes), editable and deletable. Planning preferences such as daily hours |
| Agent v3 | AI Agent | Ask → Plan → Approve → Execute. Asks once when the request is unclear; writes (tasks, notes, reschedules, memories) come back as a proposal |
| Dependencies and estimates | Task form | "Depends on" list (cycle-checked), estimated and actual hours. The app learns how accurate your estimates are |
| Real-time updates | Every page (green *Live* dot) | Server-Sent Events push changes to all open tabs; a background monitor raises at most 8 alerts a day, without duplicates (bell icon) |
| Voice search | Microphone buttons on Ask Nexus, Tasks, Document Q&A, Semantic Search, Agent, Meetings | Browser speech recognition. Works in **Chrome or Edge** (Firefox does not support it) and needs microphone permission |

**Without an API key** all of these still work: priorities, risk, what-if, schedules and alerts are computed locally, and document / meeting extraction and answers use rule-based fallbacks (labelled as such). With a key, extraction, plans and answers are written by the LLM.

### Updating from v2 to v3

1. Close the backend and frontend windows.
2. Unzip the new version **over** your existing `ai-platform` folder and choose *Replace the files in the destination*. Your `backend\.env` and `backend\data` are not in the zip, so they are kept.
3. Double-click **`update.bat`**. It installs packages, then upgrades the database in place: new tables (dependencies, events, memory, plans, document insights) and new task columns (estimated/actual hours, started time). All existing data is kept. The demo account gets sample estimates and dependencies.
4. Run **`start.bat`**. Optional new settings for `backend\.env` are listed in `.env.example` (`MONITOR_ENABLED`, `MONITOR_INTERVAL_SECONDS`, `MAX_ALERTS_PER_DAY`); the defaults work without adding them.

---

## Contents
1. [Quick start (Windows)](#1-quick-start-windows)
2. [Overall architecture](#2-overall-architecture)
3. [Folder structure](#3-folder-structure)
4. [Database schema](#4-database-schema)
5. [API endpoints](#5-api-endpoints)
6. [How RAG works in this project](#6-how-rag-works-in-this-project)
7. [How the AI agent works](#7-how-the-ai-agent-works)
8. [Manual setup (step by step)](#8-manual-setup-step-by-step)
9. [Environment variables](#9-environment-variables)
10. [Configure the LLM](#10-configure-the-llm)
11. [Test account and sample data](#11-test-account-and-sample-data)
12. [Complete workflow / demo script](#12-complete-workflow--demo-script)
13. [Common errors and fixes](#13-common-errors-and-fixes)

---

## 1. Quick start (Windows)

**Requirements:** Python **3.10, 3.11 or 3.12** ([python.org](https://www.python.org/downloads/), tick *Add python.exe to PATH*) and Node.js **18 or newer** LTS ([nodejs.org](https://nodejs.org/)).

1. Unzip the project to a short path without spaces, for example `C:\projects\ai-platform`.
2. Double-click **`setup.bat`**. It creates the virtual environment, installs the Python and npm packages, creates `backend\.env` with a random JWT secret, creates the SQLite database, and loads the demo data. The first run downloads the embedding model (about 90 MB) and PyTorch, so it takes 5 to 10 minutes.
3. *(Optional, recommended)* Open `backend\.env` and add an LLM API key (see [section 10](#10-configure-the-llm)). A free Groq key works well.
4. Double-click **`start.bat`**. Two console windows open (backend and frontend) and the browser opens at **http://localhost:5173**.
5. Log in with **demo@example.com / demo123** (or click *Fill* on the login page).

| Script | Purpose |
|---|---|
| `setup.bat` | One-time install and demo data |
| `start.bat` | Starts backend and frontend together and opens the browser |
| `start-backend.bat` | Only the FastAPI server (http://127.0.0.1:8000, docs at `/docs`) |
| `start-frontend.bat` | Only the React dev server (http://localhost:5173) |
| `reset-demo.bat` | Deletes and recreates the demo account and its data |
| `update.bat` | Applies a new version on top of an existing install (keeps `.env` and data) |
| `setup.sh` / `start.sh` | Same for macOS / Linux |

> **Without an API key** the whole app still runs: authentication, tasks, uploads, embeddings, semantic search, and analytics all work locally. Document Q&A returns the most relevant passages (extractive mode) with sources, and the agent runs in offline mode with keyword planning. AI task breakdown needs a key and shows a clear message until one is added.

### Updating from the first version (v1 → v2)

Your `backend\.env` (API key) and `backend\data` (database, uploads, vectors) are **not** in the zip, so they are never overwritten.

1. Close the backend and frontend windows.
2. Unzip the new version **over** your existing `ai-platform` folder and choose *Replace the files in the destination*.
3. Double-click **`update.bat`**. It updates packages and upgrades the database in place: it adds the `goals` table, the `role` / `is_active` / `last_login_at` user columns and the `tasks.goal_id` column, creates the admin account, and adds two demo goals to the demo account. All existing users, tasks, documents and history are kept. (The same upgrade also runs automatically every time the backend starts.)
4. Run **`start.bat`** and log in as `admin@example.com / admin123` to see the Admin Panel.

---

## 2. Overall architecture

```
┌──────────────────────────── Browser (React + Vite, port 5173) ─────────────────────────────┐
│  Login · Dashboard · Goals · Tasks · Document Q&A · Semantic Search · Agent · Analytics ·   │
│  Profile · Admin Panel (admin role only)                                                    │
│  axios client (/api/*) ── JWT in Authorization header                                       │
└───────────────────────────────────────────┬─────────────────────────────────────────────────┘
                                            │ Vite dev proxy /api → http://127.0.0.1:8000
┌───────────────────────────────────────────▼─────────────────────────────────────────────────┐
│                               FastAPI backend (port 8000)                                   │
│  Routers:  auth · goals · tasks · documents (upload + RAG) · search · agent · analytics ·   │
│            admin · health                                                                   │
│  Security: bcrypt password hashing, JWT (PyJWT), roles (user/admin), per-user isolation     │
│  Services:                                                                                  │
│   ├─ document_processor  PDF/TXT/DOCX text extraction + chunking                            │
│   ├─ embeddings          sentence-transformers (all-MiniLM-L6-v2) or hash fallback          │
│   ├─ vector_store        FAISS index per user (IndexIDMap2 + IndexFlatIP, cosine)           │
│   ├─ rag                 retrieve → build context → LLM answer with citations               │
│   ├─ task_ai             goal → JSON subtasks via LLM                                       │
│   ├─ agent               understand → plan → decide → act (tools) → respond, with memory    │
│   ├─ predictions         velocity, backlog forecast, deadline risk, goal forecasts          │
│   ├─ llm                 OpenAI-compatible client (OpenAI / Groq / Ollama / Gemini)         │
│   └─ activity            activity log for dashboard and analytics                           │
└──────────────┬──────────────────────────────┬──────────────────────────────┬────────────────┘
               │                              │                              │
     SQLite (data/app.db)          FAISS indexes (data/vectors)      LLM provider (HTTPS)
     users, tasks, documents,      user_<id>.faiss + meta json       chat/completions
     chunks, ai_queries, agent,    uploads in data/uploads
     activity_logs
```

**Design choices**

* **Single unified app**: every module shares the same user, database, and activity log, so the agent can read tasks and documents, and analytics count everything.
* **Local embeddings**: retrieval works without any API key and without sending documents to a third party. Only the final answer generation calls the LLM.
* **Provider-agnostic LLM**: any OpenAI-compatible endpoint works by changing three `.env` values.
* **Graceful degradation**: no key means extractive answers and an offline agent; no internet for the embedding model means an automatic fallback to hash embeddings. The app never crashes because of AI configuration.

---

## 3. Folder structure

```
ai-platform/
├── README.md
├── setup.bat · start.bat · start-backend.bat · start-frontend.bat · reset-demo.bat
├── setup.sh · start.sh
├── backend/
│   ├── requirements.txt
│   ├── .env.example            # copy to .env
│   ├── seed.py                 # demo account + sample tasks + sample documents
│   ├── sample_data/
│   │   ├── team_handbook.txt
│   │   ├── major_project_guidelines.txt
│   │   └── product_requirements.docx   (created by seed.py)
│   ├── data/                   # created at runtime: app.db, uploads/, vectors/
│   └── app/
│       ├── main.py             # FastAPI app, CORS, error handlers, routers
│       ├── config.py           # settings loaded from .env
│       ├── database.py         # SQLAlchemy engine/session, init_db()
│       ├── models.py           # ORM models (tables)
│       ├── schemas.py          # Pydantic request/response validation
│       ├── security.py         # bcrypt, JWT, get_current_user dependency
│       ├── routers/
│       │   ├── auth.py         # register, login, me, update profile
│       │   ├── goals.py        # goal CRUD with progress + forecast
│       │   ├── tasks.py        # task CRUD, toggle, AI breakdown, save plan
│       │   ├── search.py       # semantic (vector) search
│       │   ├── admin.py        # platform stats, user management (admin only)
│       │   ├── documents.py    # upload, list, chunks, delete, ask (RAG), history
│       │   ├── agent.py        # run agent, sessions
│       │   └── analytics.py    # summary stats, activity feed
│       └── services/
│           ├── llm.py · embeddings.py · vector_store.py · document_processor.py
│           ├── rag.py · task_ai.py · agent.py · predictions.py · activity.py
└── frontend/
    ├── package.json · vite.config.js · index.html · .env.example
    ├── public/favicon.svg
    └── src/
        ├── main.jsx · App.jsx · styles.css · utils.js
        ├── api/client.js                 # axios instance + all API calls
        ├── context/AuthContext.jsx       # login state, token handling
        ├── context/ToastContext.jsx      # notifications
        ├── components/  Layout, Modal, Common, TaskFormModal, BreakdownModal, Sources
        ├── components/  GoalFormModal (+ the ones above)
        └── pages/       Login, Register, AuthSide, Dashboard, Goals, Tasks, Knowledge (Document Q&A),
                         Search, Agent, Analytics, Profile, Admin
```

---

## 4. Database schema

SQLite file: `backend/data/app.db`. Tables are created automatically on startup (`init_db()` in `app/database.py`) and by `seed.py`. Foreign keys cascade on delete.

| Table | Columns | Notes |
|---|---|---|
| **users** | id PK, full_name, email (unique), password_hash, role (`user/admin`), is_active, last_login_at, created_at | bcrypt hashes, never plain passwords |
| **goals** | id PK, user_id FK→users, title, description, target_date, status (`active/completed`), created_at, updated_at | groups tasks |
| **tasks** | id PK, user_id FK→users, parent_id FK→tasks (nullable), goal_id FK→goals (nullable, set null on goal delete), title, description, priority (`low/medium/high`), status (`todo/in_progress/completed`), deadline (date), ai_generated (0/1), created_at, updated_at, completed_at | `parent_id` links subtasks to their parent task (one level) |
| **documents** | id PK, user_id FK, filename, stored_name, file_type (`pdf/txt/docx`), size_bytes, num_chunks, num_chars, status, created_at | file saved in `data/uploads/<stored_name>` |
| **document_chunks** | id PK, document_id FK→documents, user_id FK, chunk_index, text | `id` is also the vector id in FAISS |
| **ai_queries** | id PK, user_id FK, query_type (`rag/search/breakdown/agent`), question, answer, sources_json, llm_used, created_at | every AI interaction, used by analytics |
| **agent_sessions** | id PK, user_id FK, title, context_json, created_at, updated_at | `context_json` = agent working memory |
| **agent_messages** | id PK, session_id FK→agent_sessions, role (`user/agent`), content, trace_json, created_at | `trace_json` = the steps the agent executed |
| **activity_logs** | id PK, user_id FK, action, entity_type (`task/document/ai/auth`), description, created_at | recent activity feed |

Relationships: `users 1─* goals 1─* tasks`, `users 1─* tasks`, `tasks 1─* tasks (subtasks)`, `users 1─* documents 1─* document_chunks`, `users 1─* ai_queries`, `users 1─* agent_sessions 1─* agent_messages`, `users 1─* activity_logs`.

**Migrations:** `create_all()` creates new tables, and `migrate()` in `app/database.py` adds columns introduced after version 1 with `ALTER TABLE`, so an older database is upgraded in place without losing data.

**Database initialisation:** nothing to install. Run `python seed.py` (done by `setup.bat`) or simply start the backend; tables are created if missing. To start fresh, stop the backend and delete the `backend/data` folder, then run `python seed.py` again. To use PostgreSQL instead, set `DATABASE_URL=postgresql+psycopg2://user:pass@localhost/dbname` and `pip install psycopg2-binary`.

---

## 5. API endpoints

Base URL: `http://127.0.0.1:8000`. Interactive docs (Swagger UI): **http://127.0.0.1:8000/docs**. All endpoints except register, login and health need the header `Authorization: Bearer <token>`.

| Method | Path | Description |
|---|---|---|
| **Auth** |||
| POST | `/api/auth/register` | `{full_name, email, password}` → `{access_token, user}` |
| POST | `/api/auth/login` | `{email, password}` → `{access_token, user}` |
| GET | `/api/auth/me` | Current user |
| PUT | `/api/auth/me` | Update `full_name` and/or password (`current_password`, `new_password`) |
| **Goals** |||
| GET | `/api/goals` | Goals with progress, days left and forecast (`on_track/at_risk/behind/done/no_data`) |
| POST | `/api/goals` | Create `{title, description, target_date}` |
| PUT | `/api/goals/{id}` | Update (including `status: completed`) |
| DELETE | `/api/goals/{id}` | Delete goal (its tasks are kept, unlinked) |
| **Tasks** |||
| GET | `/api/tasks` | List top-level tasks with nested subtasks. Query: `status` (`todo/in_progress/completed/pending/overdue`), `priority`, `search`, `goal_id` |
| POST | `/api/tasks` | Create `{title, description, priority, status, deadline, parent_id?, goal_id?}` |
| GET | `/api/tasks/{id}` | One task |
| PUT | `/api/tasks/{id}` | Partial update |
| PATCH | `/api/tasks/{id}/toggle` | Mark completed / reopen |
| DELETE | `/api/tasks/{id}` | Delete (also deletes subtasks) |
| POST | `/api/tasks/breakdown` | AI: `{goal, deadline?, max_subtasks}` → `{summary, subtasks[]}` (not saved yet) |
| POST | `/api/tasks/breakdown/save` | Save a plan as a parent task with subtasks (optional `goal_id`) |
| **Documents & RAG** |||
| GET | `/api/documents` | List documents |
| POST | `/api/documents/upload` | multipart `file` (PDF/TXT/DOCX, max 15 MB) → extracted, chunked, embedded, indexed |
| GET | `/api/documents/{id}/chunks` | Chunks of a document |
| DELETE | `/api/documents/{id}` | Delete file, chunks and vectors |
| POST | `/api/documents/ask` | `{question, document_ids?, top_k?}` → `{answer, sources[], llm_used}` |
| GET | `/api/documents/ask/history` | Previous questions and answers |
| **Semantic search** |||
| GET | `/api/search?q=...&k=8&document_id=` | Vector search, returns ranked chunks with similarity scores (no LLM) |
| **Agent** |||
| POST | `/api/agent/run` | `{message, session_id?}` → `{session_id, reply{content, trace}, suggested_tasks[], sources[]}` |
| GET | `/api/agent/sessions` | List sessions |
| GET | `/api/agent/sessions/{id}` | Session with messages and context |
| DELETE | `/api/agent/sessions/{id}` | Delete session |
| **Analytics** |||
| GET | `/api/analytics/summary?days=14` | Task counts, completion rate, by status/priority, documents, AI usage, daily timeline |
| GET | `/api/analytics/predictions` | Velocity, trend, backlog forecast date, per-task deadline risk, goal forecasts |
| GET | `/api/analytics/activity?limit=15` | Recent activity |
| **Admin** (role `admin` only, others get 403) |||
| GET | `/api/admin/stats` | Platform totals, AI usage, sign-ups, storage sizes, vector DB, LLM/embedding info, activity |
| GET | `/api/admin/users` | All users with task/document/AI counts |
| PATCH | `/api/admin/users/{id}` | `{role?, is_active?}` (cannot demote or disable yourself) |
| DELETE | `/api/admin/users/{id}` | Delete a user and all their data |
| **System** |||
| GET | `/api/health` | Backend status, LLM configured?, embedding provider |

Error format for every endpoint: `{"detail": "readable message"}` with status 400/401/404/409/413/422/502/503.

---

## 6. How RAG works in this project

RAG (Retrieval-Augmented Generation) lets the LLM answer from **your** documents instead of its general memory.

**A. Ingestion (on upload)**: `routers/documents.py → ingest_file()`
1. **Validate**: extension must be pdf/txt/docx, file not empty, at most `MAX_UPLOAD_MB`.
2. **Extract text**: `pypdf` for PDF (lines re-joined), `python-docx` for DOCX (paragraphs and tables), encoding detection for TXT. Image-only PDFs are rejected with a clear message.
3. **Clean and chunk**: `document_processor.chunk_text()` splits on paragraphs, then sentences, into chunks of about `CHUNK_SIZE` = 800 characters with `CHUNK_OVERLAP` = 150 characters carried over, so a fact spanning a boundary is not lost.
4. **Store chunks** in the `document_chunks` table (the row id becomes the vector id).
5. **Embed**: each chunk becomes a 384-dimension vector with `sentence-transformers/all-MiniLM-L6-v2`, normalised to unit length.
6. **Index**: vectors are added to the user's FAISS index (`IndexIDMap2(IndexFlatIP)`), saved to `data/vectors/user_<id>.faiss`. Each user has a separate index, so users never see each other's documents.

**B. Question answering**: `POST /api/documents/ask → services/rag.py`
1. **Embed the question** with the same model.
2. **Semantic search**: FAISS returns the top `RAG_TOP_K` = 4 chunks by cosine similarity (inner product of normalised vectors). If the user selected a document, only its chunks are considered. Weak matches (below 35% of the best score) are dropped.
3. **Build the prompt**: chunks are numbered `[1]..[k]` with their file name, and the system prompt tells the model to answer **only** from these excerpts, cite them as `[n]`, and say so when the answer is not present.
4. **Generate** the answer with the configured LLM.
5. **Return** the answer plus the exact chunks used (file name, chunk number, similarity score, text). The UI shows them under **Sources used** with matching words highlighted.
6. The query, answer and sources are stored in `ai_queries` for history and analytics.

**Without an LLM key**, step 4 is replaced by an extractive answer: the sentences in the retrieved chunks that best match the question, each with its `[n]` citation.

**Robustness**: if the embedding model changes (or first ran in fallback mode), each user's index is rebuilt automatically from the stored chunks on the next request.

---

## 7. How the AI agent works

`services/agent.py` is a single, predictable agent (no multi-agent system). For every message:

| Step | What happens |
|---|---|
| 1. Understand | The LLM planner reads the message, recent conversation, session memory, the list of the user's documents and a task snapshot, and restates the **goal** and **intent**. |
| 2. Plan | It returns 2 to 6 short **steps** (JSON). |
| 3. Decide | It chooses which **tools** are needed: `search_documents`, `review_tasks`, `plan_tasks`, `create_tasks`. `create_tasks` is only allowed when the user explicitly asks to add/create tasks. |
| 4. Act | Tools run: RAG retrieval, a snapshot of pending/overdue/high-priority/upcoming tasks, subtask generation (using retrieved document context), and optionally saving the tasks. |
| 5. Respond | The LLM writes the final answer / action plan from the tool results, citing documents as `[n]`. |

Every step is saved as a **trace** and shown in the UI under *Agent workflow*. The session's **working memory** (`agent_sessions.context_json`) keeps the current goal, last plan, documents used, created task ids and turn count, and the last 6 messages are sent back to the model, so follow-ups such as *"Create tasks for this plan"* work. Suggested tasks can be added with one click.

Without an LLM key the agent uses a keyword planner and assembles the answer from retrieved passages and the task snapshot (clearly labelled *Offline mode*).

### Predictions (Analytics page)

All predictions are computed from the user's own history, so they are explainable during a viva:

* **Velocity** = tasks completed per day over the last 14 days (also shown per week, with this week vs last week).
* **Backlog forecast** = pending tasks ÷ velocity → the date all current work would be finished at this pace.
* **Deadline risk per task**: open tasks are ordered by deadline (then priority). For a task at position *n* in that queue, expected days = *n* ÷ velocity. If that is more than the days left, the risk is **high**; above 60% of the days left it is **medium**; otherwise **low**. Past deadlines are **overdue**. The table shows the reason for each.
* **Goal forecast**: (remaining goal tasks + other open tasks due before the goal's target date) ÷ velocity, compared with the days to the target: **on track**, **at risk** (up to 1.5× the time left), or **behind**. A goal with an overdue or high-risk task is at least *at risk*.

The agent also sees the predicted at-risk tasks and goal forecasts when it reviews your work.

### Admin

Users have a `role` (`user` or `admin`). The Admin Panel is shown only to admins and every `/api/admin` endpoint checks the role on the server. Admins can promote/demote users, disable accounts (disabled users cannot log in, and their existing tokens stop working), and delete users with all their data. It also shows platform-wide statistics, data storage sizes, vector database details, the configured LLM and embedding model, and a link to the API docs.

---

## 8. Manual setup (step by step)

Use these if you prefer typing commands (Windows Command Prompt shown; on macOS/Linux use `source venv/bin/activate` and `cp`).

**Backend**
```bat
cd backend
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
REM edit .env: set JWT_SECRET to any long random text, add LLM_API_KEY
python seed.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Backend runs at http://127.0.0.1:8000 and API docs at http://127.0.0.1:8000/docs.

**Frontend** (in a second terminal)
```bat
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. The Vite dev server forwards `/api` to the backend (see `vite.config.js`), so no CORS setup is needed. If the backend runs elsewhere, copy `frontend/.env.example` to `frontend/.env` and change `VITE_BACKEND_URL`.

**Production build (optional):** `npm run build` creates `frontend/dist`. Serve it behind the same host as the API (for example with nginx proxying `/api` to port 8000).

---

## 9. Environment variables

`backend/.env` (created from `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `JWT_SECRET` | random (setup.bat) | Secret used to sign login tokens. Keep private. |
| `JWT_EXPIRE_MINUTES` | 720 | Token lifetime (12 hours) |
| `DATABASE_URL` | `sqlite:///./data/app.db` | SQLAlchemy URL |
| `DATA_DIR` | `./data` | Uploads and FAISS indexes |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed browser origins |
| `LLM_BASE_URL` | Groq URL | OpenAI-compatible base URL |
| `LLM_API_KEY` | *(empty)* | API key; empty = offline/extractive mode |
| `LLM_MODEL` | `openai/gpt-oss-20b` | Model name at the provider |
| `LLM_TIMEOUT_SECONDS` | 90 | Request timeout |
| `LLM_REASONING_EFFORT` | `auto` | For reasoning models: `auto` (= `low` for gpt-oss), `low`, `medium`, `high`, `none` |
| `EMBEDDING_PROVIDER` | `local` | `local` (sentence-transformers) or `hash` (no download, lower quality) |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Any sentence-transformers model |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 800 / 150 | Chunking in characters |
| `RAG_TOP_K` | 4 | Chunks retrieved per question |
| `MAX_UPLOAD_MB` | 15 | Upload limit |

`frontend/.env` (optional): `VITE_BACKEND_URL=http://127.0.0.1:8000`.

API keys live only in `backend/.env`, which is listed in `.gitignore`. Nothing is hard-coded.

---

## 10. Configure the LLM

Edit `backend/.env`, then restart the backend. The top bar in the app shows **AI online · model** when a key is set.

| Provider | LLM_BASE_URL | LLM_MODEL | Key |
|---|---|---|---|
| **Groq** (free tier, fast) | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` (default), `openai/gpt-oss-120b` or `llama-3.3-70b-versatile` | https://console.groq.com/keys |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | https://platform.openai.com/api-keys |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.0-flash` | https://aistudio.google.com/apikey |
| Ollama (local, offline) | `http://localhost:11434/v1` | `llama3.1` (run `ollama pull llama3.1`) | any text, e.g. `ollama` |

**Reasoning models** such as `openai/gpt-oss-20b` think before answering. The client removes any `<think>…</think>` text, ignores the separate `reasoning` field, sends `reasoning_effort=low` for gpt-oss (so answers stay fast), and if a reply comes back empty because the model used its whole token budget thinking, it retries once with a larger budget. If a provider rejects `reasoning_effort`, it stops sending it automatically.

---

## 11. Test account and sample data

`seed.py` creates:

* **Student login:** `demo@example.com` / `demo123`
* **Admin login:** `admin@example.com` / `admin123` (change the password on the Profile page for a real deployment)
* **2 goals** (*Complete the major project*, *Get placement ready*) with the related tasks linked to them.
* **15 tasks**: a Review 2 project task with 4 subtasks, 2 overdue tasks, tasks due this week, and 6 completed tasks spread over the last two weeks (so the charts have data).
* **3 documents**, already chunked and indexed:
  * `team_handbook.txt`: leave policy, sprint process, code review, deployment checklist, incidents, security.
  * `major_project_guidelines.txt`: review timeline and weightage, report format, submission rules, evaluation.
  * `product_requirements.docx`: TaskFlow mobile app requirements, budget table.
* Activity history for the dashboard.

Good demo questions: *How many days of paid leave do employees get?* · *When are production deployments allowed?* · *What font and line spacing should the report use?* · *What is the budget for the TaskFlow app?* · *What is the weightage of the final viva?*

Reset at any time with `reset-demo.bat` (or `python seed.py --reset`). You can also register new accounts from the Register page.

---

## 12. Complete workflow / demo script

1. **Register or log in.** The password is hashed with bcrypt; the server returns a JWT that the frontend stores and sends with every request. Expired tokens redirect back to login.
2. **Goals.** Create a goal with a target date, click *Plan with AI* to generate its tasks, and watch progress and the on-time forecast update as tasks are completed.
3. **Dashboard.** Shows totals, completion %, overdue count, a focus list (overdue first), documents, recent AI activity, and the activity feed. Tick a task to complete it.
4. **Tasks.** Create a task with priority and deadline; edit, change status, delete, add subtasks; filter by All/Pending/In progress/Overdue/Completed, by priority, or search.
5. **AI breakdown.** Click *AI breakdown*, enter "Build and deploy a personal portfolio website", generate, edit the suggestions, then save. A parent task with AI subtasks appears, marked **AI**, with a progress bar.
6. **Document Q&A.** Upload a PDF/DOCX/TXT and watch it get chunked and indexed. Click the eye icon to see its chunks. Ask a question and show the answer with `[n]` citations and the **Sources used** panel (file, chunk, similarity score, highlighted text).
7. **Semantic Search.** Search "rules for releasing to production": the deployment section is found even though the words differ, with a similarity score per passage.
8. **AI Agent.** Try *"Help me prepare for Review 2 using the project guidelines."* Expand **Agent workflow** to show understand → plan → decide → retrieve → review tasks → generate subtasks → respond. Click **Add to my tasks**. Follow up in the same session with *"Create tasks for this plan"* or *"What should I do first?"*; the right panel shows the session memory.
9. **Analytics & predictions.** Show the velocity, backlog forecast, deadline-risk table, goal forecasts, the completion ring, status and priority charts, daily task activity, AI usage by type, and the activity feed. Switch between 7/14/30 days.
10. **Admin.** Log in as `admin@example.com`, open the Admin Panel: platform stats, user management (disable an account and show that it can no longer log in), storage and vector database details, API docs link.
11. **Profile.** Change name or password, then log out.

---

## 13. Common errors and fixes

| Problem | Fix |
|---|---|
| `'python' is not recognized` | Reinstall Python and tick **Add python.exe to PATH**, or use `py -3.11` instead of `python`. |
| `pip install` fails on `faiss-cpu` or `torch` | Use Python **3.10 to 3.12** (64-bit). Check with `python --version`. Delete `backend\venv` and run `setup.bat` again. |
| `Could not load local embedding model ... falling back to hash embeddings` in the backend console | The model could not be downloaded (no internet, proxy or firewall). The app keeps working with lower-quality retrieval. Connect to the internet and restart the backend; indexes rebuild automatically. |
| Very slow first upload or first start | The embedding model loads once (a few seconds) and downloads on the first run. Later starts are fast. |
| Top bar shows **Backend unreachable**, or "Cannot reach the backend server" | Start the backend (`start-backend.bat`) and check http://127.0.0.1:8000/api/health. |
| `[Errno 10048] address already in use` / port 8000 or 5173 busy | Close the other program, or find it with `netstat -ano | findstr :8000` and end it with `taskkill /PID <pid> /F`. |
| "AI generation is not configured" | Add `LLM_API_KEY` in `backend\.env` and restart the backend. |
| "The AI provider rejected the API key (401)" | Wrong or expired key; copy it again without spaces. |
| "Model or endpoint not found (404)" | `LLM_MODEL` or `LLM_BASE_URL` does not match the provider (see section 10). |
| "The model ... is not available" / `model_decommissioned` | The provider retired that model. For Groq set `LLM_MODEL=openai/gpt-oss-20b` in `backend\.env` and restart. |
| "The AI provider returned an empty response" | The reasoning model ran out of tokens. Set `LLM_REASONING_EFFORT=low` or use a non-reasoning model. |
| "Your account has been disabled by an administrator" | An admin turned the account off; re-enable it in the Admin Panel. |
| "Administrator access required" | Log in with an admin account (`admin@example.com`). |
| "rate limit was reached (429)" | Free tiers have per-minute limits. Wait a minute or switch to a smaller model. |
| "No readable text was found in this file" | The PDF is scanned images. Use a text PDF or export the document to DOCX/TXT. |
| "Your session expired" | Tokens last 12 hours. Log in again (adjust `JWT_EXPIRE_MINUTES`). |
| `npm` errors / `vite` not found | Install Node 18+ and run `npm install` inside `frontend`. Delete `frontend\node_modules` and retry if it was interrupted. |
| PowerShell blocks `venv\Scripts\Activate.ps1` | Use Command Prompt, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. |
| Want a clean database | Stop the backend, delete `backend\data`, run `python seed.py`. |
