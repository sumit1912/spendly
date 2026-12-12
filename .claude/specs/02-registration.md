# Spec: Registration

## Overview
This step makes the existing registration page functional. `GET /register`
already renders `register.html`, but submitting the form does nothing because
no route accepts `POST`. This feature adds server-side handling: validate the
submitted name, email and password, reject duplicate emails, hash the password
with werkzeug, store the new user in the `users` table, and redirect to the
login page with a success message. It is the first user-facing feature built on
the data layer from Step 1, and it is a prerequisite for login/logout (Step 3)
and the profile page (Step 4), which both need real user accounts to exist.

## Depends on
- **Step 1 — Database setup:** `users` table, `get_db()`, `init_db()` in
  `database/db.py` (complete).

## Routes
- `GET /register` — render the empty registration form — public (already
  exists; extend the same view function to accept POST)
- `POST /register` — validate input, create the user, redirect to
  `url_for('login')` with a flash message on success; re-render
  `register.html` with an `error` message and the previously entered name and
  email on failure — public

## Database changes
No database changes. The existing `users` table already has everything needed:
`name TEXT NOT NULL`, `email TEXT NOT NULL UNIQUE`, `password_hash TEXT NOT NULL`,
`created_at TEXT DEFAULT (datetime('now'))`.

New helper functions in `database/db.py` (no schema change):
- `get_user_by_email(email)` — returns the matching `sqlite3.Row` or `None`
- `create_user(name, email, password)` — hashes the password with
  `generate_password_hash`, inserts the row, returns the new user's `id`;
  lets `sqlite3.IntegrityError` propagate on a duplicate email so the route can
  handle the race where two sign-ups with the same email arrive together

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html`
    - change `action="/register"` to `action="{{ url_for('register') }}"`
      (CLAUDE.md: never hardcode URLs)
    - repopulate `name` and `email` inputs from template variables after a
      failed submit (`value="{{ name or '' }}"`); never repopulate the password
    - add `minlength="8"` to the password input to match the placeholder
  - `templates/login.html`
    - render flashed messages (`get_flashed_messages(with_categories=true)`)
      above the form, so "Account created — please sign in" is shown after
      redirect

## Files to change
- `app.py` — set `app.secret_key`; change `register` route to
  `methods=["GET", "POST"]`; import `request`, `redirect`, `url_for`, `flash`
  and the new DB helpers
- `database/db.py` — add `get_user_by_email()` and `create_user()`
- `templates/register.html` — see Templates
- `templates/login.html` — see Templates
- `static/css/style.css` — add `.auth-success` message style next to the
  existing `.auth-error`, using CSS variables (`--accent`, `--accent-light`)
- `CLAUDE.md` — update the routes table: `POST /register` implemented

## Files to create
- `tests/test_registration.py` — pytest tests for the registration flow
  using Flask's test client against a temporary database

## New dependencies
No new dependencies. `flask` and `werkzeug` are already in `requirements.txt`;
`sqlite3` is standard library.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only (`?` placeholders) — never f-strings or string
  formatting in SQL
- Passwords hashed with werkzeug (`generate_password_hash`); never store or log
  the plain-text password
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All DB access goes through `database/db.py` — the route must not call
  `get_db()` or run SQL directly
- Use `url_for()` for every redirect and every link in templates
- `app.secret_key` read from the `SECRET_KEY` environment variable, falling back
  to a clearly-marked dev-only default; do not commit a real secret
- Validation (server-side, even though the form has HTML5 `required`):
  - strip whitespace from name and email; lowercase the email
  - name: required, 1–100 characters
  - email: required, must contain a single `@` with text on both sides and a
    `.` in the domain part
  - password: required, at least 8 characters
  - show one clear error message at a time via the existing `error` variable
- Duplicate email: show "An account with this email already exists." — check
  with `get_user_by_email()` first and also catch `sqlite3.IntegrityError`
  from `create_user()`
- Do not log the user in automatically — session handling belongs to Step 3
- Do not implement `/logout`, `/profile`, or any other stub route

## Definition of done
- [ ] `GET /register` still renders the form with no error shown
- [ ] Submitting valid details creates exactly one new row in `users` with the
      email lowercased and `password_hash` starting with a werkzeug hash prefix
      (e.g. `scrypt:`), not the plain password
- [ ] After a successful sign-up the browser lands on `/login` and sees
      "Account created — please sign in"
- [ ] Registering again with the same email (any letter case) shows
      "An account with this email already exists." and creates no new row
- [ ] A password shorter than 8 characters is rejected with an error and no row
      is created
- [ ] An invalid email (e.g. `abc`, `a@b`) is rejected with an error and no row
      is created
- [ ] A blank or whitespace-only name is rejected with an error
- [ ] After a failed submit, name and email are kept in the form; password is
      empty
- [ ] The form's `action` uses `url_for('register')` — no hardcoded `/register`
      in templates
- [ ] `.auth-success` styling uses only CSS variables
- [ ] `pytest` passes, including the new `tests/test_registration.py`
- [ ] App starts on port 5001 without errors
