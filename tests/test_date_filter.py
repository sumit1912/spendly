"""Tests for Step 06: date filter on the profile page (GET /profile?start=&end=)."""
import re
import sys
import os
from contextlib import closing
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db as db  # noqa: E402

ERR_FORMAT = "Please enter dates as YYYY-MM-DD."
ERR_ORDER = "Start date must be on or before end date."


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


def add_expense(user_id, amount, category, day, description):
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )


def login(client, user_id, name="Tester"):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = name


@pytest.fixture
def user_id(flask_app):
    uid = db.create_user("Alice", "alice@example.com", "password123")
    add_expense(uid, 100, "Bills", "2026-11-30", "NovBillMarker")
    add_expense(uid, 10, "Food", "2026-12-01", "DecOneFoodMarker")
    add_expense(uid, 20, "Transport", "2026-12-10", "DecTenTransportMarker")
    add_expense(uid, 30, "Food", "2026-12-31", "DecLastFoodMarker")
    return uid


@pytest.fixture
def other_user_id(flask_app):
    uid = db.create_user("Bob", "bob@example.com", "password123")
    add_expense(uid, 999, "Bills", "2026-12-05", "OtherUserSecretMarker")
    return uid


@pytest.fixture
def auth_client(client, user_id, other_user_id):
    login(client, user_id, "Alice")
    return client


def get_profile(client, query=""):
    resp = client.get("/profile" + query)
    return resp, resp.get_data(as_text=True)


# --------------------------------------------------------------------------- #
# Auth guard                                                                  #
# --------------------------------------------------------------------------- #

class TestAuthGuard:
    def test_profile_with_filter_logged_out_redirects_to_login(self, client):
        resp = client.get("/profile?start=2026-12-01")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]

    def test_profile_with_full_range_logged_out_redirects_to_login(self, client):
        resp = client.get("/profile?start=2026-12-01&end=2026-12-31")
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


# --------------------------------------------------------------------------- #
# No filter = all-time behaviour                                              #
# --------------------------------------------------------------------------- #

class TestNoFilter:
    def test_no_params_shows_all_time_total_and_all_transactions(self, auth_client):
        resp, html = get_profile(auth_client)
        assert resp.status_code == 200
        assert "₹160.00" in html, "all-time total should be 100+10+20+30"
        for marker in ("NovBillMarker", "DecOneFoodMarker",
                       "DecTenTransportMarker", "DecLastFoodMarker"):
            assert marker in html, f"{marker} should show in all-time view"
        assert ERR_FORMAT not in html
        assert ERR_ORDER not in html

    def test_demo_user_unfiltered_shows_seeded_totals(self, flask_app, client):
        db.seed_db()
        demo = db.get_user_by_email("demo@spendly.com")
        login(client, demo["id"], "Demo")
        resp, html = get_profile(client)
        assert resp.status_code == 200
        assert "₹346.24" in html
        stats = db.get_summary_stats(demo["id"])
        assert stats["transaction_count"] == 8
        assert len(db.get_category_breakdown(demo["id"])) == 7

    @pytest.mark.parametrize("query", ["?start=", "?end=", "?start=&end="])
    def test_empty_params_treated_as_not_given(self, auth_client, query):
        resp, html = get_profile(auth_client, query)
        assert resp.status_code == 200
        assert "₹160.00" in html
        assert ERR_FORMAT not in html
        assert ERR_ORDER not in html


# --------------------------------------------------------------------------- #
# Valid ranges                                                                #
# --------------------------------------------------------------------------- #

class TestRangeFiltering:
    def test_both_bounds_inclusive_filters_all_sections(self, auth_client):
        resp, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-31")
        assert resp.status_code == 200
        assert "₹60.00" in html, "Dec total should be 10+20+30"
        assert "₹160.00" not in html
        assert "NovBillMarker" not in html, "30 Nov is before start"
        for marker in ("DecOneFoodMarker", "DecTenTransportMarker",
                       "DecLastFoodMarker"):
            assert marker in html, f"{marker} should be inside the range"
        assert ERR_FORMAT not in html and ERR_ORDER not in html

    def test_start_boundary_is_inclusive(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-01")
        assert "DecOneFoodMarker" in html
        assert "DecTenTransportMarker" not in html
        assert "₹10.00" in html

    def test_end_boundary_is_inclusive(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-31&end=2026-12-31")
        assert "DecLastFoodMarker" in html
        assert "DecOneFoodMarker" not in html
        assert "₹30.00" in html

    def test_only_start_filters_on_or_after(self, auth_client):
        resp, html = get_profile(auth_client, "?start=2026-12-10")
        assert resp.status_code == 200
        assert "DecTenTransportMarker" in html
        assert "DecLastFoodMarker" in html
        assert "DecOneFoodMarker" not in html
        assert "NovBillMarker" not in html
        assert "₹50.00" in html

    def test_only_end_filters_on_or_before(self, auth_client):
        resp, html = get_profile(auth_client, "?end=2026-12-01")
        assert resp.status_code == 200
        assert "NovBillMarker" in html
        assert "DecOneFoodMarker" in html
        assert "DecTenTransportMarker" not in html
        assert "DecLastFoodMarker" not in html
        assert "₹110.00" in html

    def test_single_day_range_without_expenses_shows_zero_and_empty_states(
            self, auth_client):
        resp, html = get_profile(auth_client, "?start=2026-12-15&end=2026-12-20")
        assert resp.status_code == 200
        assert "₹0.00" in html
        assert "—" in html, "top category should be an em dash when empty"
        assert "No transactions in this period" in html
        assert "No spending in this period" in html
        assert "Marker" not in html

    def test_all_time_empty_state_texts_unchanged_when_no_filter(
            self, flask_app, client):
        uid = db.create_user("Empty", "empty@example.com", "password123")
        login(client, uid)
        resp, html = get_profile(client)
        assert resp.status_code == 200
        assert "in this period" not in html

    def test_filtered_view_inputs_prefilled_with_active_range(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-31")
        assert 'type="date"' in html
        assert 'name="start"' in html and 'name="end"' in html
        assert 'name="start" value="2026-12-01"' in html
        assert 'name="end" value="2026-12-31"' in html

    def test_unfiltered_inputs_are_empty(self, auth_client):
        _, html = get_profile(auth_client)
        assert 'name="start" value=""' in html
        assert 'name="end" value=""' in html

    def test_only_start_caption_says_from(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-10")
        assert "from 10 Dec 2026" in html

    def test_only_end_caption_says_up_to(self, auth_client):
        _, html = get_profile(auth_client, "?end=2026-12-01")
        assert "up to 01 Dec 2026" in html

    def test_error_renders_above_stats_without_caption(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-10&end=2026-12-01")
        assert html.index(ERR_ORDER) < html.index('class="profile-stats"')
        assert "Showing" not in html

    def test_filtered_view_shows_range_caption(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-13")
        assert "Showing" in html
        assert "01 Dec 2026" in html
        assert "13 Dec 2026" in html

    def test_unfiltered_view_has_no_showing_caption(self, auth_client):
        _, html = get_profile(auth_client)
        assert "Showing" not in html

    def test_filter_form_uses_get_and_profile_action(self, auth_client):
        _, html = get_profile(auth_client)
        assert 'method="get"' in html.lower()
        assert 'action="/profile"' in html
        assert "Apply" in html

    def test_category_percentages_sum_to_100_under_filter(self, user_id):
        breakdown = db.get_category_breakdown(
            user_id, start_date="2026-12-01", end_date="2026-12-31")
        assert {c["name"] for c in breakdown} == {"Food", "Transport"}
        assert sum(c["pct"] for c in breakdown) == 100

    def test_category_breakdown_under_filter_excludes_out_of_range(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-31")
        # Bills only has an expense on 30 Nov, so it must not appear.
        assert "Bills" not in html

    def test_top_category_follows_filter(self, user_id):
        all_time = db.get_summary_stats(user_id)
        assert all_time["top_category"] == "Bills"
        dec = db.get_summary_stats(
            user_id, start_date="2026-12-01", end_date="2026-12-31")
        assert dec["top_category"] == "Food"
        assert dec["total_spent"] == 60.0
        assert dec["transaction_count"] == 3


# --------------------------------------------------------------------------- #
# Data scoping per user                                                       #
# --------------------------------------------------------------------------- #

class TestUserScoping:
    @pytest.mark.parametrize("query", [
        "",
        "?start=2026-12-01&end=2026-12-31",
        "?start=2026-12-05&end=2026-12-05",
        "?start=2026-01-01",
        "?end=2026-12-31",
    ])
    def test_other_users_expenses_never_appear(self, auth_client, query):
        resp, html = get_profile(auth_client, query)
        assert resp.status_code == 200
        assert "OtherUserSecretMarker" not in html
        assert "999" not in html

    def test_other_user_sees_only_their_own_data_in_range(
            self, client, user_id, other_user_id):
        login(client, other_user_id, "Bob")
        _, html = get_profile(client, "?start=2026-12-01&end=2026-12-31")
        assert "OtherUserSecretMarker" in html
        assert "₹999.00" in html
        assert "DecOneFoodMarker" not in html

    def test_db_helpers_scope_to_user_with_range(self, user_id, other_user_id):
        stats = db.get_summary_stats(
            user_id, start_date="2026-12-05", end_date="2026-12-05")
        assert stats["transaction_count"] == 0
        assert stats["total_spent"] == 0
        assert stats["top_category"] is None
        assert db.get_recent_transactions(
            user_id, start_date="2026-12-05", end_date="2026-12-05") == []
        assert db.get_category_breakdown(
            user_id, start_date="2026-12-05", end_date="2026-12-05") == []


# --------------------------------------------------------------------------- #
# Validation errors                                                           #
# --------------------------------------------------------------------------- #

class TestValidation:
    @pytest.mark.parametrize("query", [
        "?start=abc",
        "?end=abc",
        "?start=2026-13-01",
        "?end=2026-02-30",
        "?start=12/01/2026",
        "?start=2026-1-1x",
        "?start=2026-1-1",
        "?end=2026-12-1",
        "?start=abc&end=def",
    ])
    def test_invalid_date_returns_200_with_format_error_and_all_time_data(
            self, auth_client, query):
        resp, html = get_profile(auth_client, query)
        assert resp.status_code == 200
        assert ERR_FORMAT in html
        assert "₹160.00" in html, "invalid bound(s) ignored -> all-time data"

    def test_one_invalid_bound_ignored_other_bound_still_applies(self, auth_client):
        resp, html = get_profile(auth_client, "?start=abc&end=2026-12-01")
        assert resp.status_code == 200
        assert ERR_FORMAT in html
        assert "NovBillMarker" in html
        assert "DecOneFoodMarker" in html
        assert "DecTenTransportMarker" not in html, "valid end bound still applies"

    def test_start_after_end_shows_order_error_and_all_time_data(self, auth_client):
        resp, html = get_profile(auth_client, "?start=2026-12-10&end=2026-12-01")
        assert resp.status_code == 200
        assert ERR_ORDER in html
        assert "₹160.00" in html, "both bounds ignored"
        assert "NovBillMarker" in html
        assert "DecLastFoodMarker" in html

    def test_start_equal_to_end_is_valid(self, auth_client):
        resp, html = get_profile(auth_client, "?start=2026-12-10&end=2026-12-10")
        assert resp.status_code == 200
        assert ERR_ORDER not in html
        assert "DecTenTransportMarker" in html
        assert "₹20.00" in html

    @pytest.mark.parametrize("payload", [
        "'; DROP TABLE expenses; --",
        "2026-12-01' OR '1'='1",
        "<script>alert(1)</script>",
        "a" * 5000,
        "%00",
    ])
    def test_hostile_input_never_causes_500_and_table_survives(
            self, auth_client, user_id, payload):
        resp = auth_client.get("/profile", query_string={"start": payload,
                                                         "end": payload})
        assert resp.status_code == 200
        assert "<script>alert(1)</script>" not in resp.get_data(as_text=True)
        assert db.get_summary_stats(user_id)["transaction_count"] == 4

    def test_valid_filter_applies_after_invalid_one_no_state_leak(self, auth_client):
        auth_client.get("/profile?start=abc")
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-31")
        assert ERR_FORMAT not in html
        assert "₹60.00" in html


# --------------------------------------------------------------------------- #
# Presets                                                                     #
# --------------------------------------------------------------------------- #

class TestPresets:
    def test_preset_links_present(self, auth_client):
        _, html = get_profile(auth_client)
        assert "This month" in html
        assert "Last 30 days" in html
        assert "All time" in html

    def test_preset_links_carry_expected_ranges(self, auth_client):
        today = date.today()
        month_start = today.replace(day=1).isoformat()
        last30 = (today - timedelta(days=29)).isoformat()
        _, html = get_profile(auth_client)
        assert f"start={month_start}&amp;end={today.isoformat()}" in html
        assert f"start={last30}&amp;end={today.isoformat()}" in html

    def test_all_time_preset_active_without_filter(self, auth_client):
        _, html = get_profile(auth_client)
        assert html.count("is-active") == 1
        assert re.search(r'is-active"\s+aria-current="page">All time</a>', html)

    def test_this_month_preset_is_highlighted_when_range_matches(self, auth_client):
        today = date.today()
        qs = f"?start={today.replace(day=1).isoformat()}&end={today.isoformat()}"
        resp, html = get_profile(auth_client, qs)
        assert resp.status_code == 200
        assert html.count("is-active") == 1, "exactly one preset highlighted"
        if today.day != 30:  # on the 30th the two presets coincide; first wins
            assert re.search(
                r'is-active"\s+aria-current="page">This month</a>', html)

    def test_last_30_days_preset_is_highlighted_when_range_matches(self, auth_client):
        today = date.today()
        qs = f"?start={(today - timedelta(days=29)).isoformat()}&end={today.isoformat()}"
        _, html = get_profile(auth_client, qs)
        assert html.count("is-active") == 1

    def test_custom_range_highlights_no_preset(self, auth_client):
        _, html = get_profile(auth_client, "?start=2026-12-01&end=2026-12-10")
        assert "is-active" not in html

    def test_this_month_range_returns_200_and_filters_rows(self, auth_client, user_id):
        today = date.today()
        add_expense(user_id, 5, "Other", today.isoformat(), "TodayMarker")
        qs = f"?start={today.replace(day=1).isoformat()}&end={today.isoformat()}"
        resp, html = get_profile(auth_client, qs)
        assert resp.status_code == 200
        assert "TodayMarker" in html
        assert "NovBillMarker" not in html


# --------------------------------------------------------------------------- #
# DB helper keyword arguments                                                 #
# --------------------------------------------------------------------------- #

class TestDbHelpers:
    def test_helpers_without_range_args_still_work(self, user_id):
        assert db.get_summary_stats(user_id)["transaction_count"] == 4
        assert len(db.get_recent_transactions(user_id)) == 4
        assert sum(c["total"] for c in db.get_category_breakdown(user_id)) == 160

    def test_recent_transactions_filtered_and_newest_first(self, user_id):
        rows = db.get_recent_transactions(
            user_id, start_date="2026-12-01", end_date="2026-12-31")
        assert [r["date"] for r in rows] == ["2026-12-31", "2026-12-10", "2026-12-01"]

    def test_recent_transactions_only_start(self, user_id):
        rows = db.get_recent_transactions(user_id, start_date="2026-12-10")
        assert [r["date"] for r in rows] == ["2026-12-31", "2026-12-10"]

    def test_recent_transactions_only_end(self, user_id):
        rows = db.get_recent_transactions(user_id, end_date="2026-11-30")
        assert [r["date"] for r in rows] == ["2026-11-30"]

    def test_recent_transactions_limit_applies_within_range(self, user_id):
        rows = db.get_recent_transactions(
            user_id, limit=2, start_date="2026-12-01", end_date="2026-12-31")
        assert len(rows) == 2
        assert rows[0]["date"] == "2026-12-31"

    def test_category_breakdown_filtered_totals(self, user_id):
        breakdown = db.get_category_breakdown(
            user_id, start_date="2026-12-01", end_date="2026-12-31")
        by_name = {c["name"]: c for c in breakdown}
        assert by_name["Food"]["total"] == 40
        assert by_name["Transport"]["total"] == 20
        assert by_name["Food"]["pct"] + by_name["Transport"]["pct"] == 100

    def test_summary_stats_empty_range(self, user_id):
        stats = db.get_summary_stats(
            user_id, start_date="2030-01-01", end_date="2030-12-31")
        assert stats == {"total_spent": 0, "transaction_count": 0,
                         "top_category": None}


# --------------------------------------------------------------------------- #
# app.py helpers                                                              #
# --------------------------------------------------------------------------- #

class TestParseDateRange:
    @pytest.mark.parametrize("args, expected", [
        ({}, (None, None, None)),
        ({"start": "2026-12-01"}, ("2026-12-01", None, None)),
        ({"end": " 2026-12-31 "}, (None, "2026-12-31", None)),
        ({"start": "2026-12-01", "end": "2026-12-01"},
         ("2026-12-01", "2026-12-01", None)),
        ({"start": "2026-1-1"}, (None, None, ERR_FORMAT)),
        ({"start": "abc", "end": "2026-12-31"}, (None, "2026-12-31", ERR_FORMAT)),
        ({"start": "2026-12-31", "end": "2026-12-01"}, (None, None, ERR_ORDER)),
    ])
    def test_parse_date_range(self, flask_app, args, expected):
        from app import parse_date_range
        assert parse_date_range(args) == expected


class TestBuildDatePresets:
    def test_presets_for_fixed_today(self, flask_app):
        from app import build_date_presets
        presets = build_date_presets(None, None, today=date(2026, 12, 13))
        assert [p["label"] for p in presets] == [
            "This month", "Last 30 days", "All time"]
        assert presets[0]["params"] == {"start": "2026-12-01", "end": "2026-12-13"}
        assert presets[1]["params"] == {"start": "2026-11-14", "end": "2026-12-13"}
        assert presets[2]["params"] == {}
        assert [p["active"] for p in presets] == [False, False, True]

    def test_overlap_on_the_30th_activates_only_this_month(self, flask_app):
        from app import build_date_presets
        presets = build_date_presets("2026-11-01", "2026-11-30",
                                     today=date(2026, 11, 30))
        assert [p["active"] for p in presets] == [True, False, False]
