"""Step 5 — transaction history: get_recent_transactions() and the profile table."""

import database.db as db
from conftest import add_expense


def _make_user(email="alice@example.com"):
    return db.create_user("Alice", email, "password123")


def test_empty_user_returns_empty_list(flask_app):
    user_id = _make_user()
    assert db.get_recent_transactions(user_id) == []


def test_newest_first_with_distinct_dates(flask_app):
    user_id = _make_user()
    add_expense(user_id, 10.0, "Food", "2026-01-05", "middle")
    add_expense(user_id, 20.0, "Food", "2026-01-01", "oldest")
    add_expense(user_id, 30.0, "Food", "2026-01-10", "newest")
    result = db.get_recent_transactions(user_id)
    assert [t["description"] for t in result] == ["newest", "middle", "oldest"]


def test_same_date_tie_later_insert_first(flask_app):
    user_id = _make_user()
    first_id = add_expense(user_id, 10.0, "Food", "2026-02-01", "first")
    second_id = add_expense(user_id, 20.0, "Food", "2026-02-01", "second")
    result = db.get_recent_transactions(user_id)
    assert [t["id"] for t in result] == [second_id, first_id]


def test_default_limit_is_ten(flask_app):
    user_id = _make_user()
    for day in range(1, 13):
        add_expense(user_id, float(day), "Food", f"2026-03-{day:02d}")
    result = db.get_recent_transactions(user_id)
    assert len(result) == 10
    assert result[0]["date"] == "2026-03-12"
    assert result[-1]["date"] == "2026-03-03"


def test_custom_limit(flask_app):
    user_id = _make_user()
    for day in range(1, 13):
        add_expense(user_id, float(day), "Food", f"2026-03-{day:02d}")
    result = db.get_recent_transactions(user_id, limit=3)
    assert [t["date"] for t in result] == ["2026-03-12", "2026-03-11", "2026-03-10"]


def test_exact_keys_and_types(flask_app):
    user_id = _make_user()
    add_expense(user_id, 42.5, "Bills", "2026-04-01", "Power")
    add_expense(user_id, 7, "Food", "2026-04-02")
    result = db.get_recent_transactions(user_id)
    for tx in result:
        assert isinstance(tx, dict)
        assert set(tx) == {"id", "date", "description", "category", "amount"}
        assert isinstance(tx["amount"], float)
        assert isinstance(tx["date"], str)
    assert result[0]["description"] is None
    assert result[1] == {
        "id": result[1]["id"],
        "date": "2026-04-01",
        "description": "Power",
        "category": "Bills",
        "amount": 42.5,
    }


def test_other_users_expenses_excluded(flask_app):
    alice = _make_user("alice@example.com")
    bob = db.create_user("Bob", "bob@example.com", "password123")
    add_expense(alice, 10.0, "Food", "2026-05-01", "alice's")
    add_expense(bob, 99.0, "Food", "2026-05-02", "bob's")
    result = db.get_recent_transactions(alice)
    assert [t["description"] for t in result] == ["alice's"]


def test_profile_renders_transaction_history(seeded_client):
    response = seeded_client.get("/profile")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert html.count('class="tx-row"') == 8
    assert html.index("Dinner out") < html.index("Groceries")
    assert "badge badge-bills" in html
    assert "₹120.00" in html
