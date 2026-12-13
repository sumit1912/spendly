"""Step 5 — category breakdown: get_category_breakdown() and the profile list."""

import database.db as db
from conftest import add_expense

SEED_ROWS = [
    (45.50, "Food"),
    (12.00, "Transport"),
    (120.00, "Bills"),
    (35.75, "Health"),
    (25.00, "Entertainment"),
    (60.99, "Shopping"),
    (20.00, "Other"),
    (27.00, "Food"),
]


def make_user(email="cat@example.com"):
    return db.create_user("Cat User", email, "password123")


def test_empty_user_returns_empty_list(flask_app):
    user_id = make_user()
    assert db.get_category_breakdown(user_id) == []


def test_seed_shaped_data_order_and_pcts(flask_app):
    user_id = make_user()
    for amount, category in SEED_ROWS:
        add_expense(user_id, amount, category, "2026-12-01")

    result = db.get_category_breakdown(user_id)

    assert [c["name"] for c in result] == [
        "Bills", "Food", "Shopping", "Health",
        "Entertainment", "Other", "Transport",
    ]
    assert [c["pct"] for c in result] == [35, 21, 18, 10, 7, 6, 3]
    assert sum(c["pct"] for c in result) == 100
    food = next(c for c in result if c["name"] == "Food")
    assert food["total"] == 72.50


def test_three_equal_categories_sum_to_100(flask_app):
    user_id = make_user()
    for category in ("Transport", "Bills", "Food"):
        add_expense(user_id, 10.00, category, "2026-12-01")

    result = db.get_category_breakdown(user_id)

    assert [c["name"] for c in result] == ["Bills", "Food", "Transport"]
    assert [c["pct"] for c in result] == [34, 33, 33]
    assert sum(c["pct"] for c in result) == 100


def test_single_category_is_100(flask_app):
    user_id = make_user()
    add_expense(user_id, 5.00, "Food", "2026-12-01")
    add_expense(user_id, 7.25, "Food", "2026-12-02")

    result = db.get_category_breakdown(user_id)

    assert result == [{"name": "Food", "total": 12.25, "pct": 100}]


def test_pct_values_are_int(flask_app):
    user_id = make_user()
    for amount, category in SEED_ROWS:
        add_expense(user_id, amount, category, "2026-12-01")

    for item in db.get_category_breakdown(user_id):
        assert type(item["pct"]) is int
        assert isinstance(item["total"], float)


def test_other_users_expenses_excluded(flask_app):
    user_id = make_user("mine@example.com")
    other_id = make_user("other@example.com")
    add_expense(user_id, 50.00, "Food", "2026-12-01")
    add_expense(other_id, 999.00, "Bills", "2026-12-01")
    add_expense(other_id, 1.00, "Food", "2026-12-01")

    result = db.get_category_breakdown(user_id)

    assert result == [{"name": "Food", "total": 50.00, "pct": 100}]


def test_profile_route_renders_category_rows(seeded_client):
    response = seeded_client.get("/profile")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert html.count('class="cat-row"') == 7
    for name in ("Bills", "Food", "Shopping", "Health",
                 "Entertainment", "Other", "Transport"):
        assert name in html
    assert "<progress" in html
