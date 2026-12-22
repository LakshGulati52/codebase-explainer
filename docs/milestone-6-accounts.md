# Milestone 6: Accounts

## What was built

- Sign up, log in and log out, with an email and password
- Saved chats that only their owner can see
- Follow-up questions that understand what came before
- Usage limits, for each person and for the whole site

| File | Job |
|---|---|
| `app/accounts.py` | Password hashing and login sessions |
| `app/usage.py` | Every limit, and the code that counts |
| `app/chats.py` | Saving and loading conversations |
| `app/routes/auth.py`, `app/routes/chats.py` | The API routes |

## How login works

1. The password is hashed with **scrypt** and a random salt. The password itself is never stored.
2. Logging in creates a random 256-bit token. The browser gets it in a cookie, and the database stores only its SHA-256 hash.
3. On each request, the server hashes the cookie and looks for a session that hasn't expired.
4. Logging out deletes the session on the server, so even a copied cookie stops working.

| Cookie setting | What it does |
|---|---|
| `HttpOnly` | JavaScript can't read it, so an injected script can't steal it |
| `Secure` | Sent only over HTTPS. Browsers make an exception for localhost |
| `SameSite=Lax` | Another website can't make the browser send it with a POST |

## Decisions

**Why sessions and not JWTs?** A JWT stays valid until it expires, so logging out doesn't really end it. A session is one database row we can delete. The cost is one small query per request.

**Why a slow hash for passwords and a fast one for tokens?** People choose guessable passwords, so each guess must be expensive. A random 256-bit token can't be guessed at any speed.

**Why scrypt?** It is in Python's standard library, so it adds no dependency, and OWASP lists these settings (N=2^14, r=8, p=5). Argon2id is OWASP's first choice, but needs a package.

**Why cap hashing at four at once?** Each hash uses 16 MB. A burst of logins could otherwise use up a small server's memory.

**Why count usage in Postgres?** Counts in memory disappear on restart, and free hosts restart often. One `INSERT ... ON CONFLICT` statement counts and checks, so two requests at the same moment can't both take the last place. A test sends 20 at once.

**Why limits for the whole site too?** Anyone can make several accounts, and they all share one Gemini allowance.

**Why is the chat saved only after the answer finishes?** A failed answer then leaves no half-written message or empty chat. The cost: closing the page early loses that answer.

**How do follow-ups work?** "Why does it do that?" has nothing to search for. So the code cited in the last answer is added to the search results, and the last three exchanges go into the prompt. This needs no extra model call.

**Why "not found" for someone else's chat?** "Not allowed" would confirm that the chat exists.

## Problems found by testing

- **Rejected passwords were sent back.** FastAPI repeats invalid input in its error message. For a password containing broken Unicode, that also crashed the request. Errors no longer include the input.
- **The first real follow-up got a poor answer.** Asked why `Signer` doesn't use `==`, the model said the sources didn't explain it. Its rules allowed only the sources. It may now explain with general knowledge, starting with "In general", and it correctly described timing attacks. That answer did mention `compare_digest` without a citation, so the citing rule isn't always followed.

## Known gaps

- **Emails aren't confirmed**, and there is no password reset. Both need an email service.
- **Sign-up reveals whether an email is registered.** Hiding that also needs email. Login doesn't reveal it.
- **Ten wrong guesses lock an email for 15 minutes**, so someone could lock another person out on purpose. Limits by network address would help, and depend on the host chosen in milestone 9.

## Interview questions to practise

1. **What is a salt for?** Two people with the same password get different hashes, so an attacker can't use a precomputed table or crack many at once.
2. **What is CSRF, and how do you stop it?** Another site makes your browser send a request with your cookie. `SameSite=Lax` keeps the cookie off cross-site POSTs, and the API accepts data only as JSON, which a plain form can't send.
3. **What is XSS, and does `HttpOnly` stop it?** It is an attacker's script running in your page. `HttpOnly` stops it stealing the cookie, but it could still act as you while the page is open. The page must also show answers as text.
4. **Why hash a dummy password when the email doesn't exist?** Otherwise an unknown email would get a faster reply, which reveals who has an account.
5. **How do you know no route was left unprotected?** A test reads the full list of routes and checks that each one, except a short public list, refuses visitors who aren't logged in.
6. **What happens if the database leaks?** Emails and chats would be exposed. Passwords would have to be guessed one by one, slowly, and the session hashes can't be used to log in.
