import hmac
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    get_category_breakdown,
    get_expense,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
)

app = Flask(__name__)
# Set SECRET_KEY in production. Without it a random key is generated per
# process: sessions can't be forged, but everyone is signed out on restart.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
# HttpOnly is already Flask's default for the session cookie.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DUPLICATE_EMAIL_ERROR = "An account with this email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."
EMPTY_LOGIN_ERROR = "Please enter your email and password."
SIGNED_OUT_MESSAGE = "You have been signed out."
DATE_FORMAT_ERROR = "Please enter dates as YYYY-MM-DD."
DATE_ORDER_ERROR = "Start date must be on or before end date."

# Expense validation (Step 7)
EXPENSE_ADDED_MESSAGE = "Expense added."
EXPENSE_UPDATED_MESSAGE = "Expense updated."
MAX_EXPENSE_AMOUNT = Decimal("1000000")
MAX_DESCRIPTION_LENGTH = 200
AMOUNT_EMPTY_ERROR = "Please enter an amount."
AMOUNT_INVALID_ERROR = "Amount must be a positive number."
AMOUNT_TOO_LARGE_ERROR = "Amount must be at most ₹10,00,000."
AMOUNT_DECIMALS_ERROR = "Amount can have at most 2 decimal places."
CATEGORY_ERROR = "Please choose a valid category."
EXPENSE_DATE_ERROR = "Please enter a date as YYYY-MM-DD."
FUTURE_DATE_ERROR = "Date cannot be in the future."
DESCRIPTION_LENGTH_ERROR = "Description must be 200 characters or fewer."

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def is_valid_email(email):
    if email.count("@") != 1:
        return False
    local, domain = email.split("@")
    return (
        bool(local)
        and "." in domain
        and not domain.startswith(".")
        and not domain.endswith(".")
    )


def validate_registration(name, email, password):
    """Return the first validation error message, or None if input is valid."""
    if not name:
        return "Please enter your name."
    if len(name) > 100:
        return "Name must be 100 characters or fewer."
    if not email:
        return "Please enter your email address."
    if not is_valid_email(email):
        return "Please enter a valid email address."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    return None


def _parse_iso_date(value):
    """Parse a 'YYYY-MM-DD' string; return (iso_string_or_None, ok).

    An empty value is (None, True). The result is re-serialised with
    isoformat() so it is always zero-padded and compares correctly as text.
    """
    value = (value or "").strip()
    if not value:
        return None, True
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None, False
    # strptime accepts unpadded input like '2026-1-1'; require the exact form.
    if parsed != value:
        return None, False
    return parsed, True


def _parse_amount(raw):
    """Validate an amount string; return (float_or_None, error_or_None)."""
    raw = (raw or "").strip()
    if not raw:
        return None, AMOUNT_EMPTY_ERROR
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        return None, AMOUNT_INVALID_ERROR
    # is_finite() rejects NaN / Infinity before comparisons or exponent checks.
    if not amount.is_finite() or amount <= 0:
        return None, AMOUNT_INVALID_ERROR
    if amount > MAX_EXPENSE_AMOUNT:
        return None, AMOUNT_TOO_LARGE_ERROR
    if amount.as_tuple().exponent < -2:
        return None, AMOUNT_DECIMALS_ERROR
    # Stored as float to match the expenses.amount REAL column; the Decimal
    # checks above guarantee at most 2 decimal places.
    return float(amount.quantize(Decimal("0.01"))), None


def validate_expense(form, today=None):
    """Validate the add-expense form; return (clean_values, error).

    clean_values matches create_expense()'s keyword arguments. Rules are
    checked in order and the first failure is returned (clean_values None).
    """
    today = today or date.today()

    amount, error = _parse_amount(form.get("amount"))
    if error:
        return None, error

    category = form.get("category", "")
    if category not in CATEGORIES:
        return None, CATEGORY_ERROR

    expense_date, ok = _parse_iso_date(form.get("date"))
    # _parse_iso_date treats empty input as valid (None, True); a date is
    # required here, so both a bad format and a missing value are errors.
    if not ok or expense_date is None:
        return None, EXPENSE_DATE_ERROR
    if expense_date > today.isoformat():
        return None, FUTURE_DATE_ERROR

    description = (form.get("description") or "").strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return None, DESCRIPTION_LENGTH_ERROR

    return {
        "amount": amount,
        "category": category,
        "expense_date": expense_date,
        "description": description or None,
    }, None


def parse_date_range(args):
    """Read optional 'start' / 'end' query args; return (start, end, error).

    An invalid bound is dropped with DATE_FORMAT_ERROR. If start is after end
    both bounds are dropped with DATE_ORDER_ERROR, so the page shows all time.
    """
    start, start_ok = _parse_iso_date(args.get("start", ""))
    end, end_ok = _parse_iso_date(args.get("end", ""))
    if not (start_ok and end_ok):
        return start, end, DATE_FORMAT_ERROR
    if start is not None and end is not None and start > end:
        return None, None, DATE_ORDER_ERROR
    return start, end, None


def build_date_presets(start, end, today=None):
    """Return the quick-range links for the profile filter.

    Each item is {"label", "params", "active"}; params feed url_for().
    At most one preset is active: on the 30th "This month" and "Last 30 days"
    cover the same range, and the first match wins.
    """
    today = today or date.today()
    presets = [
        ("This month", {"start": today.replace(day=1).isoformat(),
                        "end": today.isoformat()}),
        ("Last 30 days", {"start": (today - timedelta(days=29)).isoformat(),
                          "end": today.isoformat()}),
        ("All time", {}),
    ]
    items, matched = [], False
    for label, params in presets:
        active = (not matched and
                  (params.get("start"), params.get("end")) == (start, end))
        matched = matched or active
        items.append({"label": label, "params": params, "active": active})
    return items


def get_csrf_token():
    """Return this session's CSRF token, creating it on first use."""
    token = session.get("csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


# Templates add the token to POST forms: {{ csrf_token() }}
app.jinja_env.globals["csrf_token"] = get_csrf_token


def csrf_token_is_valid():
    """True if the request carries this session's CSRF token.

    Accepts a 'csrf_token' form field or an 'X-CSRF-Token' header.
    """
    expected = session.get("csrf_token")
    supplied = (request.form.get("csrf_token")
                or request.headers.get("X-CSRF-Token", ""))
    return bool(expected) and hmac.compare_digest(supplied, expected)


def login_required(view):
    """Redirect to the login page when no user is signed in."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.template_filter("inr")
def format_inr(amount):
    """Format a number as rupees, e.g. 1234.5 -> '₹1,234.50'; None -> '₹0.00'."""
    return "₹{:,.2f}".format(amount or 0)


@app.template_filter("datefmt")
def format_date(value, fmt="%d %b %Y"):
    """Format 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'; return input if unparseable."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime(fmt)
    except ValueError:
        return value


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        if session.get("user_id") is not None:
            return redirect(url_for("profile"))
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error is None and get_user_by_email(email) is not None:
        error = DUPLICATE_EMAIL_ERROR

    if error is None:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = DUPLICATE_EMAIL_ERROR

    if error is not None:
        return render_template(
            "register.html", error=error, name=name, email=email
        ), 400

    flash("Account created — please sign in", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if session.get("user_id") is not None:
            return redirect(url_for("profile"))
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        return render_template(
            "login.html", error=EMPTY_LOGIN_ERROR, email=email
        ), 401

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        return render_template(
            "login.html", error=INVALID_LOGIN_ERROR, email=email
        ), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    # Flash after clear(): clear() would also wipe pending flash messages.
    flash(SIGNED_OUT_MESSAGE, "success")
    return redirect(url_for("login"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/profile")
@login_required
def profile():
    user_id = session["user_id"]
    user = get_user_by_id(user_id)
    if user is None:
        # Stale session: the account no longer exists.
        session.clear()
        return redirect(url_for("login"))

    start, end, date_error = parse_date_range(request.args)
    date_range = {"start_date": start, "end_date": end}
    return render_template(
        "profile.html",
        user=user,
        stats=get_summary_stats(user_id, **date_range),
        transactions=get_recent_transactions(user_id, **date_range),
        categories=get_category_breakdown(user_id, **date_range),
        start=start,
        end=end,
        date_error=date_error,
        presets=build_date_presets(start, end),
    )


@app.route("/analytics")
@login_required
def analytics():
    return render_template("analytics.html")


def _render_expense_form(values, error=None, template="add_expense.html",
                         **context):
    """Render an expense form page (add or edit) with its shared context."""
    return render_template(
        template,
        categories=CATEGORIES,
        today=date.today().isoformat(),
        max_amount=MAX_EXPENSE_AMOUNT,
        max_description=MAX_DESCRIPTION_LENGTH,
        values=values,
        error=error,
        **context,
    )


def _expense_form_values(expense):
    """Turn a stored expense into form values (amount shown as e.g. '45.50')."""
    return {
        "amount": f"{expense['amount']:.2f}",
        "category": expense["category"],
        "date": expense["date"],
        "description": expense["description"] or "",
    }


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "GET":
        return _render_expense_form({"date": date.today().isoformat()})

    if not csrf_token_is_valid():
        abort(400)

    clean, error = validate_expense(request.form)
    if error is not None:
        return _render_expense_form(request.form, error), 400

    try:
        create_expense(session["user_id"], **clean)
    except sqlite3.IntegrityError:
        # Stale session: the account no longer exists.
        session.clear()
        return redirect(url_for("login"))

    flash(EXPENSE_ADDED_MESSAGE, "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    if request.method == "POST" and not csrf_token_is_valid():
        abort(400)

    user_id = session["user_id"]
    # Missing and not-owned look the same, so other users' ids aren't revealed.
    expense = get_expense(expense_id, user_id)
    if expense is None:
        abort(404)

    form_context = {"template": "edit_expense.html", "expense_id": expense_id}
    if request.method == "GET":
        return _render_expense_form(_expense_form_values(expense),
                                    **form_context)

    clean, error = validate_expense(request.form)
    if error is not None:
        return _render_expense_form(request.form, error, **form_context), 400

    if not update_expense(expense_id, user_id, **clean):
        abort(404)  # Removed between the lookup and the update.

    flash(EXPENSE_UPDATED_MESSAGE, "success")
    return redirect(url_for("profile"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #



@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


@app.errorhandler(500)
def internal_error(error):
    return render_template("error.html"), 500


if __name__ == "__main__":
    # The Werkzeug debugger exposes a console; enable it only on request.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5001)
