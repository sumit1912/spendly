"""Tests for the Analytics "Coming Soon" page (GET /analytics) and navbar link."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db as db  # noqa: E402


# --------------------------------------------------------------------------- #
# Fixtures / helpers                                                          #
# --------------------------------------------------------------------------- #

@pytest.fixture
def flask_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    from app import app
    app.config.update(TESTING=True)
    db.init_db()
    return app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def user_id(flask_app):
    return db.create_user("Alice", "alice@example.com", "password123")


@pytest.fixture
def auth_client(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = "Alice"
    return client


def analytics_link_tags(html):
    """Return every <a ...> opening tag whose href is /analytics."""
    tags = re.findall(r"<a\b[^>]*>", html, flags=re.IGNORECASE)
    return [t for t in tags if re.search(r"""href\s*=\s*["']/analytics["']""", t)]


def has_active_class(tag):
    m = re.search(r"""class\s*=\s*["']([^"']*)["']""", tag)
    return bool(m) and "active" in m.group(1).split()


# --------------------------------------------------------------------------- #
# GET /analytics                                                              #
# --------------------------------------------------------------------------- #

class TestAnalyticsPage:
    def test_get_analytics_logged_in_returns_200(self, auth_client):
        resp = auth_client.get("/analytics")
        assert resp.status_code == 200, "Expected 200 for logged-in user"

    @pytest.mark.parametrize(
        "text",
        ["Coming Soon", "Advanced Analytics", "We're crafting something special"],
    )
    def test_get_analytics_logged_in_shows_expected_text(self, auth_client, text):
        html = auth_client.get("/analytics").get_data(as_text=True)
        # Allow either a literal or HTML-escaped apostrophe.
        variants = {text, text.replace("'", "&#39;"), text.replace("'", "&#x27;"),
                    text.replace("'", "&rsquo;")}
        assert any(v in html for v in variants), f"Expected {text!r} on analytics page"

    def test_get_analytics_links_analytics_stylesheet(self, auth_client):
        html = auth_client.get("/analytics").get_data(as_text=True)
        assert "css/analytics.css" in html, "Expected analytics.css to be linked"
        assert re.search(r"<link\b[^>]*css/analytics\.css", html), (
            "Expected a <link> tag referencing css/analytics.css"
        )

    def test_get_analytics_logged_out_redirects_to_login(self, client):
        resp = client.get("/analytics")
        assert resp.status_code == 302, "Expected redirect for logged-out user"
        assert resp.headers["Location"].split("?")[0].endswith("/login"), (
            f"Expected redirect to /login, got {resp.headers['Location']}"
        )

    def test_get_analytics_logged_out_follow_redirects_lands_on_login(self, client):
        resp = client.get("/analytics", follow_redirects=True)
        assert resp.status_code == 200
        assert resp.request.path.endswith("/login"), (
            f"Expected to land on /login, got {resp.request.path}"
        )
        assert b"Coming Soon" not in resp.data


# --------------------------------------------------------------------------- #
# Navbar link                                                                 #
# --------------------------------------------------------------------------- #

class TestAnalyticsNavLink:
    @pytest.mark.parametrize("path", ["/profile", "/analytics"])
    def test_navbar_logged_in_shows_analytics_link(self, auth_client, path):
        html = auth_client.get(path).get_data(as_text=True)
        tags = analytics_link_tags(html)
        assert tags, f"Expected an Analytics link with href=/analytics on {path}"
        assert "Analytics" in html

    @pytest.mark.parametrize("path", ["/", "/login", "/register"])
    def test_navbar_logged_out_has_no_analytics_link(self, client, path):
        html = client.get(path).get_data(as_text=True)
        assert not analytics_link_tags(html), (
            f"Did not expect an /analytics link on {path} when logged out"
        )

    def test_analytics_link_active_on_analytics_page(self, auth_client):
        html = auth_client.get("/analytics").get_data(as_text=True)
        tags = analytics_link_tags(html)
        assert tags, "Expected Analytics nav link"
        assert any(has_active_class(t) for t in tags), (
            "Expected Analytics link to have class 'active' on /analytics"
        )
        assert any(re.search(r"""aria-current\s*=\s*["']page["']""", t) for t in tags), (
            "Expected aria-current='page' on Analytics link"
        )

    def test_analytics_link_not_active_on_profile_page(self, auth_client):
        html = auth_client.get("/profile").get_data(as_text=True)
        tags = analytics_link_tags(html)
        assert tags, "Expected Analytics nav link on /profile"
        for tag in tags:
            assert not has_active_class(tag), f"Unexpected 'active' class: {tag}"
            assert "aria-current" not in tag, f"Unexpected aria-current: {tag}"
