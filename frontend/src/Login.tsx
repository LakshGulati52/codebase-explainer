import { useState, type FormEvent } from "react";
import { api, type Account } from "./api";
import { Line } from "./Line";

const MIN_PASSWORD = 10;

export function Login({ onLogIn }: { onLogIn: (account: Account) => void }) {
  const [isNew, setIsNew] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    setBusy(true);
    setError("");
    try {
      onLogIn(await (isNew ? api.signUp : api.logIn)(email, password));
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <section className="pitch">
        <h1>Codebase Explainer</h1>
        <p>Ask about any public Python or C++ repository on GitHub. Every answer shows the lines it came from.</p>
        <Example />
      </section>
      <form onSubmit={submit}>
        <h2>{isNew ? "Create an account" : "Log in"}</h2>
        <label htmlFor="email">Email</label>
        <input id="email" name="email" type="email" autoComplete="email" maxLength={254} required />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete={isNew ? "new-password" : "current-password"}
          minLength={isNew ? MIN_PASSWORD : undefined}
          maxLength={128}
          aria-describedby={isNew ? "password-hint" : undefined}
          required
        />
        {isNew && (
          <p id="password-hint" className="quiet">
            At least {MIN_PASSWORD} characters. It can't be reset yet, so keep it somewhere safe.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          {isNew ? "Create account" : "Log in"}
        </button>
        <button
          type="button"
          className="link"
          onClick={() => {
            setIsNew(!isNew);
            setError("");
          }}
        >
          {isNew ? "I already have an account" : "Create an account"}
        </button>
      </form>
    </main>
  );
}

/** A real answer about pallets/itsdangerous, shown as a picture of what the app does. */
function Example() {
  return (
    <figure>
      <p className="question">How is the signing key derived?</p>
      <p>
        With <code>hmac</code>, the salt is mixed into the secret key and the digest is returned
        <span className="cite">1</span>
      </p>
      <div className="code">
        <pre>
          <Line number={206} text={'elif self.key_derivation == "hmac":'} />
          <Line number={207} text="    mac = hmac.new(secret_key, digestmod=self.digest_method)" cited />
          <Line number={208} text="    mac.update(self.salt)" cited />
          <Line number={209} text="    return mac.digest()" cited />
          <Line number={210} text={'elif self.key_derivation == "none":'} />
        </pre>
      </div>
      <figcaption>Example from pallets/itsdangerous, src/itsdangerous/signer.py</figcaption>
    </figure>
  );
}
