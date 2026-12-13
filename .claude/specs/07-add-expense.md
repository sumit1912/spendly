# Spec: Add Expense

## Overview
Step 7 lets a logged-in user record a new expense. Today the only expenses in
the app are the seeded demo rows, and `/expenses/add` is a placeholder that
returns a plain string. This step turns it into a real form page: the user
enters an amount, picks a category, chooses a date (defaulting to today) and
optionally adds a short description. On a valid submit the expense is saved
for the signed-in user and they are redirected to `/profile`, where a success
message appears and the new expense immediately shows up in the summary
stats, recent transactions and category breakdown built in Steps 5–6. Invalid
input re-renders the form with an inline error and the user's values kept.
This is the first write path for expenses and comes before edit (Step 8) and
delete (Step 9), which will reuse the same form styles and validation.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES` list in `database/db.py`)
- Step 3: Login / Logout (`session["user_id"]`, `@login_required`)
- Step 4: Profile page UI (`templates/profile.html`, `static/css/profile.css`)
- Step 5: Backend routes for profile page (profile reads expenses from the DB)
- Step 6: Date filter (`_parse_iso_date()` helper in `app.py` for date validation)

## Routes
- `GET /expenses/add` — render the empty add-expense form (date pre-filled
  with today, category placeholder selected) — logged-in
- `POST /expenses/add` — validate input; on success insert the expense,
  flash "Expense added." and redirect to `url_for('profile')`; on failure
  re-render the form with status 400, an inline error and the submitted
  values — logged-in

Both replace the existing placeholder `add_expense()` route (same endpoint
name, so existing `url_for('add_expense')` references keep working). Logged-out
visitors are redirected to `/login` by `@login_required`.

Validation (first failing rule wins, checked server-side in this order):
- `amount` — required; a number greater than 0 and at most 10,00,000
  (1,000,000); at most 2 decimal places; stored rounded to 2 decimals.
  Errors: "Please enter an amount.", "Amount must be a positive number.",
  "Amount must be at most ₹10,00,000.", "Amount can have at most 2 decimal places."
- `category` — required; must be one of `CATEGORIES` from `database/db.py`.
  Error: "Please choose a valid category."
- `date` — required; a valid calendar date in exact `YYYY-MM-DD` form (reuse
  `_parse_iso_date()`), not later than today.
  Errors: "Please enter a date as YYYY-MM-DD.", "Date cannot be in the future."
- `description` — optional; stripped; at most 200 characters; empty is
  stored as `NULL`. Error: "Description must be 200 characters or fewer."

## Database changes
No schema changes. The existing `expenses` table already has every column
needed (`user_id`, `amount`, `category`, `date`, `description`, `created_at`),
with `user_id` referencing `users(id)` and foreign keys enabled by `get_db()`.

Add one helper to `database/db.py`:
- `create_expense(user_id, amount, category, expense_date, description=None)`
  — inserts one row with a parameterised `INSERT` inside a transaction and
  returns the new expense id.

## Templates
- **Create:** `templates/add_expense.html` — extends `base.html`; loads
  `css/expenses.css` via `{% block head %}`; a card with the heading
  "Add expense", an inline error area, and a `method="post"` form
  (`action="{{ url_for('add_expense') }}"`) containing:
  - Amount: `<input type="number" name="amount" step="0.01" min="0.01" required>`
    with a ₹ prefix
  - Category: `<select name="category" required>` built from the
    `categories` list passed by the route, with a disabled "Choose a
    category" placeholder; the submitted value stays selected after an error
  - Date: `<input type="date" name="date" max="<today>" required>`, default today
  - Description: `<input type="text" name="description" maxlength="200">`,
    labelled optional
  - "Save expense" submit button (`.btn-primary`) and a "Cancel" link back to
    `url_for('profile')` (`.btn-ghost`)
- **Modify:** `templates/profile.html`
  - Add an "Add expense" button linking to `url_for('add_expense')` near the
    recent transactions heading (and in the empty state)
  - Render flashed messages (same pattern as `login.html`) so "Expense added."
    appears at the top of the page after redirect

## Files to change
- `app.py` — replace the placeholder `add_expense()` with a
  `GET/POST` route protected by `@login_required`; add a
  `validate_expense(form)` helper in the Helpers section that returns
  `(clean_values, error)`; import `CATEGORIES` and `create_expense` from
  `database.db`; add an `EXPENSE_ADDED_MESSAGE` constant
- `database/db.py` — add `create_expense()`
- `templates/profile.html` — "Add expense" button and flash messages
- `static/css/profile.css` — styles for the button placement and flash message
  (only if `style.css` has no reusable flash style)
- `CLAUDE.md` — mark `GET/POST /expenses/add` as implemented (Step 7) in the
  routes table and add `create_expense()` to the `database/db.py` helper note

## Files to create
- `templates/add_expense.html` — the add-expense form page
- `static/css/expenses.css` — form/card styles for the expense pages
  (reused by edit in Step 8)
- `tests/test_add_expense.py` — tests for `create_expense()`, validation and
  the route

## New dependencies
No new dependencies. Use `decimal.Decimal` from the standard library to
check the amount and its decimal places, and `datetime.date` for the
"not in the future" check.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — every value goes in as a `?` parameter
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline `<style>` tags or `style=""` attributes; page styles go in
  `expenses.css`
- Every internal link and form action uses `url_for()`
- DB logic stays in `database/db.py`; validation lives in an `app.py` helper,
  so the route only validates → saves → redirects (or re-renders)
- `user_id` always comes from `session["user_id"]` — never from the form
- Category must be validated against `CATEGORIES` on the server; the
  `<select>` is not trusted
- HTML `required` / `min` / `max` attributes are a convenience only — all
  rules are enforced server-side
- Invalid input never causes a 500 and never inserts a row
- Use POST → redirect → GET after a successful save so refreshing the
  profile page does not resubmit the form
- No JavaScript is required; if any is added it must be vanilla and live in
  `static/js/main.js`
- Do not implement the edit (Step 8) or delete (Step 9) stubs

## Definition of done
- [ ] Logged out, visiting `/expenses/add` redirects to `/login`
- [ ] Logged in as demo@spendly.com / demo123, `/expenses/add` shows the
      form with Amount, Category (all 7 categories), Date (today) and
      Description fields, plus Save and Cancel
- [ ] The profile page shows an "Add expense" button that opens the form
- [ ] Submitting amount 150.50, category "Food", today's date and
      description "Lunch" redirects to `/profile`, shows "Expense added." and
      the expense appears at the top of recent transactions
- [ ] After that save, total spent rises from ₹346.24 to ₹496.74 and the
      transaction count from 8 to 9; the category breakdown reflects it
- [ ] Leaving description empty saves the expense without error
- [ ] Amount `0`, `-5`, `abc`, `12.345` or empty re-renders the form with
      status 400, the matching error and the other fields still filled in
- [ ] A tampered category (e.g. "Crypto") is rejected with
      "Please choose a valid category."
- [ ] A date of `2026-13-01` or a date after today is rejected with the
      matching error
- [ ] No row is inserted for any rejected submission
- [ ] The new expense belongs only to the signed-in user — another user's
      profile is unchanged
- [ ] Refreshing `/profile` after saving does not create a duplicate expense
- [ ] `pytest` passes, including the new `tests/test_add_expense.py`
