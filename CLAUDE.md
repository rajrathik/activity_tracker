# Activity tracker — working rules for Claude

Private family app for tracking activities: trips, appointments, meetings, birthdays and other plans.
FastAPI + PostgreSQL backend, plain HTML/CSS/JS frontend served by the same app.

**Read instead of guessing:** [README.md](README.md) (run, test) · [Architecture.md](Architecture.md)
(hosting, env vars, tables, API access) · [CHANGELOG.md](CHANGELOG.md) (history: add an entry per notable change).

Follow existing patterns. Ask before introducing a new approach, library or style.

## Safety
- **Shared Railway database** (also used by other apps; see `C:\pythonprojects\shared-pg`).
  This app has two schemas, each with its own login of the same name: `at_dev` (local) and `at_prod`
  (Railway only). Never touch other schemas, never use the `postgres` admin login in the app, and never
  run writes or destructive SQL on `at_prod` without the user's go-ahead.
- **This is personal family data.** Don't log it, put it in URLs, or send it to outside services.
- Pushing to `main` deploys (once hosting is set up). Don't push without the user's go-ahead.
- Secrets only in `backend/.env` (git-ignored) and Railway variables. Never commit them.
- **Ask before:** adding a dependency, changing an existing table's columns, deleting files,
  creating GitHub/Railway/Auth0/DNS resources.

## Tech stack is fixed
- Frontend: plain HTML + CSS + JS. No frameworks, jQuery, TypeScript, npm or build step.
- No external scripts or styles except the Auth0 SPA SDK from `cdn.auth0.com` (when sign-in is added).
  No trackers or analytics.
- Backend: FastAPI + SQLAlchemy + slowapi + PostgreSQL. No migration tool, task queue, cache or second database.
- New packages go in `requirements.txt` with a pinned version, only after asking.

## Data model
- Every activity is a row in `activities` with a `type` (travel, work, health, family, social, home,
  exercise, reading, other). Shared fields (status, dates, visibility, people) live there. Its dated
  lines (a flight, a stay, a doctor visit, a meeting) are `itinerary_items`, for every type. The
  activity's dates and people come from its lines. Don't add type-specific columns to `activities`;
  a type that needs more gets its own small table. Adding a type changes a CHECK constraint, so it
  needs a migration the user runs.
- Visibility: `family` by default; `private` is seen only by its owner. Every query that lists
  activities must apply this filter on the server.
- Birthdays and anniversaries are rows in `occasions` (month, day, optional year), not activities:
  they repeat every year and the page works out the next date. Read them through `visible_occasions`.
- New tables are created on startup by `init_db()`. Changing existing columns needs a migration the user runs.

## Sign-in and private data (the guard tests enforce these; never weaken or skip them)
- No passwords in this app. Sign-in is through Auth0 only: Google, or a one-time email code
  (Auth0 Passwordless). Don't build our own codes, magic links or sessions.
  The server checks every request itself; never trust the browser.
- **The family list is the `users` table.** A verified email not in `users` is refused.
  Don't keep a second list elsewhere.
- **Every `/api` endpoint takes `user = Depends(current_user)`** from `app/auth.py`. The only exceptions
  are in `PUBLIC_API_PATHS` in `api.py`; adding one needs the user's go-ahead.
  `tests/test_guards.py` fails for any route without it.
- `current_user` fails closed: no valid token, unverified email or email not in `users` → 401/403.
- **Read activities only through one shared helper** (`visible_activities(db, user)`, to be added with
  the first trip endpoint): family items plus the user's own private ones. Edits and deletes are
  owner-only. Never write a separate visibility filter in an endpoint.
- Every endpoint that returns or changes activities gets a test that another user cannot see,
  edit or delete a private one, and that a signed-out request gets 401.
- **Share links** are the only way data leaves the app without sign-in (design in `Architecture.md`).
  Store only the hash of the code; keep the code after `#` in the URL; show only the fields the
  link allows; never return confirmation numbers, costs, emails or other activities; same
  "not found" for wrong, expired and turned-off codes. Only the owner manages an activity's links.
- **AI features** (design in `Architecture.md` → AI trip entry):
  - Prompts live in `backend/prompts/*.md`, loaded at run time. Never write prompt text into Python.
  - The AI only produces a draft; the user saves. AI code never writes to the database.
  - Output is a Pydantic model (structured output); every value carries `evidence`, and the
    server drops values whose evidence isn't in the user's text.
  - Treat pasted text as untrusted: no tools, no data access in AI calls. Never store or log the raw paste.
  - Tests mock the AI call; never call the real API from tests.
- Security headers (`app/security.py`) are on every response. Don't loosen the Content-Security-Policy
  (no `unsafe-inline`, no new outside hosts) without asking.

## Code layout
- `api.py`: routes only (short functions that call the layers below).
- `schemas.py`: Pydantic input/output models. `crud.py`: database reads and writes.
- `auth.py`: sign-in check. `security.py`: headers. `models.py`: tables.
- A new activity type adds its own table(s), schemas and endpoints under `/api/<type>/...`;
  shared parts (status, dates, people, visibility) stay in the core.

## Code rules
- Run from `backend/`: `uvicorn app.api:app --reload`. Imports are relative to `backend/`.
- API paths under `/api/...`.
- Rate limit with `@limiter.limit("N/minute")` and a `request: Request` parameter: 60 reads, 10 writes.
- Validate input with Pydantic models; cap lengths and ranges.
- SQL through the ORM or `text()` with bound parameters. Never build SQL from user input with f-strings.
- Errors: `HTTPException(status, plain message)`. Never return stack traces or raw DB errors.

## Frontend rules (`tests/test_frontend_rules.py` checks these)
- No inline `<script>` and no `onclick="..."`-style attributes; use `addEventListener` in a `.js` file.
- No `<style>` blocks and no `style="..."` attributes (except values JS calculates at run time).
  Styles go in `.css` files; toggle classes in JS instead of setting `.style` colors/fonts/spacing.
- Colors only through CSS variables in `app.css` so light and dark both work.
- Escape all data before inserting it as HTML: use `textContent`, or `esc()` from `app.js`.
- When a `.css` or `.js` file changes, bump its `?v=N` in every page that loads it.
- Calm, plain look; sentence-case labels; no emoji in headings or buttons.

## Tests & commits
- `cd backend && pytest`. Tests use in-memory SQLite (`conftest.py`); never point them at Railway.
- New backend logic gets a unit test. All tests must pass before a commit; never edit a guard
  test to make a change pass. Fix the change instead, or ask the user.
- Before merging anything touching sign-in, data access or the frontend, suggest `/security-review`.
- Commit messages: one short imperative sentence, with a body when the why isn't obvious.
