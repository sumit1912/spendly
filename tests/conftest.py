from contextlib import closing

import pytest

import database.db as db


@pytest.fixture
def flask_app(tmp_path, monkeypatch):
    # Patch the DB path BEFORE importing app, so the import-time
    # init_db()/seed_db() never touches the real expense_tracker.db.
    # Named flask_app (not app) so pytest-flask's autouse hooks stay inactive.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    from app import app

    app.config.update(TESTING=True)
    db.init_db()
    return app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def seeded_client(client):
    """Client signed in as the seeded demo user (8 expenses, total ₹346.24).

    Must run before any other user is created in the test: seed_db() is a
    no-op once users exist.
    """
    db.seed_db()
    user = db.get_user_by_email("demo@spendly.com")
    with client.session_transaction() as sess:
        sess["user_id"] = user["id"]
        sess["user_name"] = user["name"]
    return client


def add_expense(user_id, amount, category, date, description=None):
    """Insert one expense for user_id and return its id."""
    with closing(db.get_db()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date, description),
        )
        return cursor.lastrowid
