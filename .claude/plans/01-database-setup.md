# Plan: Step 1 — Database setup

## Context
Spec `.claude/specs/01-database-setup.md` asks to replace the comment-only stub in `database/db.py` with a working SQLite data layer (`get_db`, `init_db`, `seed_db`) and to initialise + seed the DB when the app starts. All later steps (auth, profile, expenses) depend on it. Branch: `feature/database-setup`.

First action after approval: save this plan to `.claude/plans/01-database-setup.md` (requested location; plan mode only allowed writing here). Note `.claude/plans/` is gitignored.

## Files to change (no new files — per spec)
- `database/db.py` — implement everything below
- `app.py` — imports + startup calls

## `database/db.py`
Imports: `os`, `sqlite3`, `contextlib.closing`, `datetime.date`, `werkzeug.security.generate_password_hash`.

- **Path:** `BASE_DIR = dirname(dirname(abspath(__file__)))`, `DB_PATH = join(BASE_DIR, "expense_tracker.db")` — project root, independent of cwd, and already in `.gitignore` (so `spendly.db` is not used).
- **`get_db()`:** `sqlite3.connect(DB_PATH)`, `row_factory = sqlite3.Row`, `execute("PRAGMA foreign_keys = ON")`, return conn. Callers close it.
- **`init_db()`:** `with closing(get_db()) as conn, conn:` → `executescript` with:
  - `users`: `id INTEGER PRIMARY KEY AUTOINCREMENT`, `name TEXT NOT NULL`, `email TEXT UNIQUE NOT NULL`, `password_hash TEXT NOT NULL`, `created_at TEXT DEFAULT (datetime('now'))`
  - `expenses`: `id INTEGER PRIMARY KEY AUTOINCREMENT`, `user_id INTEGER NOT NULL`, `amount REAL NOT NULL`, `category TEXT NOT NULL`, `date TEXT NOT NULL`, `description TEXT`, `created_at TEXT DEFAULT (datetime('now'))`, `FOREIGN KEY (user_id) REFERENCES users(id)`
  - all `CREATE TABLE IF NOT EXISTS` → safe to re-run.
- **`CATEGORIES`** module constant: Food, Transport, Bills, Health, Entertainment, Shopping, Other.
- **`seed_db()`** — one connection, one transaction (`with closing(get_db()) as conn, conn:`):
  1. `SELECT COUNT(*) FROM users` → return early if > 0.
  2. Insert Demo User / `demo@spendly.com` / `generate_password_hash("demo123")` with `?` params; `user_id = cursor.lastrowid`.
  3. Dates spread across current month, never future/invalid: `today = date.today()`; `days = [1 + i*(today.day-1)//7 for i in range(8)]`; `today.replace(day=d).isoformat()` (YYYY-MM-DD).
  4. `executemany` 8 expenses in INR, all 7 categories + Food twice, e.g. Food 450.0 "Groceries", Transport 120.0 "Auto fare", Bills 2499.0 "Electricity bill", Health 850.0 "Pharmacy", Entertainment 599.0 "Movie tickets", Shopping 1899.0 "Clothes", Other 300.0 "Gift", Food 275.5 "Dinner out". Amounts as floats.
  Any failure rolls the whole seed back (no user without expenses).

All SQL is parameterised; no string formatting in queries.

## `app.py`
- `from database.db import get_db, init_db, seed_db`
- Right after `app = Flask(__name__)` (module level, so it runs for `python app.py`, `flask run` and test imports):
  ```python
  with app.app_context():
      init_db()
      seed_db()
  ```
- Routes untouched. The debug reloader runs this twice — harmless, both functions are idempotent. `get_db` stays imported for later steps.

## Verification
Run from repo root with `venv\Scripts\python` (one-off checks; spec forbids new files, so no `tests/test_db.py` this step):
1. Start: `venv\Scripts\python -c "import app; print(app.app.test_client().get('/').status_code)"` → 200, `expense_tracker.db` exists in root.
2. Tables `users`, `expenses` exist (`sqlite_master`); `PRAGMA foreign_keys` returns 1 on a `get_db()` connection.
3. Demo user: `check_password_hash(row['password_hash'], 'demo123')` → True; rows accessible by column name.
4. `COUNT(*) FROM expenses` = 8, `COUNT(DISTINCT category)` = 7, all dates match `YYYY-MM-DD` and are ≤ today.
5. Idempotency: call `init_db(); seed_db()` twice more → still 1 user, 8 expenses.
6. Constraints (inside a connection that is rolled back): duplicate `demo@spendly.com` → `IntegrityError: UNIQUE`; expense with `user_id=9999` → `IntegrityError: FOREIGN KEY`.
7. Per CLAUDE.md subagent policy, hand the verification run to a subagent and report its results.
8. `git status` should show only `database/db.py` and `app.py` modified (DB file ignored).
