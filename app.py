import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)
# DEV ONLY fallback — set the SECRET_KEY environment variable in production.
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
# HttpOnly is already Flask's default for the session cookie.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DUPLICATE_EMAIL_ERROR = "An account with this email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."
EMPTY_LOGIN_ERROR = "Please enter your email and password."
SIGNED_OUT_MESSAGE = "You have been signed out."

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
    """Format a number as rupees, e.g. 1234.5 -> '₹1,234.50'."""
    return "₹{:,.2f}".format(amount)


@app.template_filter("datefmt")
def format_date(value, fmt="%d %b %Y"):
    """Format 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'; return input if unparseable."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime(fmt)
    except ValueError:
        return value


# ------------------------------------------------------------------ #
# Static profile data — Step 4 placeholder, replaced by DB in Step 5  #
# ------------------------------------------------------------------ #

PROFILE_STATS = {
    "total_spent": 6992.50,
    "transaction_count": 8,
    "top_category": "Bills",
}

PROFILE_TRANSACTIONS = [
    {"date": "2026-12-13", "description": "Dinner out", "category": "Food", "amount": 275.50},
    {"date": "2026-12-11", "description": "Gift", "category": "Other", "amount": 300.00},
    {"date": "2026-12-09", "description": "Clothes", "category": "Shopping", "amount": 1899.00},
    {"date": "2026-12-07", "description": "Movie tickets", "category": "Entertainment", "amount": 599.00},
    {"date": "2026-12-06", "description": "Pharmacy", "category": "Health", "amount": 850.00},
    {"date": "2026-12-04", "description": "Electricity bill", "category": "Bills", "amount": 2499.00},
    {"date": "2026-12-02", "description": "Auto fare", "category": "Transport", "amount": 120.00},
    {"date": "2026-12-01", "description": "Groceries", "category": "Food", "amount": 450.00},
]

PROFILE_CATEGORIES = [
    {"name": "Bills", "total": 2499.00, "pct": 36},
    {"name": "Shopping", "total": 1899.00, "pct": 27},
    {"name": "Health", "total": 850.00, "pct": 12},
    {"name": "Food", "total": 725.50, "pct": 10},
    {"name": "Entertainment", "total": 599.00, "pct": 9},
    {"name": "Other", "total": 300.00, "pct": 4},
    {"name": "Transport", "total": 120.00, "pct": 2},
]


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
    user = get_user_by_id(session["user_id"])
    if user is None:
        # Stale session: the account no longer exists.
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "profile.html",
        user=user,
        stats=PROFILE_STATS,
        transactions=PROFILE_TRANSACTIONS,
        categories=PROFILE_CATEGORIES,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
