# Codebase Explainer

Paste a public GitHub repository link, ask questions about the code, and get answers that cite exact files and line numbers.

**Try it: [codebase-explainer-topaz.vercel.app](https://codebase-explainer-topaz.vercel.app)**. After a quiet spell the free server needs about a minute to wake up.

- **Python and C++**, split into real functions and classes instead of fixed-size pieces.
- **Hybrid search**: by keyword and by meaning, combined.
- **Citations checked by the server**: a citation to lines the model wasn't shown is removed.
- **Accounts and saved chats**, with usage limits that keep the site inside free hosting.

**Status:** online, with all nine planned milestones finished.

## How it works

```mermaid
flowchart LR
    B[Browser] --> V[Vercel<br/>React app]
    V -->|/api, with a secret key| F[Render<br/>FastAPI]
    F --> D[(Neon<br/>Postgres + pgvector)]
    F -->|embeddings and answers| M[Gemini]
    F -->|download only, never run| G[GitHub]
```

**Adding a repository:** download the archive → read it in memory → split each file into functions and classes → embed each piece → store it.

**Asking a question:**

```mermaid
flowchart LR
    Q[Question] --> K[Keyword search]
    Q --> E[Meaning search]
    K --> R[Combine the rankings]
    E --> R
    R --> P[Best 8 pieces, with line numbers]
    P --> L[Gemini writes an answer]
    L --> C[Server checks every citation]
    C --> S[Streamed to the browser and saved]
```

| Folder | Contents |
|---|---|
| `backend/app` | API, settings and database tables |
| `backend/app/ingest` | Safe download, archive reading and code chunking |
| `backend/alembic` | Database migrations |
| `backend/tests` | Tests that run against a real Postgres |
| `backend/eval` | Search questions, scoring script and results |
| `frontend/src` | React app |
| `docs` | Design notes for each milestone |
| `render.yaml`, `frontend/vercel.json` | Hosting setup ([how to deploy](docs/milestone-9-deployment.md)) |

## How good is the search?

Measured on 40 questions with known right answers, at fixed commits. The app sends the best 8 pieces to the model.

| Search | Flask, 30 questions: top 5 | top 8 | cxxopts (C++), 10 questions: top 5 | top 8 |
|---|---|---|---|---|
| Keyword | 50% | 63% | 60% | 60% |
| Vector (meaning) | 80% | 87% | 70% | 90% |
| Hybrid, used by the app | 77% | 83% | 70% | 80% |

Hybrid found every Flask question that names something in the code (10 of 10 in the top 5), but vector search did better on reworded questions. [What the results mean, and their limits](docs/milestone-4-evaluation.md).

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
| New accounts per network address | 10 a day |
| Login attempts per network address | 50 in 15 minutes |
| New pieces of code embedded on the whole site | 700 a day (setting `DAILY_CHUNKS`) |

They are in `backend/app/usage.py`, except the last, which is in `backend/app/config.py`.

## Keeping secrets out of Git

`.env` files are ignored. Turn on the pre-commit check once per clone:

```powershell
git config core.hooksPath .githooks
```

GitHub Actions runs the same check on every push.
