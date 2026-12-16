# Spec: Edit Expense

## Overview
Step 8 lets a logged-in user correct an expense they have already recorded.
Today `/expenses/<id>/edit` is a placeholder that returns a plain string and
the profile's recent-transactions table has no way to reach it. This step
turns it into a real form page: the profile table gets an "Edit" link on each
row, which opens the same form used by Add expense (Step 7) pre-filled with
the expense's current amount, category, date and description. On a valid
submit the expense is updated in place and the user is redirected to
`/profile` with an "Expense updated." message, where the summary stats,
recent transactions and category breakdown reflect the change. Invalid input
re-renders the form with an inline error and the user's values kept. A user
can only ever see or change their own expenses — any other id is a 404. This
is the second write path for expenses; delete follows in Step 9.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES` in `database/db.py`)
- Step 3: Login / Logout (`session["user_id"]`, `@login_required`)
- Step 5: Backend routes for profile page (`get_recent_transactions()` returns `id`)
- Step 6: Date filter (`_parse_iso_date()`)
- Step 7: Add expense (`validate_expense()`, `_render_expense_form()`,
  `add_expense.html`, `expenses.css`, CSRF helpers, `_flash_messages.html`,
  `login_as()` test helper)

## Routes
- `GET /expenses/<int:expense_id>/edit` — render the expense form pre-filled
  with the expense's current values (amount shown with 2 decimals, e.g.
  `45.50`) — logged-in
- `POST /expenses/<int:expense_id>/edit` — check the CSRF token
  (`abort(400)` on failure); validate with the existing `validate_expense()`;
  on success update the expense, flash "Expense updated." and redirect to
  `url_for('profile')`; on failure re-render the form with status 400, an
  inline error and the submitted values — logged-in

Both replace the existing placeholder `edit_expense(id)` route. The endpoint
name stays `edit_expense`; the URL variable is renamed `expense_id` (it no
longer shadows the `id` builtin). Logged-out visitors are redirected to
`/login` by `@login_required`.

Ownership: the expense is looked up by `(expense_id, session["user_id"])`.
If no row matches — the id does not exist **or** belongs to another user —
both GET and POST `abort(404)`, so the response never reveals whether another
user's expense exists. A POST for someone else's expense never changes it.

Validation is identical to Step 7 (same rules, order and error messages),
including "Date cannot be in the future." Clearing the description stores
`NULL`.

## Database changes
No schema changes.

Add two helpers to `database/db.py`, both scoped to the owner:
- `get_expense(expense_id, user_id)` — returns the row (`id`, `amount`,
  `category`, `date`, `description`) as a plain dict, or `None` when no
  expense with that id belongs to `user_id`
- `update_expense(expense_id, user_id, amount, category, expense_date,
  description=None)` — a single parameterised
  `UPDATE expenses SET ... WHERE id = ? AND user_id = ?` inside a
  transaction; returns `True` if a row was updated, `False` otherwise
  (`cursor.rowcount == 1`). `user_id` and `created_at` are never changed.

## Templates
- **Create:**
  - `templates/edit_expense.html` — extends `base.html`; loads
    `css/expenses.css`; card heading "Edit expense"; inline error area; form
    `method="post"` with `action="{{ url_for('edit_expense', expense_id=expense_id) }}"`,
    the hidden `csrf_token` field, the shared fields partial, and actions
    "Cancel" (`url_for('profile')`, `.btn-ghost`) and "Save changes"
    (`.btn-primary`)
  - `templates/_expense_fields.html` — the Amount / Category / Date /
    Description form groups moved out of `add_expense.html` unchanged, so add
    and edit render identical fields
- **Modify:**
  - `templates/add_expense.html` — replace the four inline form groups with
    `{% include "_expense_fields.html" %}`; no visible change
  - `templates/profile.html` — add a last column to the recent-transactions
    table (header visually hidden as "Actions") with an "Edit" link per row to
    `url_for('edit_expense', expense_id=tx.id)` whose accessible label
    names the expense (e.g. `aria-label="Edit Groceries"`, falling back to the
    category when there is no description); bump the empty-state
    `colspan` from 4 to 5

## Files to change
- `app.py` — replace the placeholder `edit_expense(id)` with a `GET/POST`
  route protected by `@login_required`; import `get_expense` and
  `update_expense`; add an `EXPENSE_UPDATED_MESSAGE = "Expense updated."`
  constant; let `_render_expense_form()` take the template name (or the
  heading / action) so add and edit share it instead of duplicating context
- `database/db.py` — add `get_expense()` and `update_expense()`
- `templates/add_expense.html` — use the shared fields partial
- `templates/profile.html` — per-row Edit link and the extra column
- `static/css/profile.css` — style the actions column / Edit link
- `static/css/expenses.css` — only if the edit page needs anything the add
  page doesn't
- `CLAUDE.md` — mark `GET/POST /expenses/<id>/edit` as implemented (Step 8)
  in the routes table and add `get_expense()` / `update_expense()` to the
  `database/db.py` helper note

## Files to create
- `templates/edit_expense.html` — the edit-expense form page
- `templates/_expense_fields.html` — shared form fields for add and edit
- `tests/test_edit_expense.py` — tests for `get_expense()`,
  `update_expense()` and the route (reuse `login_as()` from
  `tests/test_add_expense.py`, moving it to `tests/conftest.py` if needed)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — every value goes in as a `?` parameter
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html` (the `_expense_fields.html` partial is
  included, not rendered on its own)
- No inline `<style>` tags or `style=""` attributes
- Every internal link and form action uses `url_for()`
- DB logic stays in `database/db.py`; the route only looks up → validates →
  updates → redirects (or re-renders)
- Every expense read and write is scoped by `user_id` taken from
  `session["user_id"]` — never from the form or URL
- Not found and not owned both return 404 via `abort(404)` — never 403, never
  a raw string
- Reuse `validate_expense()` — do not write a second set of rules
- POST must carry a valid CSRF token (`csrf_token_is_valid()`), else
  `abort(400)` — checked before any lookup or write
- HTML `required` / `min` / `max` attributes are a convenience only
- Invalid input never causes a 500 and never modifies the row
- Use POST → redirect → GET after a successful save
- No JavaScript required; any added must be vanilla in `static/js/main.js`
- Do not implement the delete stub (Step 9)

## Definition of done
- [ ] Logged out, visiting `/expenses/1/edit` redirects to `/login`
- [ ] Logged in as demo@spendly.com / demo123, each row in recent
      transactions on `/profile` has an "Edit" link
- [ ] Clicking Edit on "Groceries" opens `/expenses/<id>/edit` with Amount
      `45.50`, Category "Food", its date and Description "Groceries"
      pre-filled, plus Cancel and Save changes
- [ ] Changing the amount to `55.50` and saving redirects to `/profile`,
      shows "Expense updated." and the row shows ₹55.50
- [ ] After that save, total spent rises from ₹346.24 to ₹356.24 and the
      transaction count stays at 8; the category breakdown reflects it
- [ ] Changing the category to "Shopping" moves the amount between
      categories in the breakdown
- [ ] Clearing the description and saving shows "—" for that row
- [ ] Amount `0`, `-5`, `abc`, `12.345` or empty, category "Crypto", date
      `2026-13-01` or a future date each re-render the form with status 400
      and the matching error, and the stored expense is unchanged
- [ ] `/expenses/999999/edit` returns 404 (GET and POST)
- [ ] Signed in as a second user, GET and POST to a demo user's expense id
      return 404 and the demo expense is unchanged
- [ ] A POST without a valid CSRF token returns 400 and changes nothing
- [ ] Cancel returns to `/profile` without changing anything
- [ ] `/expenses/add` still looks and works exactly as before
- [ ] `pytest` passes, including the new `tests/test_edit_expense.py`
