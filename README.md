# Codebase Explainer

Paste a public GitHub repository link, ask questions about the code, and get answers that cite exact files and line numbers.

**Status:** milestone 1 of 9 (foundation) is built. Indexing, search and answers come next.

## How it will work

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
| `backend/alembic` | Database migrations |
| `backend/tests` | Tests that run against a real Postgres |
| `frontend/src` | React app |
| `docs` | Design notes for each milestone |

## Run it on Windows

You need Python 3.13, Node 22 and a Postgres database with pgvector, such as a free [Neon](https://neon.com) project.

**Backend**, in PowerShell from the project folder:

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Put your connection string in `backend/.env`, then:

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

## Tests

The database tests **erase** the database they use, so they only read `TEST_DATABASE_URL`, never `.env`. Use a separate, empty database. Without that variable, those tests are skipped; GitHub Actions always runs them.

```powershell
$env:TEST_DATABASE_URL = "postgresql://..."
cd backend; .venv\Scripts\python -m pytest
cd ../frontend; npm test
```

## Keeping secrets out of Git

`.env` files are ignored. Turn on the pre-commit check once per clone:

```powershell
git config core.hooksPath .githooks
```

GitHub Actions runs the same check on every push.
