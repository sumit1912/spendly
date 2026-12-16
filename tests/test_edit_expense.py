"""Tests for Step 8 "Edit Expense": get_expense(), update_expense() and
GET/POST /expenses/<id>/edit, plus the per-row Edit links on /profile."""
import os
import re
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db as db  # noqa: E402

PROFILE_URL = "/profile"
LOGIN_URL = "/login"
ADD_URL = "/expenses/add"

MSG_NO_AMOUNT = "Please enter an amount."
MSG_NOT_POSITIVE = "Amount must be a positive number."
MSG_DECIMALS = "Amount can have at most 2 decimal places."
MSG_CATEGORY = "Please choose a valid category."
MSG_DATE_FORMAT = "Please enter a date as YYYY-MM-DD."
MSG_DATE_FUTURE = "Date cannot be in the future."
MSG_UPDATED = "Expense updated."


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
def demo_user_id(flask_app):
    db.seed_db()
    return db.get_user_by_email("demo@spendly.com")["id"]


TEST_CSRF_TOKEN = "test-csrf-token"


def login_as(client, user_id, name):
    """Sign the client in and send a valid CSRF token with every request."""
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = name
        sess["csrf_token"] = TEST_CSRF_TOKEN
    client.environ_base["HTTP_X_CSRF_TOKEN"] = TEST_CSRF_TOKEN
    return client


@pytest.fixture
def demo_client(client, demo_user_id):
    return login_as(client, demo_user_id, "Demo User")


@pytest.fixture
def other_user_id(demo_user_id):
    # Depends on demo_user_id: seed_db() is a no-op once any user exists.
    return db.create_user("Eve", "eve@example.com", "password123")


@pytest.fixture
def other_client(client, other_user_id):
    return login_as(client, other_user_id, "Eve")


def fetch_expense(expense_id):
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def find_expense_id(user_id, description):
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT id FROM expenses WHERE user_id = ? AND description = ?",
            (user_id, description),
        ).fetchone()
        return row["id"]
    finally:
        conn.close()


@pytest.fixture
def groceries(demo_user_id):
    """The seeded 'Groceries' expense: 45.50, Food."""
    expense_id = find_expense_id(demo_user_id, "Groceries")
    return fetch_expense(expense_id)


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def form_from(expense, **overrides):
    form = {
        "amount": f"{expense['amount']:.2f}",
        "category": expense["category"],
        "date": expense["date"],
        "description": expense["description"] or "",
    }
    form.update(overrides)
    return form


def text(response):
    return response.get_data(as_text=True)


# --------------------------------------------------------------------------- #
# get_expense()                                                               #
# --------------------------------------------------------------------------- #

def test_get_expense_returns_owned_expense_as_dict(demo_user_id, groceries):
    expense = db.get_expense(groceries["id"], demo_user_id)
    assert expense == {
        "id": groceries["id"],
        "amount": 45.50,
        "category": "Food",
        "date": groceries["date"],
        "description": "Groceries",
    }


def test_get_expense_returns_none_for_other_user(other_user_id, groceries):
    assert db.get_expense(groceries["id"], other_user_id) is None


def test_get_expense_returns_none_for_missing_id(demo_user_id):
    assert db.get_expense(999999, demo_user_id) is None


# --------------------------------------------------------------------------- #
# update_expense()                                                            #
# --------------------------------------------------------------------------- #

def test_update_expense_changes_all_fields(demo_user_id, groceries):
    day = date.today().isoformat()
    assert db.update_expense(groceries["id"], demo_user_id, 99.99,
                             "Shopping", day, "Groceries + snacks") is True
    row = fetch_expense(groceries["id"])
    assert row["amount"] == 99.99
    assert row["category"] == "Shopping"
    assert row["date"] == day
    assert row["description"] == "Groceries + snacks"


def test_update_expense_keeps_owner_and_created_at(demo_user_id, groceries):
    db.update_expense(groceries["id"], demo_user_id, 1.00, "Other",
                      groceries["date"], None)
    row = fetch_expense(groceries["id"])
    assert row["user_id"] == demo_user_id
    assert row["created_at"] == groceries["created_at"]
    assert row["description"] is None


def test_update_expense_refuses_other_users_expense(other_user_id, groceries):
    assert db.update_expense(groceries["id"], other_user_id, 1.00, "Other",
                             groceries["date"], "hacked") is False
    assert fetch_expense(groceries["id"]) == groceries


def test_update_expense_returns_false_for_missing_id(demo_user_id):
    assert db.update_expense(999999, demo_user_id, 1.00, "Other",
                             date.today().isoformat()) is False


# --------------------------------------------------------------------------- #
# Auth                                                                        #
# --------------------------------------------------------------------------- #

def test_logged_out_get_redirects_to_login(client, groceries):
    response = client.get(edit_url(groceries["id"]))
    assert response.status_code == 302
    assert response.headers["Location"].endswith(LOGIN_URL)


def test_logged_out_post_redirects_and_changes_nothing(client, groceries):
    response = client.post(edit_url(groceries["id"]),
                           data=form_from(groceries, amount="1.00"))
    assert response.status_code == 302
    assert response.headers["Location"].endswith(LOGIN_URL)
    assert fetch_expense(groceries["id"]) == groceries


# --------------------------------------------------------------------------- #
# GET /expenses/<id>/edit                                                     #
# --------------------------------------------------------------------------- #

def test_get_prefills_form_with_current_values(demo_client, groceries):
    response = demo_client.get(edit_url(groceries["id"]))
    body = text(response)
    assert response.status_code == 200
    assert "Edit expense" in body
    assert 'value="45.50"' in body
    assert re.search(r'<option value="Food"\s+selected>', body)
    assert f'value="{groceries["date"]}"' in body
    assert 'value="Groceries"' in body
    assert "Save changes" in body
    assert 'name="csrf_token"' in body


def test_get_form_posts_back_to_edit_url(demo_client, groceries):
    body = text(demo_client.get(edit_url(groceries["id"])))
    assert f'action="{edit_url(groceries["id"])}"' in body
    assert f'href="{PROFILE_URL}"' in body  # Cancel


def test_get_missing_expense_is_404(demo_client):
    assert demo_client.get(edit_url(999999)).status_code == 404


def test_get_other_users_expense_is_404(other_client, groceries):
    assert other_client.get(edit_url(groceries["id"])).status_code == 404


# --------------------------------------------------------------------------- #
# POST /expenses/<id>/edit — success                                          #
# --------------------------------------------------------------------------- #

def test_post_updates_and_redirects_with_flash(demo_client, groceries):
    response = demo_client.post(edit_url(groceries["id"]),
                                data=form_from(groceries, amount="55.50"))
    assert response.status_code == 302
    assert response.headers["Location"].endswith(PROFILE_URL)
    assert fetch_expense(groceries["id"])["amount"] == 55.50

    profile = text(demo_client.get(PROFILE_URL))
    assert MSG_UPDATED in profile
    assert "₹55.50" in profile


def test_post_updates_summary_stats(demo_client, demo_user_id, groceries):
    demo_client.post(edit_url(groceries["id"]),
                     data=form_from(groceries, amount="55.50"))
    stats = db.get_summary_stats(demo_user_id)
    assert stats["total_spent"] == 356.24
    assert stats["transaction_count"] == 8
    totals = {c["name"]: c["total"]
              for c in db.get_category_breakdown(demo_user_id)}
    assert totals["Food"] == 82.50  # 55.50 + 27.00 (Dinner out)


def test_post_category_change_moves_breakdown(demo_client, demo_user_id,
                                              groceries):
    demo_client.post(edit_url(groceries["id"]),
                     data=form_from(groceries, category="Shopping"))
    totals = {c["name"]: c["total"]
              for c in db.get_category_breakdown(demo_user_id)}
    assert totals["Food"] == 27.00
    assert totals["Shopping"] == 106.49


def test_post_clearing_description_stores_null(demo_client, groceries):
    demo_client.post(edit_url(groceries["id"]),
                     data=form_from(groceries, description="   "))
    assert fetch_expense(groceries["id"])["description"] is None
    profile = text(demo_client.get(PROFILE_URL))
    assert "Groceries" not in profile
    assert "<td>—</td>" in profile


def test_post_with_csrf_form_field_is_accepted(demo_client, groceries):
    demo_client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    response = demo_client.post(
        edit_url(groceries["id"]),
        data=form_from(groceries, amount="10.00", csrf_token=TEST_CSRF_TOKEN),
    )
    assert response.status_code == 302
    assert fetch_expense(groceries["id"])["amount"] == 10.00


def test_refreshing_profile_does_not_reapply_edit(demo_client, demo_user_id,
                                                  groceries):
    demo_client.post(edit_url(groceries["id"]),
                     data=form_from(groceries, amount="55.50"))
    demo_client.get(PROFILE_URL)
    demo_client.get(PROFILE_URL)
    assert db.get_summary_stats(demo_user_id)["transaction_count"] == 8


# --------------------------------------------------------------------------- #
# POST /expenses/<id>/edit — rejected                                         #
# --------------------------------------------------------------------------- #

FUTURE = "tomorrow"  # resolved inside the test so it never goes stale


@pytest.mark.parametrize("field, value, message", [
    ("amount", "", MSG_NO_AMOUNT),
    ("amount", "0", MSG_NOT_POSITIVE),
    ("amount", "-5", MSG_NOT_POSITIVE),
    ("amount", "abc", MSG_NOT_POSITIVE),
    ("amount", "12.345", MSG_DECIMALS),
    ("category", "Crypto", MSG_CATEGORY),
    ("date", "2026-13-01", MSG_DATE_FORMAT),
    ("date", FUTURE, MSG_DATE_FUTURE),
])
def test_invalid_input_rerenders_and_changes_nothing(demo_client, groceries,
                                                     field, value, message):
    if value == FUTURE:
        value = (date.today() + timedelta(days=1)).isoformat()
    response = demo_client.post(edit_url(groceries["id"]),
                                data=form_from(groceries, **{field: value}))
    body = text(response)
    assert response.status_code == 400
    assert message in body
    assert "Edit expense" in body
    assert f'action="{edit_url(groceries["id"])}"' in body
    assert fetch_expense(groceries["id"]) == groceries


def test_invalid_input_keeps_submitted_values(demo_client, groceries):
    response = demo_client.post(
        edit_url(groceries["id"]),
        data=form_from(groceries, amount="abc", description="Changed text"),
    )
    assert 'value="Changed text"' in text(response)


def test_post_missing_expense_is_404(demo_client, groceries):
    response = demo_client.post(edit_url(999999), data=form_from(groceries))
    assert response.status_code == 404


def test_post_other_users_expense_is_404_and_unchanged(other_client,
                                                       groceries):
    response = other_client.post(
        edit_url(groceries["id"]),
        data=form_from(groceries, amount="1.00", description="hacked"),
    )
    assert response.status_code == 404
    assert fetch_expense(groceries["id"]) == groceries


def test_post_without_csrf_token_is_400(demo_client, groceries):
    demo_client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    response = demo_client.post(edit_url(groceries["id"]),
                                data=form_from(groceries, amount="1.00"))
    assert response.status_code == 400
    assert fetch_expense(groceries["id"]) == groceries


def test_post_with_wrong_csrf_token_is_400(demo_client, groceries):
    demo_client.environ_base["HTTP_X_CSRF_TOKEN"] = "wrong"
    response = demo_client.post(edit_url(groceries["id"]),
                                data=form_from(groceries, amount="1.00"))
    assert response.status_code == 400
    assert fetch_expense(groceries["id"]) == groceries


# --------------------------------------------------------------------------- #
# Profile Edit links and add page                                             #
# --------------------------------------------------------------------------- #

def test_profile_has_edit_link_per_row(demo_client, demo_user_id):
    body = text(demo_client.get(PROFILE_URL))
    for tx in db.get_recent_transactions(demo_user_id):
        assert f'href="{edit_url(tx["id"])}"' in body
    assert body.count('class="tx-edit"') == 8


def test_profile_edit_link_has_accessible_label(demo_client, groceries):
    body = text(demo_client.get(PROFILE_URL))
    assert 'aria-label="Edit Groceries, ' in body


def test_empty_profile_has_no_edit_links(client, flask_app):
    user_id = db.create_user("Solo", "solo@example.com", "password123")
    login_as(client, user_id, "Solo")
    body = text(client.get(PROFILE_URL))
    assert 'class="tx-edit"' not in body
    assert 'colspan="5"' in body
    assert "No transactions yet" in body


def test_add_page_still_renders_shared_fields(demo_client):
    body = text(demo_client.get(ADD_URL))
    assert "Add expense" in body
    assert "Save expense" in body
    for name in ("amount", "category", "date", "description"):
        assert f'name="{name}"' in body
