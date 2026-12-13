"""Step 5 — summary stats: get_summary_stats() and the profile stat cards."""

import database.db as db
from conftest import add_expense
import pytest


def test_empty_user_returns_zeros_and_none(flask_app):
    user_id = db.create_user("Empty", "empty@example.com", "password123")

    stats = db.get_summary_stats(user_id)

    assert stats == {"total_spent": 0.0, "transaction_count": 0, "top_category": None}
    assert isinstance(stats["total_spent"], float)
    assert isinstance(stats["transaction_count"], int)


def test_known_expenses_total_count_and_top_category(flask_app):
    user_id = db.create_user("Alice", "alice@example.com", "password123")
    add_expense(user_id, 30.10, "Food", "2026-01-01")
    add_expense(user_id, 40.25, "Food", "2026-01-02")
    add_expense(user_id, 50.00, "Bills", "2026-01-03")  # biggest single row
    add_expense(user_id, 9.99, "Transport", "2026-01-04")

    stats = db.get_summary_stats(user_id)

    assert stats["total_spent"] == pytest.approx(130.34)
    assert stats["transaction_count"] == 4
    assert stats["top_category"] == "Food"  # by SUM, not single max


def test_tie_on_total_picks_alphabetical_first(flask_app):
    user_id = db.create_user("Tie", "tie@example.com", "password123")
    add_expense(user_id, 25.00, "Shopping", "2026-01-01")
    add_expense(user_id, 25.00, "Bills", "2026-01-02")

    assert db.get_summary_stats(user_id)["top_category"] == "Bills"


def test_other_users_expenses_excluded(flask_app):
    me = db.create_user("Me", "me@example.com", "password123")
    other = db.create_user("Other", "other@example.com", "password123")
    add_expense(me, 10.00, "Food", "2026-01-01")
    add_expense(other, 500.00, "Bills", "2026-01-01")
    add_expense(other, 20.00, "Food", "2026-01-02")

    stats = db.get_summary_stats(me)

    assert stats["total_spent"] == pytest.approx(10.00)
    assert stats["transaction_count"] == 1
    assert stats["top_category"] == "Food"


def test_profile_route_fresh_user_shows_empty_stats(client):
    user_id = db.create_user("Fresh", "fresh@example.com", "password123")
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = "Fresh"

    response = client.get("/profile")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "₹0.00" in html
    assert '<span class="stat-value">0</span>' in html
    assert '<span class="stat-value">—</span>' in html


def test_profile_route_seeded_user_shows_stats(seeded_client):
    response = seeded_client.get("/profile")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "₹346.24" in html
    assert '<span class="stat-value">8</span>' in html
    assert '<span class="stat-value">Bills</span>' in html
