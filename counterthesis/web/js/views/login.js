// Sign-in, shown when the server runs in password mode
// (meta.auth.required && !meta.auth.authenticated).
import { api } from "../api/client.js";
import { BRAND_NAME, BRAND_TAGLINE } from "../contracts.js";
import { html, useRef, useState } from "../html.js";
import { loadMeta } from "../meta.js";
import { usePageTitle } from "../page.js";
import { Field } from "../ui/fields.js";

function messageFor(err) {
  if (err.status === 401) return "That password is not right. Check it and try again.";
  if (err.status === 429) return "Too many attempts. Wait five minutes, then try again.";
  return err.message || "Could not sign in. Try again.";
}

export function Login({ meta }) {
  usePageTitle("Sign in");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef(null);
  const brand = (meta && meta.brand) || {};

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    if (!password) {
      setError("Enter the password.");
      if (input.current) input.current.focus();
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.login(password);
      const next = await loadMeta();
      if (!next || !next.auth || !next.auth.authenticated) {
        setError("Signed in, but the session did not start. Check that this browser accepts cookies for this address, then try again.");
      }
    } catch (err) {
      setError(messageFor(err));
      setPassword("");
      if (input.current) input.current.focus();
    } finally {
      setBusy(false);
    }
  };

  return html`
    <div class="page">
      <div class="login">
        <div class="login-head">
          <h1 class="page-title">Sign in</h1>
          <p class="quiet">This ${brand.name || BRAND_NAME} install is protected by a password its owner set.</p>
        </div>
        <form class="login-form" onSubmit=${submit} novalidate>
          <${Field} label="Password" error=${error}>
            ${(attrs) => html`
              <input
                class="input"
                type="password"
                name="password"
                autocomplete="current-password"
                autofocus
                required
                ref=${input}
                value=${password}
                onInput=${(event) => setPassword(event.target.value)}
                ...${attrs}
              />
            `}
          <//>
          <div>
            <button type="submit" class="button button-primary" disabled=${busy} aria-busy=${busy ? "true" : null}>${busy ? "Signing in" : "Sign in"}</button>
          </div>
        </form>
        <p class="login-tagline">${brand.tagline || BRAND_TAGLINE}</p>
      </div>
    </div>
  `;
}
