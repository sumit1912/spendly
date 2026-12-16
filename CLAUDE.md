# CLAUDE.md

## Project overview

Spendly is a lightweight personal expense tracker built with Flask and SQLite.

---

## Architecture
```
spendly/
├── app.py              # All routes — single file, no blueprints
├── database/
│   └── db.py           # SQLite helpers: get_db(), init_db(), seed_db()
├── templates/
│   ├── base.html       # Shared layout — all templates must extend this
│   └── *.html          # One template per page
├── static/
│   ├── css/
│   │   ├── style.css       # Global styles
│   │   ├── landing.css     # Landing-page-only styles
│   │   ├── profile.css     # Profile-page-only styles
│   │   └── expenses.css    # Expense form pages (add/edit)
│   └── js/
│       └── main.js         # Vanilla JS only
└── requirements.txt
```

**Where things belong:**
- New routes → `app.py` only, no blueprints
- DB logic → `database/db.py` only, never inline in routes
- New pages → new `.html` file extending `base.html`
- Page-specific styles → new `.css` file, not inline `<style>` tags

---

## Code style

- Python: PEP 8, snake_case for all variables and functions
- Templates: Jinja2 with `url_for()` for every internal link — never hardcode URLs
- Route functions: one responsibility only — fetch data, render template, done
- DB queries: always use parameterized queries (`?` placeholders) — never f-strings in SQL
- Error handling: use `abort()` for HTTP errors, not bare `return "error string"`

---

## Tech constraints

- **Flask only** — no FastAPI, no Django, no other web frameworks
- **SQLite only** — no PostgreSQL, no SQLAlchemy ORM, no external DB
- **Vanilla JS only** — no React, no jQuery, no npm packages
- **No new pip packages** — work within `requirements.txt` as-is unless explicitly told otherwise
- Python 3.10+ assumed — f-strings and `match` statements are fine

---

## Subagent Policy
- Always use a builtin explore subagent for codebase exploration 
  before implementing any new feature
- Always use a subagent to verify test results 
  after any implementation
- When asked to plan, delegate codebase research 
  to a subagent before presenting the plan
- always use a builtin plan subagent in plan mode

---

## Commands
```bash
# Setup
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run dev server (port 5001); debugger/reloader only with FLASK_DEBUG=1
python app.py
# PowerShell: $env:FLASK_DEBUG = "1"; python app.py
# Set SECRET_KEY in production — without it a random key is used and
# sessions reset on every restart

# Run all tests
pytest

# Run a specific test file
pytest tests/test_foo.py

# Run a specific test by name
pytest -k "test_name"

# Run tests with output visible
pytest -s
```

---

## Implemented vs stub routes

| Route | Status |
|---|---|
| `GET /` | Implemented — renders `landing.html` |
| `GET/POST /register` | Implemented — validates input, creates user, redirects to login (Step 2) |
| `GET/POST /login` | Implemented — validates credentials, sets session, redirects to `/profile` (Step 3) |
| `GET /logout` | Implemented — clears session, redirects to login (Step 3) |
| `GET /profile` | Implemented — login required; user card, summary stats, recent transactions and category breakdown all loaded per user from the DB, optionally filtered by `?start=&end=` (inclusive `YYYY-MM-DD`) with This month / Last 30 days / All time presets (Steps 4–6) |
| `GET /analytics` | Implemented — login required; "Coming Soon" page (`analytics.html` + `analytics.css`); navbar link shown only when logged in, highlighted via `request.endpoint` |
| `GET/POST /expenses/add` | Implemented — login required; form (`add_expense.html` + `expenses.css`) validated by `validate_expense()`, saved with `create_expense()`, flashes "Expense added." and redirects to `/profile`; invalid input re-renders with 400 (Step 7) |
| `GET/POST /expenses/<id>/edit` | Implemented — login required; per-row "Edit" link on `/profile`; form (`edit_expense.html`, fields shared with add via `_expense_fields.html`) pre-filled from `get_expense()`, validated by `validate_expense()`, saved with `update_expense()`, flashes "Expense updated." and redirects to `/profile`; missing or another user's expense → 404; invalid input re-renders with 400 (Step 8) |
| `GET /expenses/<id>/delete` | Stub — Step 9 |

**Do not implement a stub route unless the active task explicitly targets that step.**

---

## Warnings and things to avoid

- **Never use raw string returns for stub routes** once a step is implemented — always render a template
- **Never hardcode URLs** in templates — always use `url_for()`
- **Never put DB logic in route functions** — it belongs in `database/db.py`
- **Never install new packages** mid-feature without flagging it — keep `requirements.txt` in sync
- **Never use JS frameworks** — the frontend is intentionally vanilla
- **`database/db.py` helpers grow step by step** — currently `get_db()`, `init_db()`, `seed_db()`, `get_user_by_email()`, `get_user_by_id()`, `create_user()`, `create_expense()`, `get_expense()`, `update_expense()` (both scoped by `user_id`), `get_recent_transactions()`, `get_summary_stats()`, `get_category_breakdown()` (the last three take optional `start_date` / `end_date` inclusive ISO bounds, built by `_date_range_clause()`); the seeded demo user (demo@spendly.com / demo123) has 8 expenses totalling ₹346.24; do not assume others exist until the step that implements them
- **Auth guard and filters live in `app.py` helpers** — protect logged-in routes with `@login_required` (placed below `@app.route`); format money with the `inr` Jinja filter and dates with `datefmt`; the profile date filter is parsed by `parse_date_range()` and its presets come from `build_date_presets()`
- **CSRF on state-changing forms** — every POST form includes `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">` and the route calls `csrf_token_is_valid()` (form field or `X-CSRF-Token` header) and `abort(400)` on failure; currently applied to `/expenses/add` and `/expenses/<id>/edit` — use it for delete too. Tests sign in with `login_as()` in `tests/test_add_expense.py`, which sets the session token and header
- **Shared template pieces** — flash messages render via `{% include "_flash_messages.html" %}`; unexpected errors render `error.html` (500 handler in `app.py`)
- **`expense_tracker.db` is not tracked** — it is in `.gitignore`; the app creates and seeds it on first run
- **FK enforcement is manual** — SQLite foreign keys are off by default; `get_db()` must run `PRAGMA foreign_keys = ON` on every connection
- The app runs on **port 5001**, not the Flask default 5000 — don't change this