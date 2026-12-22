# Milestone 3: Search

## What was built

- Each chunk gets an **embedding**: 768 numbers that represent its meaning.
- Three searches over one repository: **keyword**, **vector** and **hybrid**.
- Indexing that survives rate limits and restarts without repeating finished work.

## The three searches

| Search | How it works | Good at |
|---|---|---|
| Keyword | BM25 over the words in the code | Exact names, such as `derive_key` |
| Vector | Compares the question's embedding with every chunk's | Meaning, when the words differ |
| Hybrid | Runs both and merges them by rank | Questions of either kind |

A real example from `pallets/itsdangerous`: "protect against timing attacks when comparing" has no useful word in common with the code. Keyword search found nothing. Vector search put `SigningAlgorithm.verify_signature`, which does the safe comparison, third.

One example proves little. Milestone 4 measures all three on about 30 questions.

## Decisions

**Why BM25 and not Postgres's built-in `ts_rank`?** `ts_rank` doesn't know how rare a word is, so `self` would count as much as `cookie`. BM25 gives rare words more weight. It is one SQL query, and Postgres still does the matching.

**Why split names?** Someone searching for "user" should find `getUserById`. Each name is stored whole and in parts.

**Why Reciprocal Rank Fusion?** BM25 scores and vector distances are on different scales, so adding them is meaningless. RRF uses only positions: each search gives a chunk `1 / (60 + position)`, and the two are added. A chunk that both searches like rises to the top.

**Why no vector index?** A repository has at most 2,000 chunks, so Postgres compares them all and the answer is exact. An approximate index could miss results.

**Why add the file path and name before embedding?** A method called `get` means little alone. `src/flask/sessions.py SecureCookie.get` gives the model context.

**Why different text for questions and code?** Google's documentation for this model says to mark each text's role: `task: code retrieval | query: ...` for a question and `title: ... | text: ...` for code.

**What if Google is down or the limit is used up?** Hybrid search falls back to keywords and says so in the reply. A weaker answer beats an error.

## Working within the free limit

When this was tested, the free tier allowed **100 chunks a minute and 1,000 a day**. Each question also uses one. Flask has 1,038 chunks, so it can't be indexed in a single day, and nobody else could index anything that day either.

- Vectors are saved after every batch. If a job fails, submitting the link again continues from there.
- Each chunk stores a hash of its embedded text. If a new commit leaves a function unchanged, its vector is copied instead of requested again.
- For a per-minute limit, the code waits as long as Google asks. For a daily limit, it stops and says so.

## A bug worth remembering

While Flask was indexing, Neon closed a connection for being "idle in transaction". By default, FastAPI keeps a request's database session open until its background tasks finish, so every long job held one of our five connections. Short tests never showed it. Closing the session as soon as the route returns fixed it, and a test now checks that no connection is in use during a download.

## Interview questions to practise

1. **What is an embedding?** A list of numbers from a model trained so that texts with similar meanings get similar numbers. We compare them with cosine distance, which measures the angle between them.
2. **When does vector search fail?** On exact names and rare identifiers the model has no feeling for. Keyword search covers those.
3. **When does keyword search fail?** When the question uses different words from the code. Vector search covers that.
4. **Why is 60 the constant in RRF?** It is the commonly used value. It softens the gap between the first few positions, so one search can't dominate. The evaluation can test others.
5. **How do you stop one repository's code appearing in another's results?** Every query filters by `repository_id`, and a test checks all three modes.
6. **Could a question inject SQL?** No. Values are sent separately from the SQL, and each word is quoted before it enters the text-search expression. Tests try hostile input.
7. **What happens if you change the embedding model?** The model name is stored with each repository. If it doesn't match, vector search refuses to compare, and submitting the link again rebuilds the vectors.
