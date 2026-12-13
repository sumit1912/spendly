import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import database.db as db

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def login(client, name="Asha Verma", email="asha@example.com"):
    """Create a real user in the temp DB and sign them in via the session."""
    user_id = db.create_user(name, email, "password123")
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = name
    return user_id


def redirect_path(resp):
    return urlparse(resp.headers["Location"]).path


def read_source(*parts):
    with open(os.path.join(PROJECT_ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def get_profile_html(client):
    login(client)
    resp = client.get("/profile")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


# ------------------------------------------------------------------ #
# Access control                                                      #
# ------------------------------------------------------------------ #

def test_profile_redirects_to_login_when_logged_out(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/login"


def test_profile_logged_out_follow_lands_on_login(client):
    resp = client.get("/profile", follow_redirects=True)
    assert resp.status_code == 200
    assert resp.request.path == "/login"


def test_profile_ok_when_logged_in(client):
    login(client)
    assert client.get("/profile").status_code == 200


def test_profile_after_logout_redirects(client):
    login(client)
    client.get("/logout")
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/login"


def test_stale_session_is_cleared_and_redirected(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 999
        sess["user_name"] = "Ghost"
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert redirect_path(resp) == "/login"
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_login_required_preserves_view_name(flask_app):
    assert flask_app.view_functions["profile"].__name__ == "profile"


# ------------------------------------------------------------------ #
# Page content                                                        #
# ------------------------------------------------------------------ #

def test_user_card_shows_signed_in_user(client):
    html = get_profile_html(client)
    assert "Asha Verma" in html
    assert "asha@example.com" in html
    assert 'class="profile-avatar"' in html
    assert ">AV<" in html
    # created_at defaults to SQLite datetime('now'), which is UTC.
    member_since = datetime.now(timezone.utc).strftime("%B %Y")
    assert f"Member since {member_since}" in html
    assert "Demo User" not in html
    assert "demo@spendly.com" not in html


def test_each_user_sees_own_details(client):
    login(client, name="First Person", email="first@example.com")
    login(client, name="Second Person", email="second@example.com")
    html = client.get("/profile").get_data(as_text=True)
    assert "Second Person" in html
    assert "second@example.com" in html
    assert "first@example.com" not in html


def test_user_name_is_escaped_on_profile(client):
    login(client, name="<b>bold</b>")
    html = client.get("/profile").get_data(as_text=True)
    assert "&lt;b&gt;bold&lt;/b&gt;" in html
    assert "<b>bold</b>" not in html


def get_seeded_profile_html(seeded_client):
    resp = seeded_client.get("/profile")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def test_summary_stats(seeded_client):
    html = get_seeded_profile_html(seeded_client)
    assert html.count('class="stat-card"') >= 3
    assert "₹346.24" in html
    assert "Bills" in html


def test_transaction_table(seeded_client):
    html = get_seeded_profile_html(seeded_client)
    assert "<table" in html
    assert html.count('class="tx-row"') == 8
    assert "badge badge-bills" in html
    assert "₹120.00" in html


def test_category_breakdown(seeded_client):
    html = get_seeded_profile_html(seeded_client)
    assert html.count('class="cat-row"') == 7
    assert "<progress" in html


def test_profile_shows_real_data_not_old_placeholders(seeded_client):
    html = get_seeded_profile_html(seeded_client)
    assert "₹6,992.50" not in html
    assert "₹2,499.00" not in html


def test_new_user_sees_empty_state(client):
    html = get_profile_html(client)
    assert "₹0.00" in html
    assert "—" in html
    assert "No transactions yet" in html
    assert "No spending yet" in html
    assert 'class="tx-row"' not in html
    assert 'class="cat-row"' not in html


def test_navbar_logged_in_on_profile(client):
    html = get_profile_html(client)
    assert 'class="nav-user"' in html
    assert "Asha Verma" in html
    assert 'href="/profile"' in html
    assert "Sign out" in html
    assert 'href="/logout"' in html


def test_profile_stylesheet_linked(client):
    html = get_profile_html(client)
    assert "css/profile.css" in html


# ------------------------------------------------------------------ #
# Source rules                                                        #
# ------------------------------------------------------------------ #

def test_profile_template_rules():
    source = read_source("templates", "profile.html")
    assert '{% extends "base.html" %}' in source
    assert not HEX_COLOUR.search(source)
    assert "style=" not in source
    assert "<style" not in source
    assert 'href="/' not in source


def test_profile_css_uses_only_variables():
    assert not HEX_COLOUR.search(read_source("static", "css", "profile.css"))


def test_mobile_nav_keeps_user_link():
    assert ":not(.nav-user)" in read_source("static", "css", "style.css")


# ------------------------------------------------------------------ #
# Filters                                                             #
# ------------------------------------------------------------------ #

def test_inr_filter(flask_app):
    inr = flask_app.jinja_env.filters["inr"]
    assert inr(1234.5) == "₹1,234.50"
    assert inr(0) == "₹0.00"
    assert inr(None) == "₹0.00"


def test_datefmt_filter(flask_app):
    datefmt = flask_app.jinja_env.filters["datefmt"]
    assert datefmt("2026-01-15 10:30:00", "%B %Y") == "January 2026"
    assert datefmt("2026-12-01") == "01 Dec 2026"
    assert datefmt("garbage") == "garbage"
