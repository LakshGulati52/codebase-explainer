# Milestone 1: Foundation

## What was built

- A FastAPI backend with two health checks
- Eight database tables, created by a migration
- A React page that waits for the backend to wake up
- Automated tests and a secret check on GitHub

## Decisions

**Two health checks.** `/api/health` only says the process is running. `/api/health/ready` also queries the database. If the host used the second one, a short database outage would make it restart a healthy server.

**Migrations instead of creating tables at startup.** A migration is a versioned script, so every database reaches the same structure in the same order. A test fails if the models change without a migration.

**Full file text is stored.** The code viewer can then show the exact version that was indexed, even if the repository changes or is deleted.

**A repository row is one commit.** Line numbers only make sense for a fixed version of the code.

**`search_vector` is a generated column.** Postgres updates it whenever `search_text` changes, so the two can't disagree. It uses the `simple` configuration, because English rules would drop words like `for` and `is` that matter in code.

**`repository_id` is on chunks as well as files.** This is deliberate duplication: every search filters by repository, and this avoids a join.

**No vector index yet.** Each search covers one repository of at most about 2,000 chunks, so comparing every vector is exact and should be fast. An approximate index such as HNSW costs storage and can miss results. We can measure before adding one.

**Only a hash of the login token is stored.** Someone who reads the database can't use what they find to log in.

**Tests use a real Postgres.** SQLite has neither pgvector nor Postgres full-text search, so passing there would prove little.

**One origin.** The browser calls `/api` on the frontend's own address and a proxy forwards it. This avoids CORS setup and lets login cookies work normally.

## Interview questions to practise

1. **Why Postgres and not a dedicated vector database?** One system holds users, chats, code, keywords and vectors. Deleting a repository removes everything in one transaction. At this size a separate vector database adds work without a clear benefit.
2. **What does `pool_pre_ping` do?** Neon sleeps when idle and drops connections. The pool tests each connection before use and replaces dead ones.
3. **Why 768 dimensions?** It is a trade-off: smaller vectors use less storage and compare faster, but may lose some accuracy. The evaluation in milestone 4 can test it.
4. **Why synchronous database code in FastAPI?** FastAPI runs normal `def` routes in a thread pool, so they don't block the server. It is simpler, and this app expects little traffic.
5. **What happens when a user is deleted?** Foreign keys with `ON DELETE CASCADE` remove their sessions, chats and messages.
6. **How do you keep keys out of Git?** `.env` is ignored, a pre-commit hook scans staged changes, and GitHub Actions scans again. If a key ever leaks, it must be revoked, because deleting the file leaves it in Git history.
