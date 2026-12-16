import os
import sqlite3
from contextlib import closing
from datetime import date

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "expense_tracker.db")

CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]


def get_db():
    """Return a SQLite connection with dict-like rows and foreign keys enabled.

    The caller is responsible for closing the connection.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they don't exist. Safe to call repeatedly."""
    with closing(get_db()) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at    TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            );
            """
        )


def get_user_by_email(email):
    """Return the users row matching email, or None."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()


def get_user_by_id(user_id):
    """Return the users row (without the password hash) for user_id, or None."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def create_user(name, email, password):
    """Insert a user with a hashed password and return the new id.

    Raises sqlite3.IntegrityError if the email is already registered.
    """
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        return cursor.lastrowid


def create_expense(user_id, amount, category, expense_date, description=None):
    """Insert one expense for user_id and return the new expense id.

    expense_date is an ISO 'YYYY-MM-DD' string. Raises sqlite3.IntegrityError
    if user_id does not reference an existing user.
    """
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, expense_date, description),
        )
        return cursor.lastrowid


def get_expense(expense_id, user_id):
    """Return one of user_id's expenses as a plain dict, or None.

    Keys: id, amount, category, date, description. None when no expense
    with expense_id exists or it belongs to a different user.
    """
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def update_expense(expense_id, user_id, amount, category, expense_date,
                   description=None):
    """Update one of user_id's expenses; return True if a row was changed.

    Returns False when no expense with expense_id belongs to user_id.
    user_id and created_at are never modified.
    """
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, "
            "description = ? WHERE id = ? AND user_id = ?",
            (amount, category, expense_date, description, expense_id, user_id),
        )
        return cursor.rowcount == 1


# ------------------------------------------------------------------ #
# Profile queries (Step 5) — every query is scoped to one user_id     #
# ------------------------------------------------------------------ #

def _date_range_clause(start_date=None, end_date=None):
    """Return (sql_fragment, params) limiting expenses.date to a range.

    Both bounds are inclusive.

    Bounds are ISO 'YYYY-MM-DD' strings or None (unbounded). The fragment is
    built only from fixed text; the values always go into params.
    """
    sql, params = "", []
    if start_date is not None:
        sql += " AND date >= ?"
        params.append(start_date)
    if end_date is not None:
        sql += " AND date <= ?"
        params.append(end_date)
    return sql, params


def get_recent_transactions(user_id, limit=10, start_date=None, end_date=None):
    """Return the user's newest expenses as a list of plain dicts.

    Keys: id, date (YYYY-MM-DD), description, category, amount (float).
    Ordered newest first; same-date ties broken by id DESC. [] if none.
    start_date / end_date are optional inclusive ISO bounds (None = unbounded).
    """
    range_sql, range_params = _date_range_clause(start_date, end_date)
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ?" + range_sql +
            " ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, *range_params, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_summary_stats(user_id, start_date=None, end_date=None):
    """Return a user's total spent, expense count and top category.

    top_category is the category with the highest summed amount (ties broken
    alphabetically), or None when the user has no expenses in the range.
    start_date / end_date are optional inclusive ISO bounds (None = unbounded).
    """
    range_sql, range_params = _date_range_clause(start_date, end_date)
    with closing(get_db()) as conn:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, "
            "COUNT(*) AS transaction_count "
            "FROM expenses WHERE user_id = ?" + range_sql,
            (user_id, *range_params),
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ?" + range_sql +
            " GROUP BY category ORDER BY SUM(amount) DESC, category ASC LIMIT 1",
            (user_id, *range_params),
        ).fetchone()
    return {
        "total_spent": round(float(totals["total_spent"]), 2),
        "transaction_count": int(totals["transaction_count"]),
        "top_category": top["category"] if top else None,
    }


def get_category_breakdown(user_id, start_date=None, end_date=None):
    """Return per-category totals for user_id with integer percentages.

    Each item is {"name": str, "total": float, "pct": int}, sorted by total
    DESC then name ASC. Percentages sum to exactly 100 (the largest
    category absorbs the rounding remainder). Returns [] with no expenses.
    start_date / end_date are optional inclusive ISO bounds (None = unbounded).
    """
    range_sql, range_params = _date_range_clause(start_date, end_date)
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT category AS name, ROUND(SUM(amount), 2) AS total "
            "FROM expenses WHERE user_id = ?" + range_sql +
            " GROUP BY category ORDER BY total DESC, name ASC",
            (user_id, *range_params),
        ).fetchall()

    if not rows:
        return []

    items = [{"name": row["name"], "total": float(row["total"]), "pct": 0}
             for row in rows]
    grand = sum(item["total"] for item in items)
    if grand <= 0:
        return items

    for item in items:
        item["pct"] = int(round(item["total"] * 100 / grand))
    items[0]["pct"] += 100 - sum(item["pct"] for item in items)
    return items


def seed_db():
    """Insert a demo user and sample expenses once. No-op if users exist."""
    with closing(get_db()) as conn, conn:
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count > 0:
            return

        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        )
        user_id = cursor.lastrowid

        # Spread 8 dates from the 1st of this month up to today (never in the future).
        today = date.today()
        dates = [
            today.replace(day=1 + i * (today.day - 1) // 7).isoformat()
            for i in range(8)
        ]

        samples = [
            (45.50, "Food", "Groceries"),
            (12.00, "Transport", "Auto fare"),
            (120.00, "Bills", "Electricity bill"),
            (35.75, "Health", "Pharmacy"),
            (25.00, "Entertainment", "Movie tickets"),
            (60.99, "Shopping", "Clothes"),
            (20.00, "Other", "Gift"),
            (27.00, "Food", "Dinner out"),
        ]

        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (user_id, amount, category, expense_date, description)
                for (amount, category, description), expense_date in zip(samples, dates)
            ],
        )
