# Spec: Login and Logout

## Overview
Step 2 lets people create accounts, but there is still no way to sign in:
`GET /login` only renders a form (submitting it returns 405) and `/logout` is a
string-returning stub. This step adds session-based authentication using
Flask's built-in signed-cookie `session`: `POST /login` checks the email and
password against the `users` table with werkzeug's `check_password_hash`, stores
the user's id and name in the session, and redirects to the home page (`/`);
`GET /logout` clears the session and returns the user to the login page. The
navbar becomes session-aware so signed-in users see their name and a "Sign out"
link instead of "Sign in / Get started". Every later step (profile, adding,
editing and deleting expenses) depends on knowing who the current user is, so
this is the foundation for all logged-in features.

## Depends on
- **Step 1 — Database setup:** `users` table, `get_db()` (complete)
- **Step 2 — Registration:** `get_user_by_email()`, `app.secret_key`, flash
  rendering in `login.html`, `.auth-success` style (complete, merged in PR #2)

## Routes
- `GET /login` — render the sign-in form; if already signed in, redirect to
  `url_for('landing')` — public (exists; extend)
- `POST /login` — validate credentials; on success clear and set the session,
  redirect to `url_for('landing')` (home page); on failure re-render `login.html` with a
  generic error and the entered email, status 401 — public
- `GET /logout` — clear the session, flash "You have been signed out.", redirect
  to `url_for('login')` — public (safe to hit when already signed out)
- `GET /register` — additionally: if already signed in, redirect to
  `url_for('landing')` — public (exists; small change)

## Database changes
No database changes. The existing `users` table and the Step 2 helper
`get_user_by_email(email)` in `database/db.py` are sufficient — the route reads
`password_hash` from the returned row.

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html`
    - repopulate the email input after a failed submit
      (`value="{{ email or '' }}"`); never repopulate the password
    - (flash rendering and `url_for('login')` action already exist from Step 2)
  - `templates/base.html`
    - navbar: if `session.user_id` is set, show the user's name
      (`session.user_name`) and a "Sign out" link to `url_for('logout')`;
      otherwise keep the existing "Sign in" / "Get started" links
    - footer: replace hardcoded `/terms` and `/privacy` with
      `url_for('terms')` / `url_for('privacy')` (CLAUDE.md rule; file is being
      modified anyway)

## Files to change
- `app.py`
  - import `session` and `check_password_hash`
  - set `app.config["SESSION_COOKIE_SAMESITE"] = "Lax"` (HttpOnly is already
    Flask's default)
  - `login` route → `methods=["GET", "POST"]` with the behaviour above
  - replace the `logout` stub with the real implementation and move it out of
    the "Placeholder routes" section
  - `register` route: redirect signed-in users to home on GET
- `templates/login.html` — see Templates
- `templates/base.html` — see Templates
- `static/css/style.css` — style for the signed-in navbar name (e.g.
  `.nav-user`), using CSS variables only
- `tests/test_registration.py` — move shared fixtures out (see below)
- `CLAUDE.md` — routes table: `GET/POST /login` and `GET /logout` implemented

## Files to create
- `tests/conftest.py` — shared `flask_app` and `client` fixtures (temp DB via
  monkeypatched `database.db.DB_PATH`, imported from the existing
  `tests/test_registration.py` so both test files reuse them)
- `tests/test_login_logout.py` — pytest tests for the login/logout flow

## New dependencies
No new dependencies. `flask.session` and `werkzeug.security` are already
available via `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — the route must use `get_user_by_email()`, never
  run SQL itself
- Passwords hashed with werkzeug — verify with `check_password_hash`; never
  compare plain text, never log or re-render the password
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Use `url_for()` for every redirect and every link in templates
- Normalise the email the same way as registration: strip + lowercase
- Login validation is presence-only (email and password non-empty) — do **not**
  apply the 8-character registration rule, so the seeded `demo@spendly.com` /
  `demo123` account can sign in
- One generic error for unknown email *and* wrong password:
  "Invalid email or password." — never reveal which one was wrong
- Empty fields: "Please enter your email and password."
- On successful login call `session.clear()` before setting `user_id` and
  `user_name` (prevents session fixation / stale data)
- Store only `user_id` and `user_name` in the session — never the hash
- Do not implement `/profile` or any expense route; after login the user lands
  on the home page (`url_for('landing')`), not the profile stub
- Do not add a `login_required` decorator yet — no protected route exists until
  Step 4

## Definition of done
- [ ] `GET /login` renders the form with no error when signed out
- [ ] Signing in with valid credentials (e.g. a user created via `/register`)
      redirects to the home page `/` and the navbar shows the user's name and
      "Sign out"
- [ ] The seeded demo account `demo@spendly.com` / `demo123` can sign in
- [ ] Email is matched case-insensitively (`Demo@Spendly.com` works)
- [ ] Wrong password shows "Invalid email or password." with status 401, keeps
      the email in the field, and leaves the session empty
- [ ] Unknown email shows the same "Invalid email or password." message
- [ ] Empty email or password shows "Please enter your email and password."
- [ ] Visiting `/login` or `/register` while signed in redirects to the home page `/`
- [ ] `/logout` clears the session, redirects to `/login`, shows
      "You have been signed out.", and the navbar reverts to "Sign in /
      Get started"
- [ ] `/logout` while already signed out still redirects to `/login` without
      error
- [ ] Footer Terms and Privacy links use `url_for()` and still work
- [ ] New navbar styling uses only CSS variables
- [ ] `pytest` passes — both `tests/test_registration.py` and
      `tests/test_login_logout.py`, sharing fixtures from `tests/conftest.py`
- [ ] App starts on port 5001 without errors
