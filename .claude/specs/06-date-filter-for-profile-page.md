# Spec: Date Filter for Profile Page

## Overview
Step 6 lets a logged-in user narrow the profile page to a date range. Right now
`/profile` always shows all-time numbers: total spent, transaction count, top
category, recent transactions and the category breakdown. This step adds a
small filter bar above the summary stats with a "From" date, a "To" date and
quick presets (This month, Last 30 days, All time). The chosen range travels
as query-string parameters (`?start=YYYY-MM-DD&end=YYYY-MM-DD`), so a filtered
view can be bookmarked or refreshed. All three data sections then reflect only
expenses whose `date` falls inside the range. This builds on the live queries
from Step 5 and comes before the add/edit/delete expense steps (7–9), so users
can already explore the seeded data by period.

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]`, `@login_required`)
- Step 4: Profile page UI (`templates/profile.html`, `static/css/profile.css`)
- Step 5: Backend routes for profile page (`get_summary_stats`,
  `get_recent_transactions`, `get_category_breakdown` in `database/db.py`)

## Routes
No new routes. The existing route is extended:
- `GET /profile` — now accepts optional query parameters `start` and `end`
  (`YYYY-MM-DD`) — logged-in

Behaviour of the parameters:
- Neither given → all-time view (exactly today's Step 5 behaviour).
- Only `start` → expenses on or after `start`.
- Only `end` → expenses on or before `end`.
- Both → expenses where `start <= date <= end` (both ends inclusive).
- Empty string is treated the same as "not given".
- A value that is not a valid calendar date in `YYYY-MM-DD` form (e.g.
  `2026-13-01`, `abc`) → that bound is ignored, the page still returns 200 and
  shows an inline error: "Please enter dates as YYYY-MM-DD."
- `start` later than `end` → both bounds are ignored, the page returns 200 and
  shows an inline error: "Start date must be on or before end date."

## Database changes
No database changes. `expenses.date` already stores ISO `YYYY-MM-DD` text, so
string comparison in SQL (`date >= ?`, `date <= ?`) orders correctly.

The existing helpers in `database/db.py` gain optional keyword arguments
`start_date=None, end_date=None` (both ISO strings or `None`):
- `get_summary_stats(user_id, start_date=None, end_date=None)`
- `get_recent_transactions(user_id, limit=10, start_date=None, end_date=None)`
- `get_category_breakdown(user_id, start_date=None, end_date=None)`

When a bound is `None` its condition is left out. Build the `WHERE` clause from
fixed SQL fragments plus a parameter list — never format a value into SQL.
Existing callers that pass only `user_id` must keep working unchanged.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter form (`method="get"`, `action="{{ url_for('profile') }}"`)
    between the user card and the summary stats, with two
    `<input type="date">` fields named `start` and `end`, pre-filled with the
    active range, and an "Apply" submit button.
  - Add preset links built with `url_for('profile', start=..., end=...)`:
    "This month" (1st of current month → today), "Last 30 days"
    (today − 29 days → today) and "All time" (`url_for('profile')`, no params).
    Mark the preset matching the active range with an `is-active` class.
  - Show the inline error message (if any) above the stats.
  - When a range is active, show a caption such as
    "Showing 01 Dec 2026 – 13 Dec 2026" using the `datefmt` filter.
  - Change the empty-state texts to "No transactions in this period" /
    "No spending in this period" when a range is active (keep the current
    texts for the all-time view).

## Files to change
- `app.py` — read and validate `start` / `end` in `profile()`; compute preset
  ranges; pass the range, presets and any error to the template. Put date
  parsing/validation in a small helper function (e.g. `parse_date_range()`)
  in the Helpers section so the route stays a fetch-and-render function.
- `database/db.py` — add the optional date-range arguments to the three
  profile query helpers.
- `templates/profile.html` — filter form, presets, caption, error,
  range-aware empty states.
- `static/css/profile.css` — styles for the filter bar, preset links (and
  their active state) and the error message.
- `CLAUDE.md` — update the `/profile` row of the routes table and the
  `database/db.py` helper note to mention the date filter.

## Files to create
- `tests/test_date_filter.py` — tests for the filtered helpers and the route.

## New dependencies
No new dependencies. Use `datetime.date.fromisoformat()` /
`datetime.strptime()` from the standard library for validation.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — the date bounds are always `?` parameters
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline `<style>` tags or `style=""` attributes; styles go in `profile.css`
- Every internal link and form action uses `url_for()`
- No JavaScript is required — the form submits with a plain GET; if any JS is
  added it must be vanilla and live in `static/js/main.js`
- DB logic stays in `database/db.py`; validation helper lives in `app.py`
- All three sections (stats, transactions, categories) must use the same
  range — never mix filtered and unfiltered data on one page
- Category percentages for a filtered range must still sum to 100
- Every query stays scoped to `session["user_id"]`
- Invalid input never causes a 500; the page always renders

## Definition of done
- [ ] Visiting `/profile` with no query string as the demo user
      (demo@spendly.com / demo123) still shows ₹346.24, 8 transactions and
      7 categories
- [ ] The filter bar appears above the summary stats with From / To date
      inputs, an Apply button and "This month", "Last 30 days", "All time"
      presets
- [ ] Choosing a From and To date and clicking Apply reloads
      `/profile?start=...&end=...` and the inputs keep the chosen dates
- [ ] With a range set, total spent, transaction count, top category, the
      transaction list and the category breakdown include only expenses dated
      inside the range (both ends inclusive)
- [ ] Category percentages under a filter still add up to 100
- [ ] A range containing no expenses shows ₹0.00, 0 transactions, "—" as top
      category and the "in this period" empty states — no errors
- [ ] "All time" returns to the unfiltered view; the active preset is
      visibly highlighted
- [ ] `/profile?start=abc` and `/profile?start=2026-12-10&end=2026-12-01`
      return 200 with the matching inline error and show all-time data
- [ ] Another user's expenses never appear, whatever range is chosen
- [ ] Logged out, `/profile?start=2026-12-01` redirects to `/login`
- [ ] `pytest` passes, including the new `tests/test_date_filter.py`
