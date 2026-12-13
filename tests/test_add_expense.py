"""Tests for Step 7 "Add Expense": create_expense(), validate_expense() and
GET/POST /expenses/add, plus the Add expense link / flash on /profile."""
import os
import re
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db as db  # noqa: E402

ADD_URL = "/expenses/add"
PROFILE_URL = "/profile"
LOGIN_URL = "/login"

MSG_NO_AMOUNT = "Please enter an amount."
MSG_NOT_POSITIVE = "Amount must be a positive number."
MSG_TOO_BIG = "Amount must be at most ₹10,00,000."
MSG_DECIMALS = "Amount can have at most 2 decimal places."
MSG_CATEGORY = "Please choose a valid category."
MSG_DATE_FORMAT = "Please enter a date as YYYY-MM-DD."
MSG_DATE_FUTURE = "Date cannot be in the future."
MSG_DESC = "Description must be 200 characters or fewer."
MSG_ADDED = "Expense added."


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
    user = db.get_user_by_email("demo@spendly.com")
    return user["id"]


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
def empty_user_id(flask_app):
    return db.create_user("Eve", "eve@example.com", "password123")


@pytest.fixture
def empty_client(client, empty_user_id):
    return login_as(client, empty_user_id, "Eve")


def today_iso():
    return date.today().isoformat()


def count_expenses(user_id=None):
    conn = db.get_db()
    try:
        if user_id is None:
            row = conn.execute("SELECT COUNT(*) AS c FROM expenses").fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM expenses WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row["c"]
    finally:
        conn.close()


def fetch_expense(expense_id):
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def valid_form(**overrides):
    form = {
        "amount": "150.50",
        "category": "Food",
        "date": today_iso(),
        "description": "Lunch",
    }
    form.update(overrides)
    return form


def text(response):
    return response.get_data(as_text=True)


# --------------------------------------------------------------------------- #
# create_expense()                                                            #
# --------------------------------------------------------------------------- #

class TestCreateExpense:
    def test_create_expense_returns_new_id_and_stores_row(self, empty_user_id):
        new_id = db.create_expense(empty_user_id, 42.5, "Bills", "2026-01-02", "Power")
        assert isinstance(new_id, int), "create_expense should return the int id"
        row = fetch_expense(new_id)
        assert row is not None
        assert row["user_id"] == empty_user_id
        assert row["amount"] == pytest.approx(42.5)
        assert row["category"] == "Bills"
        assert row["date"] == "2026-01-02"
        assert row["description"] == "Power"

    def test_create_expense_without_description_stores_null(self, empty_user_id):
        new_id = db.create_expense(empty_user_id, 10, "Food", "2026-01-02")
        assert fetch_expense(new_id)["description"] is None

    def test_create_expense_ids_are_distinct(self, empty_user_id):
        a = db.create_expense(empty_user_id, 1, "Food", "2026-01-02")
        b = db.create_expense(empty_user_id, 1, "Food", "2026-01-02")
        assert a != b
        assert count_expenses(empty_user_id) == 2

    def test_create_expense_unknown_user_violates_foreign_key(self, flask_app):
        import sqlite3
        with pytest.raises(sqlite3.IntegrityError):
            db.create_expense(99999, 5, "Food", "2026-01-02")
        assert count_expenses() == 0

    def test_create_expense_sql_injection_in_description_is_stored_literally(
        self, empty_user_id
    ):
        payload = "x'); DROP TABLE expenses;--"
        new_id = db.create_expense(empty_user_id, 5, "Food", "2026-01-02", payload)
        assert fetch_expense(new_id)["description"] == payload
        assert count_expenses() == 1


# --------------------------------------------------------------------------- #
# validate_expense()                                                          #
# --------------------------------------------------------------------------- #

class TestValidateExpense:
    TODAY = date(2026, 6, 15)

    def validate(self, **overrides):
        from app import validate_expense
        fields = {"date": "2026-06-15", **overrides}
        return validate_expense(valid_form(**fields), today=self.TODAY)

    def test_valid_input_returns_clean_values_and_no_error(self):
        clean, error = self.validate()
        assert error is None
        assert clean["amount"] == 150.50
        assert isinstance(clean["amount"], float)
        assert clean["category"] == "Food"
        assert clean["expense_date"] == "2026-06-15"
        assert clean["description"] == "Lunch"

    def test_invalid_input_returns_none_clean_and_error(self):
        clean, error = self.validate(amount="0")
        assert clean is None
        assert error == MSG_NOT_POSITIVE

    @pytest.mark.parametrize("amount", ["0.01", "1000000", "1000000.00", "5"])
    def test_amount_boundaries_accepted(self, amount):
        clean, error = self.validate(amount=amount)
        assert error is None, f"{amount} should be accepted, got {error}"
        assert clean["amount"] == pytest.approx(float(amount))

    @pytest.mark.parametrize("amount,message", [
        ("", MSG_NO_AMOUNT),
        ("   ", MSG_NO_AMOUNT),
        ("0", MSG_NOT_POSITIVE),
        ("0.00", MSG_NOT_POSITIVE),
        ("-5", MSG_NOT_POSITIVE),
        ("abc", MSG_NOT_POSITIVE),
        ("1e", MSG_NOT_POSITIVE),
        ("1000000.01", MSG_TOO_BIG),
        ("2000000", MSG_TOO_BIG),
        ("12.345", MSG_DECIMALS),
        ("0.001", MSG_DECIMALS),
    ])
    def test_amount_errors(self, amount, message):
        clean, error = self.validate(amount=amount)
        assert clean is None
        assert error == message

    def test_missing_amount_key_is_treated_as_empty(self):
        from app import validate_expense
        form = valid_form()
        del form["amount"]
        clean, error = validate_expense(form, today=self.TODAY)
        assert clean is None
        assert error == MSG_NO_AMOUNT

    @pytest.mark.parametrize("category", ["Crypto", "", "food", "FOOD", "Food "])
    def test_invalid_category_rejected(self, category):
        clean, error = self.validate(category=category)
        assert clean is None
        assert error == MSG_CATEGORY

    @pytest.mark.parametrize("category", db.CATEGORIES)
    def test_every_known_category_accepted(self, category):
        clean, error = self.validate(category=category)
        assert error is None
        assert clean["category"] == category

    @pytest.mark.parametrize("value,message", [
        ("", MSG_DATE_FORMAT),
        ("2026-13-01", MSG_DATE_FORMAT),
        ("2026-02-30", MSG_DATE_FORMAT),
        ("2026-1-1", MSG_DATE_FORMAT),
        ("15/06/2026", MSG_DATE_FORMAT),
        ("not-a-date", MSG_DATE_FORMAT),
        ("2026-06-16", MSG_DATE_FUTURE),
        ("2030-01-01", MSG_DATE_FUTURE),
    ])
    def test_date_errors(self, value, message):
        from app import validate_expense
        clean, error = validate_expense(valid_form(date=value), today=self.TODAY)
        assert clean is None
        assert error == message

    def test_date_equal_to_today_accepted(self):
        clean, error = self.validate()
        assert error is None
        assert clean["expense_date"] == "2026-06-15"

    def test_description_200_chars_accepted_201_rejected(self):
        clean, error = self.validate(description="a" * 200)
        assert error is None
        assert clean["description"] == "a" * 200
        clean, error = self.validate(description="a" * 201)
        assert clean is None
        assert error == MSG_DESC

    def test_description_is_stripped_before_length_check(self):
        clean, error = self.validate(description="  " + "a" * 200 + "  ")
        assert error is None
        assert clean["description"] == "a" * 200

    @pytest.mark.parametrize("value", ["", "   "])
    def test_blank_description_becomes_none(self, value):
        clean, error = self.validate(description=value)
        assert error is None
        assert clean["description"] is None

    def test_missing_description_key_becomes_none(self):
        from app import validate_expense
        form = valid_form(date="2026-06-15")
        del form["description"]
        clean, error = validate_expense(form, today=self.TODAY)
        assert error is None
        assert clean["description"] is None

    def test_amount_rule_beats_category_rule(self):
        _, error = self.validate(amount="0", category="Crypto")
        assert error == MSG_NOT_POSITIVE

    def test_category_rule_beats_date_rule(self):
        _, error = self.validate(category="Crypto", date="2026-13-01")
        assert error == MSG_CATEGORY

    def test_date_rule_beats_description_rule(self):
        from app import validate_expense
        _, error = validate_expense(
            valid_form(date="2026-13-01", description="a" * 201), today=self.TODAY
        )
        assert error == MSG_DATE_FORMAT

    def test_all_rules_failing_reports_amount_first(self):
        from app import validate_expense
        _, error = validate_expense(
            {"amount": "", "category": "x", "date": "x", "description": "a" * 300},
            today=self.TODAY,
        )
        assert error == MSG_NO_AMOUNT

    def test_validate_defaults_today_to_real_today(self):
        from app import validate_expense
        clean, error = validate_expense(valid_form())
        assert error is None
        _, error = validate_expense(
            valid_form(date=(date.today() + timedelta(days=1)).isoformat())
        )
        assert error == MSG_DATE_FUTURE


# --------------------------------------------------------------------------- #
# Auth guard                                                                  #
# --------------------------------------------------------------------------- #

class TestAuthGuard:
    def test_get_add_expense_logged_out_redirects_to_login(self, client):
        resp = client.get(ADD_URL)
        assert resp.status_code == 302
        assert LOGIN_URL in resp.headers["Location"]

    def test_post_add_expense_logged_out_redirects_and_inserts_nothing(
        self, client, demo_user_id
    ):
        before = count_expenses()
        resp = client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 302
        assert LOGIN_URL in resp.headers["Location"]
        assert count_expenses() == before, "Logged-out POST must not insert"


# --------------------------------------------------------------------------- #
# GET form                                                                    #
# --------------------------------------------------------------------------- #

class TestAddExpenseForm:
    def test_get_returns_200_with_heading(self, demo_client):
        resp = demo_client.get(ADD_URL)
        assert resp.status_code == 200
        assert "Add expense" in text(resp)

    @pytest.mark.parametrize("name", ["amount", "category", "date", "description"])
    def test_form_has_named_field(self, demo_client, name):
        html = text(demo_client.get(ADD_URL))
        assert re.search(rf"""name\s*=\s*["']{name}["']""", html), (
            f"Expected a field named {name}"
        )

    def test_form_posts_to_add_expense(self, demo_client):
        html = text(demo_client.get(ADD_URL))
        assert re.search(r"<form\b[^>]*method\s*=\s*[\"']post[\"']", html, re.I)
        assert re.search(r"<form\b[^>]*action\s*=\s*[\"']/expenses/add[\"']", html)

    def test_form_lists_all_seven_categories(self, demo_client):
        html = text(demo_client.get(ADD_URL))
        assert len(db.CATEGORIES) == 7
        for category in db.CATEGORIES:
            assert re.search(
                rf"<option\b[^>]*>\s*{re.escape(category)}\s*</option>", html
            ), f"Missing category option {category}"

    def test_form_has_choose_category_placeholder(self, demo_client):
        assert "Choose a category" in text(demo_client.get(ADD_URL))

    def test_date_defaults_to_today_and_max_is_today(self, demo_client):
        html = text(demo_client.get(ADD_URL))
        assert f'value="{today_iso()}"' in html, "Date should default to today"
        assert f'max="{today_iso()}"' in html, "Date max should be today"

    def test_form_has_save_button_and_cancel_link_to_profile(self, demo_client):
        html = text(demo_client.get(ADD_URL))
        assert "Save expense" in html
        assert "Cancel" in html
        cancel = re.search(r"<a\b[^>]*href\s*=\s*[\"']([^\"']*)[\"'][^>]*>\s*Cancel",
                           html)
        assert cancel, "Cancel should be a link"
        assert cancel.group(1) == PROFILE_URL

    def test_get_does_not_insert(self, demo_client):
        before = count_expenses()
        demo_client.get(ADD_URL)
        assert count_expenses() == before


# --------------------------------------------------------------------------- #
# Profile page integration points                                             #
# --------------------------------------------------------------------------- #

class TestProfileAddLink:
    def test_profile_shows_add_expense_link_for_seeded_user(self, demo_client):
        html = text(demo_client.get(PROFILE_URL))
        assert re.search(
            r"<a\b[^>]*href\s*=\s*[\"']/expenses/add[\"'][^>]*>\s*(\+\s*)?Add expense",
            html,
        ), "Profile should link to Add expense"

    def test_profile_empty_state_shows_add_first_expense_link(self, empty_client):
        html = text(empty_client.get(PROFILE_URL))
        assert "Add your first expense" in html
        assert "/expenses/add" in html

    def test_profile_has_no_flash_without_adding(self, demo_client):
        assert MSG_ADDED not in text(demo_client.get(PROFILE_URL))


# --------------------------------------------------------------------------- #
# Happy path                                                                  #
# --------------------------------------------------------------------------- #

class TestAddExpenseSuccess:
    def test_post_valid_redirects_to_profile(self, demo_client):
        resp = demo_client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith(PROFILE_URL)

    def test_flash_message_shown_after_following_redirect(self, demo_client):
        resp = demo_client.post(ADD_URL, data=valid_form(), follow_redirects=True)
        assert resp.status_code == 200
        assert MSG_ADDED in text(resp)

    def test_flash_message_not_repeated_on_second_profile_load(self, demo_client):
        demo_client.post(ADD_URL, data=valid_form(), follow_redirects=True)
        assert MSG_ADDED not in text(demo_client.get(PROFILE_URL))

    def test_row_stored_with_expected_values(self, demo_client, demo_user_id):
        demo_client.post(ADD_URL, data=valid_form())
        newest = db.get_recent_transactions(demo_user_id)[0]
        row = fetch_expense(newest["id"])
        assert row["user_id"] == demo_user_id
        assert row["amount"] == pytest.approx(150.50)
        assert row["category"] == "Food"
        assert row["date"] == today_iso()
        assert row["description"] == "Lunch"

    def test_new_expense_is_top_recent_transaction(self, demo_client, demo_user_id):
        demo_client.post(ADD_URL, data=valid_form())
        top = db.get_recent_transactions(demo_user_id)[0]
        assert top["description"] == "Lunch"
        assert top["amount"] == pytest.approx(150.50)
        assert top["category"] == "Food"
        assert top["date"] == today_iso()

    def test_profile_html_shows_new_expense_and_updated_totals(self, demo_client):
        resp = demo_client.post(ADD_URL, data=valid_form(), follow_redirects=True)
        html = text(resp)
        assert "Lunch" in html
        assert "₹150.50" in html
        assert "₹496.74" in html, "Total should rise from 346.24 to 496.74"
        assert "₹346.24" not in html

    def test_summary_totals_and_count_updated(self, demo_client, demo_user_id):
        before = db.get_summary_stats(demo_user_id)
        assert before["total_spent"] == pytest.approx(346.24)
        assert before["transaction_count"] == 8
        demo_client.post(ADD_URL, data=valid_form())
        after = db.get_summary_stats(demo_user_id)
        assert after["total_spent"] == pytest.approx(496.74)
        assert after["transaction_count"] == 9
        assert count_expenses(demo_user_id) == 9

    def test_category_breakdown_reflects_new_expense(self, demo_client, demo_user_id):
        def food_total():
            items = db.get_category_breakdown(demo_user_id)
            return next(i["total"] for i in items if i["name"] == "Food")
        assert food_total() == pytest.approx(72.50)
        demo_client.post(ADD_URL, data=valid_form())
        assert food_total() == pytest.approx(223.00)

    def test_empty_description_saves_with_null(self, demo_client, demo_user_id):
        resp = demo_client.post(ADD_URL, data=valid_form(description=""))
        assert resp.status_code == 302
        top = db.get_recent_transactions(demo_user_id)[0]
        assert fetch_expense(top["id"])["description"] is None
        assert count_expenses(demo_user_id) == 9

    def test_description_omitted_from_form_saves(self, demo_client, demo_user_id):
        form = valid_form()
        del form["description"]
        resp = demo_client.post(ADD_URL, data=form)
        assert resp.status_code == 302
        assert count_expenses(demo_user_id) == 9

    def test_description_is_stripped(self, demo_client, demo_user_id):
        demo_client.post(ADD_URL, data=valid_form(description="  Lunch  "))
        top = db.get_recent_transactions(demo_user_id)[0]
        assert top["description"] == "Lunch"

    @pytest.mark.parametrize("category", db.CATEGORIES)
    def test_every_category_can_be_saved(self, demo_client, demo_user_id, category):
        resp = demo_client.post(ADD_URL, data=valid_form(category=category))
        assert resp.status_code == 302
        assert db.get_recent_transactions(demo_user_id)[0]["category"] == category

    @pytest.mark.parametrize("amount,expected", [
        ("0.01", 0.01), ("1000000", 1000000.0), ("12", 12.0), ("7.5", 7.5),
    ])
    def test_amount_boundaries_saved(self, empty_client, empty_user_id,
                                     amount, expected):
        resp = empty_client.post(ADD_URL, data=valid_form(amount=amount))
        assert resp.status_code == 302
        top = db.get_recent_transactions(empty_user_id)[0]
        assert top["amount"] == pytest.approx(expected)

    def test_past_date_accepted(self, empty_client, empty_user_id):
        past = (date.today() - timedelta(days=400)).isoformat()
        resp = empty_client.post(ADD_URL, data=valid_form(date=past))
        assert resp.status_code == 302
        assert db.get_recent_transactions(empty_user_id)[0]["date"] == past

    def test_description_of_200_chars_accepted(self, empty_client, empty_user_id):
        resp = empty_client.post(ADD_URL, data=valid_form(description="a" * 200))
        assert resp.status_code == 302
        assert count_expenses(empty_user_id) == 1

    def test_sql_injection_description_stored_literally(self, demo_client,
                                                         demo_user_id):
        payload = "x'); DROP TABLE expenses;--"
        resp = demo_client.post(ADD_URL, data=valid_form(description=payload))
        assert resp.status_code == 302
        top = db.get_recent_transactions(demo_user_id)[0]
        assert top["description"] == payload
        assert count_expenses(demo_user_id) == 9

    def test_html_in_description_is_escaped_on_profile(self, demo_client):
        resp = demo_client.post(
            ADD_URL, data=valid_form(description="<script>alert(1)</script>"),
            follow_redirects=True,
        )
        html = text(resp)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

    def test_first_expense_for_empty_user_replaces_empty_state(
        self, empty_client, empty_user_id
    ):
        resp = empty_client.post(ADD_URL, data=valid_form(), follow_redirects=True)
        html = text(resp)
        assert MSG_ADDED in html
        assert "Lunch" in html
        assert "Add your first expense" not in html
        assert db.get_summary_stats(empty_user_id)["transaction_count"] == 1


# --------------------------------------------------------------------------- #
# Rejections                                                                  #
# --------------------------------------------------------------------------- #

class TestAddExpenseRejections:
    def assert_rejected(self, client, user_id, data, message):
        before = count_expenses()
        resp = client.post(ADD_URL, data=data)
        assert resp.status_code == 400, f"Expected 400, got {resp.status_code}"
        html = text(resp)
        assert message in html, f"Expected inline error {message!r}"
        assert "Save expense" in html, "Form should be re-rendered"
        assert count_expenses() == before, "Rejected submission must not insert"
        return html

    @pytest.mark.parametrize("amount,message", [
        ("0", MSG_NOT_POSITIVE),
        ("-5", MSG_NOT_POSITIVE),
        ("abc", MSG_NOT_POSITIVE),
        ("12.345", MSG_DECIMALS),
        ("", MSG_NO_AMOUNT),
        ("1000000.01", MSG_TOO_BIG),
    ])
    def test_bad_amount_rejected_with_matching_error(
        self, demo_client, demo_user_id, amount, message
    ):
        html = self.assert_rejected(
            demo_client, demo_user_id, valid_form(amount=amount), message
        )
        # Other submitted fields are kept
        assert "Lunch" in html, "Description should be kept"
        assert f'value="{today_iso()}"' in html, "Date should be kept"
        assert re.search(r"<option\b[^>]*\bselected\b[^>]*>\s*Food", html) or \
            re.search(r"<option\b[^>]*value\s*=\s*[\"']Food[\"'][^>]*\bselected\b",
                      html), "Category should stay selected"

    @pytest.mark.parametrize("amount", ["NaN", "nan", "Infinity", "-Infinity", "inf"])
    def test_nonfinite_amount_rejected_without_error_500(
        self, demo_client, demo_user_id, amount
    ):
        before = count_expenses()
        resp = demo_client.post(ADD_URL, data=valid_form(amount=amount))
        assert resp.status_code == 400, f"{amount} must be rejected with 400"
        html = text(resp)
        assert any(m in html for m in (MSG_NOT_POSITIVE, MSG_TOO_BIG)), (
            "Expected an amount error message"
        )
        assert count_expenses() == before

    def test_amount_field_missing_entirely_rejected(self, demo_client, demo_user_id):
        form = valid_form()
        del form["amount"]
        self.assert_rejected(demo_client, demo_user_id, form, MSG_NO_AMOUNT)

    def test_submitted_bad_amount_value_is_kept_in_form(self, demo_client,
                                                        demo_user_id):
        html = self.assert_rejected(
            demo_client, demo_user_id, valid_form(amount="12.345"), MSG_DECIMALS
        )
        assert "12.345" in html

    def test_invalid_category_rejected(self, demo_client, demo_user_id):
        html = self.assert_rejected(
            demo_client, demo_user_id, valid_form(category="Crypto"), MSG_CATEGORY
        )
        assert "150.50" in html, "Amount should be kept"
        assert "Lunch" in html, "Description should be kept"

    def test_missing_category_rejected(self, demo_client, demo_user_id):
        form = valid_form()
        del form["category"]
        self.assert_rejected(demo_client, demo_user_id, form, MSG_CATEGORY)

    @pytest.mark.parametrize("value", ["2026-13-01", "2026-1-1", "", "garbage",
                                       "2026-02-30"])
    def test_bad_date_rejected(self, demo_client, demo_user_id, value):
        html = self.assert_rejected(
            demo_client, demo_user_id, valid_form(date=value), MSG_DATE_FORMAT
        )
        assert "150.50" in html, "Amount should be kept"
        assert "Lunch" in html, "Description should be kept"

    def test_tomorrow_rejected_as_future(self, demo_client, demo_user_id):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.assert_rejected(
            demo_client, demo_user_id, valid_form(date=tomorrow), MSG_DATE_FUTURE
        )

    def test_far_future_year_rejected(self, demo_client, demo_user_id):
        self.assert_rejected(
            demo_client, demo_user_id, valid_form(date="9999-12-31"), MSG_DATE_FUTURE
        )

    def test_description_201_chars_rejected(self, demo_client, demo_user_id):
        self.assert_rejected(
            demo_client, demo_user_id, valid_form(description="a" * 201), MSG_DESC
        )

    def test_first_failing_rule_wins_in_route(self, demo_client, demo_user_id):
        data = valid_form(amount="0", category="Crypto", date="bad",
                          description="a" * 300)
        html = self.assert_rejected(demo_client, demo_user_id, data, MSG_NOT_POSITIVE)
        for other in (MSG_CATEGORY, MSG_DATE_FORMAT, MSG_DESC):
            assert other not in html, "Only the first error should be shown"

    def test_rejected_submission_does_not_flash_success(self, demo_client):
        resp = demo_client.post(ADD_URL, data=valid_form(amount="0"))
        assert MSG_ADDED not in text(resp)
        assert MSG_ADDED not in text(demo_client.get(PROFILE_URL))

    def test_rejected_submission_leaves_stats_unchanged(self, demo_client,
                                                        demo_user_id):
        demo_client.post(ADD_URL, data=valid_form(category="Crypto"))
        stats = db.get_summary_stats(demo_user_id)
        assert stats["total_spent"] == pytest.approx(346.24)
        assert stats["transaction_count"] == 8


# --------------------------------------------------------------------------- #
# Ownership and idempotency                                                   #
# --------------------------------------------------------------------------- #

class TestOwnershipAndRefresh:
    def test_other_users_profile_unchanged(self, demo_client, demo_user_id):
        other_id = db.create_user("Bob", "bob@example.com", "password123")
        demo_client.post(ADD_URL, data=valid_form())
        assert count_expenses(other_id) == 0
        assert db.get_summary_stats(other_id)["total_spent"] == 0
        assert db.get_recent_transactions(other_id) == []
        assert count_expenses(demo_user_id) == 9

    # demo_user_id comes first: seed_db() is a no-op once any user exists.
    def test_expense_goes_to_signed_in_user_not_other(self, demo_user_id,
                                                      empty_client, empty_user_id):
        before_demo = count_expenses(demo_user_id)
        empty_client.post(ADD_URL, data=valid_form())
        assert count_expenses(empty_user_id) == 1
        assert count_expenses(demo_user_id) == before_demo

    def test_forged_user_id_form_field_is_ignored(self, demo_user_id,
                                                  empty_client, empty_user_id):
        before_demo = count_expenses(demo_user_id)
        resp = empty_client.post(
            ADD_URL, data=valid_form(user_id=str(demo_user_id))
        )
        assert resp.status_code == 302
        assert count_expenses(demo_user_id) == before_demo, (
            "A forged user_id must not attach the expense to another user"
        )
        assert count_expenses(empty_user_id) == 1

    def test_refreshing_profile_after_save_does_not_duplicate(
        self, demo_client, demo_user_id
    ):
        demo_client.post(ADD_URL, data=valid_form(), follow_redirects=True)
        assert count_expenses(demo_user_id) == 9
        demo_client.get(PROFILE_URL)
        demo_client.get(PROFILE_URL)
        assert count_expenses(demo_user_id) == 9

    def test_post_redirect_get_leaves_no_resubmission_on_followup(
        self, demo_client, demo_user_id
    ):
        resp = demo_client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 302, "Success must redirect, not render"
        demo_client.get(resp.headers["Location"])
        assert count_expenses(demo_user_id) == 9


# --------------------------------------------------------------------------- #
# Hardening from code review: CSRF, stale session, methods, error page        #
# --------------------------------------------------------------------------- #

class TestCsrf:

    def test_form_contains_session_csrf_token(self, demo_client):
        html = text(demo_client.get(ADD_URL))
        assert f'name="csrf_token" value="{TEST_CSRF_TOKEN}"' in html

    def test_token_in_form_field_is_accepted(self, demo_client, demo_user_id):
        demo_client.environ_base.pop("HTTP_X_CSRF_TOKEN")
        resp = demo_client.post(
            ADD_URL, data=valid_form(csrf_token=TEST_CSRF_TOKEN)
        )
        assert resp.status_code == 302
        assert count_expenses(demo_user_id) == 9

    def test_missing_token_is_rejected_without_insert(self, demo_client,
                                                      demo_user_id):
        demo_client.environ_base.pop("HTTP_X_CSRF_TOKEN")
        resp = demo_client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 400
        assert count_expenses(demo_user_id) == 8

    def test_wrong_token_is_rejected_without_insert(self, demo_client,
                                                    demo_user_id):
        demo_client.environ_base["HTTP_X_CSRF_TOKEN"] = "forged"
        resp = demo_client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 400
        assert count_expenses(demo_user_id) == 8

    def test_session_without_token_is_rejected(self, client, demo_user_id):
        with client.session_transaction() as sess:
            sess["user_id"] = demo_user_id
            sess["user_name"] = "Demo User"
        resp = client.post(ADD_URL, data=valid_form(csrf_token=""))
        assert resp.status_code == 400
        assert count_expenses(demo_user_id) == 8


class TestStaleSessionAndMethods:

    def test_deleted_user_session_is_cleared_and_sent_to_login(self, client,
                                                                flask_app):
        login_as(client, 99999, "Ghost")
        resp = client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith(LOGIN_URL)
        assert count_expenses() == 0
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    @pytest.mark.parametrize("method", ["put", "delete", "patch"])
    def test_unsupported_methods_return_405(self, demo_client, method):
        resp = getattr(demo_client, method)(ADD_URL)
        assert resp.status_code == 405

    def test_unexpected_error_renders_friendly_500_page(self, demo_client,
                                                        flask_app, monkeypatch):
        import app as app_module

        def boom(*args, **kwargs):
            raise RuntimeError("database exploded")

        monkeypatch.setattr(app_module, "create_expense", boom)
        monkeypatch.setitem(flask_app.config, "PROPAGATE_EXCEPTIONS", False)
        resp = demo_client.post(ADD_URL, data=valid_form())
        assert resp.status_code == 500
        assert "Something went wrong" in text(resp)
        assert "database exploded" not in text(resp)
