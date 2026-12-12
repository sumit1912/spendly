import os
from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

import database.db as db

VALID = {
    "name": "Test User",
    "email": "test@example.com",
    "password": "password123",
}

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def flask_app(tmp_path, monkeypatch):
    # Patch the DB path BEFORE importing app, so the import-time
    # init_db()/seed_db() never touches the real expense_tracker.db.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    from app import app

    app.config.update(TESTING=True)
    db.init_db()
    return app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


def count_users_with_email(email):
    with closing(db.get_db()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?", (email,)
        ).fetchone()[0]


def total_users():
    with closing(db.get_db()) as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def post_register(client, follow_redirects=False, **overrides):
    data = {**VALID, **overrides}
    return client.post("/register", data=data, follow_redirects=follow_redirects)


def test_get_register_renders_form(client):
    resp = client.get("/register")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "<form" in html
    assert 'action="/register"' in html
    assert "auth-error" not in html


def test_register_success_creates_user(client):
    resp = post_register(client, email="  Test@Example.COM ")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    assert count_users_with_email("test@example.com") == 1
    user = db.get_user_by_email("test@example.com")
    assert user["name"] == "Test User"
    assert user["password_hash"] != "password123"
    assert user["password_hash"].startswith(("scrypt:", "pbkdf2:"))
    assert check_password_hash(user["password_hash"], "password123")


def test_register_success_redirect_shows_flash(client):
    resp = post_register(client, follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert resp.request.path == "/login"
    assert "Account created — please sign in" in html
    assert "auth-success" in html


def test_duplicate_email_rejected_case_insensitive(client):
    post_register(client)
    resp = post_register(client, email="TEST@example.com")
    assert resp.status_code == 400
    assert "An account with this email already exists." in resp.get_data(as_text=True)
    assert count_users_with_email("test@example.com") == 1


def test_integrity_error_handled(client, monkeypatch):
    post_register(client)
    import app as app_module

    # Simulate a race: the pre-check misses the existing user.
    monkeypatch.setattr(app_module, "get_user_by_email", lambda email: None)
    resp = post_register(client)
    assert resp.status_code == 400
    assert "An account with this email already exists." in resp.get_data(as_text=True)
    assert count_users_with_email("test@example.com") == 1


def test_short_password_rejected(client):
    before = total_users()
    resp = post_register(client, password="short7c")
    assert resp.status_code == 400
    assert "at least 8 characters" in resp.get_data(as_text=True)
    assert total_users() == before


def test_password_exactly_8_accepted(client):
    resp = post_register(client, password="12345678")
    assert resp.status_code == 302
    assert count_users_with_email("test@example.com") == 1


@pytest.mark.parametrize("email", ["abc", "a@b", "@b.com", "a@@b.com", "a@.", ""])
def test_invalid_email_rejected(client, email):
    before = total_users()
    resp = post_register(client, email=email)
    assert resp.status_code == 400
    assert "auth-error" in resp.get_data(as_text=True)
    assert total_users() == before


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_rejected(client, name):
    before = total_users()
    resp = post_register(client, name=name)
    assert resp.status_code == 400
    assert "Please enter your name." in resp.get_data(as_text=True)
    assert total_users() == before


def test_name_too_long_rejected(client):
    resp = post_register(client, name="a" * 101)
    assert resp.status_code == 400
    assert "100 characters or fewer" in resp.get_data(as_text=True)
    assert count_users_with_email("test@example.com") == 0


def test_name_exactly_100_accepted(client):
    resp = post_register(client, name="a" * 100)
    assert resp.status_code == 302


def test_failed_submit_keeps_name_email_not_password(client):
    resp = post_register(client, password="secret7")
    html = resp.get_data(as_text=True)
    assert 'value="Test User"' in html
    assert 'value="test@example.com"' in html
    assert "secret7" not in html


def test_register_template_has_no_hardcoded_action():
    path = os.path.join(PROJECT_ROOT, "templates", "register.html")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    assert "url_for('register')" in source
    assert 'action="/register"' not in source
