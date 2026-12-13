import os
from urllib.parse import urlparse

import pytest

import database.db as db

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INVALID = "Invalid email or password."
EMPTY = "Please enter your email and password."
SIGNED_OUT = "You have been signed out."


def create(name="Test User", email="test@example.com", password="password123"):
    return db.create_user(name, email, password)


def post_login(client, email, password, follow_redirects=False):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=follow_redirects,
    )


def redirect_path(resp):
    return urlparse(resp.headers["Location"]).path


def session_of(client):
    with client.session_transaction() as sess:
        return dict(sess)


# ---------------------------------------------------------------- login ---

def test_get_login_renders_form_signed_out(client):
    resp = client.get("/login")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "<form" in html
    assert "auth-error" not in html
    assert "Sign in" in html
    assert "Get started" in html
    assert "Sign out" not in html


def test_login_success_redirects_to_profile(client):
    user_id = create()
    resp = post_login(client, "test@example.com", "password123")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/profile"
    sess = session_of(client)
    assert set(sess) == {"user_id", "user_name"}
    assert sess["user_id"] == user_id
    assert sess["user_name"] == "Test User"


def test_login_follow_redirect_lands_on_profile(client):
    create()
    resp = post_login(client, "test@example.com", "password123", follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert resp.request.path == "/profile"
    assert "Test User" in html
    assert "test@example.com" in html
    assert "Demo User" not in html
    assert "Sign out" in html


def test_navbar_shows_name_and_sign_out_after_login(client):
    create()
    post_login(client, "test@example.com", "password123")
    html = client.get("/").get_data(as_text=True)
    assert 'class="nav-user"' in html
    assert "Test User" in html
    assert "Sign out" in html
    assert 'href="/logout"' in html
    assert "Get started" not in html


def test_demo_account_can_sign_in(client):
    db.seed_db()
    resp = post_login(client, "demo@spendly.com", "demo123")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/profile"
    assert session_of(client)["user_name"] == "Demo User"


@pytest.mark.parametrize("email", ["Demo@Spendly.com", "  DEMO@spendly.com "])
def test_email_case_insensitive_and_trimmed(client, email):
    db.seed_db()
    resp = post_login(client, email, "demo123")
    assert resp.status_code == 302


def test_short_password_account_can_sign_in(client):
    create(password="seven77")
    resp = post_login(client, "test@example.com", "seven77")
    assert resp.status_code == 302


def test_wrong_password(client):
    create()
    resp = post_login(client, "test@example.com", "wrongpass99")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 401
    assert INVALID in html
    assert 'value="test@example.com"' in html
    assert "wrongpass99" not in html
    assert "user_id" not in session_of(client)


def test_unknown_email(client):
    resp = post_login(client, "nobody@example.com", "password123")
    assert resp.status_code == 401
    assert INVALID in resp.get_data(as_text=True)
    assert "user_id" not in session_of(client)


def test_unknown_and_wrong_password_errors_identical(client):
    create()
    wrong = post_login(client, "test@example.com", "wrongpass99")
    unknown = post_login(client, "nobody@example.com", "wrongpass99")
    assert wrong.status_code == unknown.status_code == 401
    assert INVALID in wrong.get_data(as_text=True)
    assert INVALID in unknown.get_data(as_text=True)


@pytest.mark.parametrize(
    "email,password",
    [("", "x"), ("a@b.com", ""), ("", ""), ("   ", "x")],
)
def test_empty_fields(client, email, password):
    resp = post_login(client, email, password)
    assert resp.status_code == 401
    assert EMPTY in resp.get_data(as_text=True)
    assert "user_id" not in session_of(client)


def test_login_clears_stale_session(client):
    user_id = create()
    with client.session_transaction() as sess:
        sess["user_id"] = 999
        sess["stale"] = "x"
    post_login(client, "test@example.com", "password123")
    sess = session_of(client)
    assert "stale" not in sess
    assert sess["user_id"] == user_id


def test_get_login_when_signed_in_redirects(client):
    create()
    post_login(client, "test@example.com", "password123")
    resp = client.get("/login")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/profile"


def test_get_register_when_signed_in_redirects(client):
    create()
    post_login(client, "test@example.com", "password123")
    resp = client.get("/register")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/profile"


def test_session_cookie_flags(client, flask_app):
    assert flask_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    create()
    resp = post_login(client, "test@example.com", "password123")
    cookie = resp.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_user_name_is_escaped_in_navbar(client):
    create(name="<script>alert(1)</script>")
    post_login(client, "test@example.com", "password123")
    html = client.get("/").get_data(as_text=True)
    assert "&lt;script&gt;" in html
    assert "<script>alert" not in html


# --------------------------------------------------------------- logout ---

def test_logout_clears_session_and_redirects(client):
    create()
    post_login(client, "test@example.com", "password123")
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    sess = session_of(client)
    assert "user_id" not in sess
    assert "user_name" not in sess


def test_logout_shows_flash_and_navbar_reverts(client):
    create()
    post_login(client, "test@example.com", "password123")
    resp = client.get("/logout", follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert resp.request.path == "/login"
    assert SIGNED_OUT in html
    assert "auth-success" in html
    assert "Sign in" in html
    assert "Get started" in html
    assert "Sign out" not in html


def test_logout_when_signed_out(client):
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert client.get("/logout", follow_redirects=True).status_code == 200


# --------------------------------------------------------------- footer ---

def test_footer_links_use_url_for(client):
    with open(os.path.join(PROJECT_ROOT, "templates", "base.html"), encoding="utf-8") as f:
        source = f.read()
    assert "url_for('terms')" in source
    assert "url_for('privacy')" in source
    assert 'href="/terms"' not in source
    assert 'href="/privacy"' not in source
    assert client.get("/terms").status_code == 200
    assert client.get("/privacy").status_code == 200
