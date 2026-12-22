# Milestone 2: Indexing

## What was built

A link goes in, and stored functions and classes come out:

1. `github.py` checks the link, finds the latest commit and downloads its archive.
2. `archive.py` reads the Python files out of the archive, in memory.
3. `chunking.py` splits each file into chunks with exact line numbers.
4. `service.py` runs those steps in the background and saves the result.

| Real repository | Files | Chunks | Time | Result |
|---|---|---|---|---|
| pallets/flask | 80 | 1,038 | 2.8 s | Ready |
| psf/requests | 36 | 775 | 3.9 s | Ready |
| django/django | over 500 | - | 3.0 s | Refused: too many source files |
| expressjs/express | 0 | - | 1.8 s | Refused: no Python files |

These are single runs on a laptop with a local database, so treat the times as rough. The backend's peak memory was 131 MB; the free server has 512 MB.

## How chunking works

- Each function or method is one chunk, with its decorators and the comment directly above it.
- A class's other lines (header, docstring, attributes) are `class` chunks.
- Other top-level code, such as imports, is `module` chunks.
- A chunk over 120 lines or 6,000 characters is split, at a blank line if possible.

The code labels every line with its owner, then groups neighbouring lines with the same owner. That guarantees **every non-blank line is in exactly one chunk**. Tests check this on the real source code of FastAPI and Alembic.

## How untrusted repositories are handled

| Risk | Protection |
|---|---|
| A link that makes the server call an internal address | Only `github.com/owner/name` is accepted, and we build the download address ourselves. Redirects are not followed. |
| A huge download | Bytes are counted as they arrive, and it stops at the limit |
| A small archive that expands enormously ("zip bomb") | Unpacked bytes are counted too |
| Paths like `../../etc/passwd`, or links to other files | Nothing is written to disk, and links are ignored |
| Malicious code | It is parsed as text, never imported or run |
| A file built to crash the parser | No recursion in our code, plus size limits and tests with hostile files |
| A private repository | Refused, even if our GitHub token could read it |

## Decisions

**Why chunk by function, not every 500 characters?** A function is a complete idea. Fixed-size pieces cut functions in half, which gives worse matches and citations that point at half a function.

**Why tree-sitter and not Python's `ast`?** `ast` rejects a file with any syntax error, including Python 2 code. tree-sitter returns the parts it understood, and the same library supports C++, which comes in milestone 8.

**Why download an archive instead of using `git clone`?** It is one request without the project's history, and it needs no Git program on the server.

**Why a background job?** Indexing takes seconds, and longer once embeddings are added. The request returns at once with an ID, and the page asks for the status.

**Why no job queue such as Celery?** It would need another paid service. The cost is that a restart loses the running job, so jobs still unfinished after 10 minutes are marked as failed and can be retried.

**What if two people submit the same repository?** The database has a unique rule on owner, name and commit. `INSERT ... ON CONFLICT` lets only one request create the row, so only one job starts.

## Known limits

- A severe syntax error can still hide some functions after it. Their lines are stored and searchable, but without a function name.
- Many chunks are only one or two lines long, such as a single constant between functions. Milestone 4 will show whether that hurts search.
- Anyone who can reach the API can start a job. Login and per-user limits come in milestone 6, before deployment.

## Interview questions to practise

1. **What is SSRF and how did you prevent it?** Server-side request forgery means tricking a server into calling an address the attacker chose. The user's link is never fetched. We take two checked names from it and use fixed hosts.
2. **Why not trust the `Content-Length` header?** It can be missing or wrong. Only the bytes that actually arrive count.
3. **How do you know the line numbers are right?** Each chunk's text must equal those lines of the file, and tests check that on real code. I also compared chunks from Flask with GitHub's own copy.
4. **Why is saving done in one transaction?** If it fails halfway, everything rolls back. Nobody sees a partly indexed repository.
5. **Why use a stack instead of recursion?** Python limits recursion depth, so a file with hundreds of nested blocks could crash a recursive version.
