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
