# Milestone 9: Deployment

## Where each part runs

| Part | Host | Why |
|---|---|---|
| React app | Vercel | Always awake, so the page opens at once |
| FastAPI | Render, Singapore | Runs Python for free, in the same region as the database |
| Database | Neon, Singapore | Postgres with pgvector |

Every request can ask the database several questions, so keeping those two close matters most.

## Put it online

`render.yaml` and `frontend/vercel.json` must be on `main` first.

**1. Render**

1. Sign up at [render.com](https://render.com) with GitHub.
2. Choose **New → Blueprint** and pick this repository. Render reads `render.yaml`.
3. Paste `DATABASE_URL` and `GEMINI_API_KEY` from `backend/.env` when it asks for them.
4. When the service is live, copy its address (`https://….onrender.com`). Under **Environment**, copy the `SITE_KEY` that Render made.

**2. Vercel**

1. Sign up at [vercel.com](https://vercel.com) with GitHub, choose **Add New → Project**, and import this repository.
2. Set **Root Directory** to `frontend`.
3. Add two environment variables: `BACKEND_URL` (the Render address, without a `/` at the end) and `SITE_KEY`.
4. Deploy.

Type or paste the secrets only into those pages, never into chat, an issue or a file in Git.

After that, a push to `main` updates the website, and updates the backend once GitHub's tests pass.

## Safety added for a public site

| Risk | Protection |
|---|---|
| Someone calls the backend directly and fakes their network address | Vercel adds a secret `SITE_KEY` to each request. Without it the answer is 403 |
| One person makes many accounts | Limits per network address, as well as per account and for the whole site |
| A huge request fills the memory | Bodies stop at 64 KB, before the login check |
| Strangers use up the free embedding allowance | At most 700 new pieces of code a day, so questions still work |
| An injected script | A Content Security Policy: the page can only run our own files and only talk to our own site |
| Another site shows ours in a frame to trick people into clicking | `frame-ancestors 'none'` |

## Tested before going online

A small local program applied the real `vercel.json` in front of the backend, with a site key set. In a browser, with the security policy on, I signed up, indexed cxxopts, asked a question, and opened a citation. GitHub and the embeddings were replaced by fakes; the answer came from Gemini.

**Memory:** Render's free server has 512 MB. On Windows, the backend peaked at 116 MB while indexing LevelDB (1,674 chunks) and at 175 MB during 20 logins at once.

**After going online:** the page, the security headers and the database connection work. Calling the backend directly gives 403. A login attempt with a faked `X-Forwarded-For` was counted under the real address, so the limits per network work.

## Decisions

**Why does the browser only talk to Vercel?** One address means the login cookie simply works, and no cross-site access has to be opened up.

**Why run migrations when the server starts?** Render's free plan has no separate step for it. With a single server, two can't run at once. If a migration fails, the new version doesn't start.

**Free or paid embeddings?** The free tier embeds 1,000 texts a day for everyone together. A large repository can take three days, but it continues where it stopped, and repositories already indexed work at once. With paid Gemini, a repository costs a few cents, and `DAILY_CHUNKS` can be raised. On the free tier, Google may use what is sent to improve its products.

## Known limits

- After 15 minutes without visitors, Render puts the backend to sleep. The next visitor waits about a minute and sees a message. If the page was already open, reads such as opening cited code are retried until the server is awake. Questions and sign-ups are never sent twice: after 10 quiet minutes the page wakes the server with a harmless request first.
- If it goes to sleep while indexing, the job stops. Submitting the link again continues it.
- Development and the live site share one database for now. Before real users arrive, development should get its own Neon branch.
- Email addresses aren't confirmed, and there is no password reset.

## Interview questions to practise

1. **What happens when I open your link?** Vercel sends the page. The page calls `/api`, which Vercel passes to Render, waking it if needed.
2. **Why isn't `X-Forwarded-For` safe by itself?** Anyone can send that header. We only trust it when the site key proves that Vercel wrote it.
3. **How do you keep secrets safe?** They are only in the hosts' settings and an ignored file, and a scan checks every commit.
4. **What would you change for 10,000 users?** Move indexing to a separate worker with a queue, add an index for vector search, use paid embeddings, and keep the server awake.
