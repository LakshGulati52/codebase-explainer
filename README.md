# Codebase Explainer

Paste a public GitHub repository link, ask questions about the code, and get answers that cite exact files and line numbers.

**Status:** milestones 1 to 3 and 5 to 8 of 9 are built. It can download a public repository, split its Python and C++ code into functions and classes, search them by keyword, by meaning, or both, and stream answers whose citations the server has checked. People can sign up, ask in the browser, click a citation to see the code, and come back to saved chats. Milestone 4, measuring search quality, is in progress.

## How it works

```mermaid
flowchart LR
    U[Browser: React] -->|/api| A[FastAPI]
    A --> D[(Postgres + pgvector)]
    A -->|download only, never run| G[GitHub]
    A -->|embeddings and answers| M[Gemini]
```

| Folder | Contents |
|---|---|
| `backend/app` | API, settings and database tables |
| `backend/app/ingest` | Safe download, archive reading and code chunking |
| `backend/alembic` | Database migrations |
| `backend/tests` | Tests that run against a real Postgres |
| `frontend/src` | React app |
| `docs` | Design notes for each milestone |

## Run it on Windows

You need Python 3.13, Node 22, a Postgres database with pgvector, such as a free [Neon](https://neon.com) project, and a free [Gemini API key](https://aistudio.google.com/apikey).

**Backend**, in PowerShell from the project folder:

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Put your connection string and Gemini key in `backend/.env`, then:

```powershell
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload
```

**Frontend**, in a second window:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

Create an account, paste a link such as `https://github.com/pallets/itsdangerous`, and ask a question once it is ready. On the free Gemini tier, expect about a minute for every 100 pieces of code, and at most 1,000 pieces a day.

The API can also be tried on its own at http://localhost:8000/docs.

## Tests

The database tests **erase** the database they use, so they only read `TEST_DATABASE_URL`, never `.env`. Use a separate, empty database. Without that variable, those tests are skipped; GitHub Actions always runs them.

```powershell
$env:TEST_DATABASE_URL = "postgresql://..."
cd backend; .venv\Scripts\python -m pytest
cd ../frontend; npm test
```

## Repository limits

Repositories are untrusted input. Their code is parsed, never run, and never written to disk.

| Limit | Value |
|---|---|
| Compressed download | 25 MB |
| Unpacked archive | 200 MB |
| Source files | 500, and 10 MB in total |
| One source file | 200 KB (larger files are skipped and counted) |
| Chunks | 2,000 |

They are all in `backend/app/ingest/limits.py`.

## Usage limits

| Limit | Value |
|---|---|
| Questions and searches per user | 30 a day |
| Questions and searches on the whole site | 500 a day |
| Repository links per user | 10 a day |
| Login attempts per email | 10 in 15 minutes |
| New accounts on the whole site | 100 a day |

They are all in `backend/app/usage.py`.

## Keeping secrets out of Git

`.env` files are ignored. Turn on the pre-commit check once per clone:

```powershell
git config core.hooksPath .githooks
```

GitHub Actions runs the same check on every push.
