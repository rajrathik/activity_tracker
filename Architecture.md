# Architecture

## Stack
Python 3.12, FastAPI, SQLAlchemy, slowapi, PostgreSQL. Plain HTML/CSS/JS frontend in `frontend/`,
served by the same app (static mount at `/`). No build step.

## Hosting (planned, not set up yet)
| Piece | Where |
|---|---|
| Code | New private GitHub repo; push to `main` deploys |
| Web app | New Railway project, its own web service |
| Database | Shared Railway PostgreSQL in its own Railway project (`C:\pythonprojects\shared-pg`), not InvestSim's. Schemas and logins `at_dev` / `at_prod`; reached over its public address with SSL |
| Domain | New subdomain on claritycapitaltools.com (Cloudflare DNS) |
| Sign-in | New Application in the existing Auth0 tenant: Google + email code (see Sign-in) |
| Sign-in emails | A mail service connected to Auth0 for the email codes (to be chosen) |

Railway start command: `sh -c "cd backend && uvicorn app.api:app --host 0.0.0.0 --port $PORT"`.

## Environment variables
| Name | Local (`backend/.env`) | Railway |
|---|---|---|
| `POSTGRES_URL` | shared DB, login `at_dev` | shared DB, login `at_prod` |
| `DB_SCHEMA` | `at_dev` | `at_prod` |
| `AUTH0_DOMAIN` | Auth0 tenant domain (once sign-in is added) | same |
| `ANTHROPIC_API_KEY` | key for AI trip entry; without it the AI box is hidden and extract returns 503 | same |
| `DEV_USER_EMAIL`, `DEV_USER_NAME` | local test sign-in until Auth0 (app refuses to start with it on Railway or `at_prod`) | never set |
| `ALLOW_PROD_LOCAL` | unset (set `1` only for a deliberate local run on prod) | unset |

Each login can use only its own schema; the `at_prod` password exists only in Railway, so a local
run can't reach production. Created once with `shared-pg/add_app.py at`. The app never creates
schemas. Connections always use `sslmode=require`.

The app stops at startup if:
- `DB_SCHEMA` is not `at_dev` / `at_prod`;
- a local run (no `RAILWAY_ENVIRONMENT`) points at `at_prod` without `ALLOW_PROD_LOCAL=1`;
- the login name differs from `DB_SCHEMA`, or the schema is missing.

## Sign-in (designed, not built)
No passwords in this app. Two ways in, both through Auth0:
- **Continue with Google**: one click if already signed into Gmail in that browser; otherwise
  Google asks them to sign in to Google first. Uses our own Google OAuth client, not Auth0's
  development keys.
- **Email me a code** (Auth0 Passwordless, email): type the email, get a one-time code, enter it.
  Needs a mail service connected in Auth0; Auth0's built-in sender is for testing only.

**Email code setup (decided; to do when sign-in is built, all in dashboards, not code):**
1. Pick a mail service and create its account (still to choose; any provider Auth0 supports, or SMTP).
   Prove ownership of the sending address/domain, e.g. a `no-reply@` address on
   claritycapitaltools.com, which adds DNS records in Cloudflare.
2. Auth0 → Branding → Email Provider: connect that service.
3. Auth0 → Authentication → Passwordless → Email: turn on, choose **code** (not magic link),
   set a short code lifetime, and edit the email text.
4. Turn the Passwordless connection on for this app's Auth0 Application only, and turn off sign-up
   for unknown emails if offered (the `users` check still refuses them).
5. Test in a private window: code arrives, works once, expired code refused, unlisted email refused.

**Family list = the `users` table** (in `at_prod` for production). On every request the server
verifies the Auth0 token (signature, issuer, audience, expiry), requires a verified email, and
looks the email up in `users`. Not on the list → refused, even with a valid Google account or code.
The `users` table is the one list that counts; nothing is kept in step in Auth0.

Managing the list: a small admin page (admin role only) to add or remove family emails. Until then,
rows are added by hand in Railway's data view.

**Staying signed in** is set in Auth0 (tenant session settings plus refresh tokens): signed out after
7 days without use, and after 30 days at most. Inside that window no new sign-in is needed.

## Share links (designed, not built)
The owner of an activity can create view-only links for people outside the app, with no sign-in.
- Several links per activity (e.g. friends, house-sitter); each can be turned off at once, and can
  have an expiry date.
- **What a link shows is chosen per link.** Default on: title, dates, places. Default off: notes,
  people, itinerary times. **Never shown:** confirmation numbers, costs, family emails, any
  other activity.
- **The link holds a long random code** (32 random bytes). The database stores only its SHA-256
  hash, so a leaked database gives no working links.
- The code sits after `#` in the URL (`/shared.html#<code>`), so it never reaches server logs or
  other sites. The page's JS sends it to `POST /api/shared/view` in the request body.
- Shared pages are `noindex`; the public endpoint is rate-limited (heavy-read tier) and answers the
  same "not found" for wrong, expired and turned-off codes.
- Only the activity's owner can create, change or turn off its links.
- Tests: off/expired links show nothing; hidden and never-shown fields don't appear in the response;
  a link can't reach any other activity.

## AI trip entry (built; not yet tried with the real API)
The user types notes or pastes text (booking email, itinerary). The AI turns it into a **draft**
trip plus a short summary; the user checks and edits the draft, then saves through the normal
trip endpoint. **The AI never writes to the database.**

- **Pictures (two steps):** a picture (ticket, screenshot, photo; chosen or pasted into the AI box)
  goes to `POST /api/activities/transcribe`, which only copies the text it sees
  (prompt `backend/prompts/image_transcribe.md`; unreadable parts become `[unclear]`). That text is
  put in the AI box for the user to check and correct; then the normal text reading below runs on
  it, with its grounding check. So no detail comes from a picture without first being shown as text.
  The server checks the picture's type from its first bytes (PNG, JPEG, GIF, WebP only) and size
  (3.75 MB); the page shrinks large photos to a JPEG first. Pictures are not stored or logged.
- **Endpoint:** `POST /api/activities/extract` (signed-in, 5/minute, text up to 20,000 characters,
  optional `reference_date`). Returns the draft, summary, the list of dropped values, and whether
  years were guessed. `GET /api/me` includes `ai_enabled` so the page shows the AI box only when a key is set.
- **Dates without a year** get the first year that puts them on or after `reference_date` minus
  60 days (the trip's start when editing, else today); the page then says to check the years.
- **Text values** (names, places, numbers, codes) must appear in the pasted text themselves, not
  only their evidence. Money must have its digits in the text; times and dates must parse.
- **Page:** "Read with AI" fills only empty fields. On an existing trip it adds new itinerary
  lines, people and places and skips ones already there (same date, kind, number/from/to), so it
  can be used to add lines without retyping. It lists what was added, skipped and left out.
- **Prompt file:** `backend/prompts/trip_extract.md`, loaded at run time, never embedded in code.
  It says: use only the given text; leave a field empty rather than guess; no outside knowledge
  (places, prices, times); the summary only restates the text.
- **Fixed output shape:** structured output against a Pydantic model that mirrors our tables
  (activity fields, `trip_places`, `activity_people`, `itinerary_items` with `who`) plus `summary`. Anything
  else is rejected.
- **Server-side grounding check:** every extracted value comes with the exact source words it was
  taken from (`evidence`). The server keeps a value only if its evidence appears in the pasted
  text (after whitespace/case normalising); otherwise it is dropped. This enforces
  "only from this content" in code.
- **Pasted text is untrusted:** the AI call has no tools and no data access; its output is a
  draft shown to the user, escaped like any other data.
- **Privacy:** the pasted text goes to Anthropic's API (not used for training). It is not stored
  or logged; only fields the user saves are kept (summary optional, into `notes`). The page
  says so next to the button. Extracted confirmation numbers still never appear on share links.
- **Model:** Claude Opus 5.5 (`claude-opus-5-5`), via the `anthropic` Python SDK
  (`messages.parse` with the Pydantic model), server-side refusal fallback on.
  Model name in config, not scattered in code.
- **Tests** use a fake AI response, never the real API: ungrounded values are dropped, nothing is
  saved by extract, signed-out requests get 401, over-long input is refused.
- **Needs:** `anthropic==2.17.0` in `requirements.txt`; `ANTHROPIC_API_KEY` in `backend/.env` and
  Railway (Claude Console account, billed per use).

## AI birthday list (built; not yet tried with the real API)
`POST /api/occasions/extract` (signed-in, 5/minute, text up to 20,000 characters) reads a pasted
list of birthdays and anniversaries (prompt `backend/prompts/occasions_extract.md`) and returns
drafts only; **nothing is saved**. Grounding as for trips: a name and its date must appear in the
text, and a year is kept only if its digits are in the text. The page lists the drafts with
checkboxes (ones already in the list, or repeated in the draft, start unticked) and adds the
ticked ones through `POST /api/occasions`.

## Tables
Created on startup by `init_db()` inside the chosen schema. Changes to existing columns need a migration.

Core, for every activity type:
- `users`: family members allowed to sign in (email, name, auth0_sub; planned: role admin / member)
- `share_links` (planned): activity, code hash, fields to show, created by, created at, expires at,
  turned off at
- `activities`: type (travel / work / health / family / social / home / exercise / reading / other), title, status
  (planned / done / cancelled), visibility (family / private), start/end date, notes,
  budget, actual_cost (no longer edited: costs are added up from the lines), currency (no longer edited: each line has its own), owner; start/end date are set by the page to the first and last day of the lines
- `activity_people`: who went or is going (a user, or just a name). The page fills it from the names in the lines' "Who".

Travel module:
- `trip_places`: stays in order (seq, city, country, arrive/leave date), e.g. "Seattle, Dec 27 - Jan 3".
  The page no longer edits these: stays are "Hotel / stay" itinerary lines with an end date. Places with
  dates are turned into stay lines when a trip is opened for editing; places without dates are kept as they are.
- `itinerary_items`: one line each: kind (flight / train / bus / car / ferry / hotel / event /
  note / other), start date + optional time, optional end date + time, from / to place,
  provider (airline, hotel), number (AA 2854, Train 14), confirmation, details (seats, room,
  class, event text), booking (booked / to_book / cancelled / none; `cancelled` added by `backend/migrations/2026-12-07-booking-cancelled.sql`), cost, currency. Stored in date/time order.
- `itinerary_item_people`: who each line is for (links to `activity_people`); none = everyone.

Birthdays and anniversaries:
- `occasions`: owner, name, kind (birthday / anniversary / other), circle (family / friend / other),
  month, day, optional year (for age or years married), notes, visibility, created_at. No date row
  per year: the page works out the next date (Feb 29 falls on Feb 28 in other years).

**Itinerary dates and times are local to the place** (no time zone): 8:16 PM in Charlotte is
stored as 20:16. The trip view lists items and stays together in date order, one plain-text line
each, e.g. `Tue, Dec 22 - Rajkumar: AA 2854, Charlotte (CLT) 8:16 PM -> San Francisco (SFO) 11:09 PM (Conf. SOVLEL)`.

Schema changes are recorded in `backend/migrations/` (plain SQL, run by hand per schema with that
schema's login, only with the user's go-ahead).

A new activity type adds its own detail table linked to `activities.id`.

## Visibility
`family`: every signed-in family member can see it. `private`: only the owner.

## Security
- **Sign-in:** every `/api` route depends on `current_user` (`app/auth.py`) except those in
  `PUBLIC_API_PATHS`. Until Auth0 is set up, `current_user` refuses everything.
- **Headers** (`app/security.py`, every response): Content-Security-Policy allowing only our own
  scripts/styles plus `cdn.auth0.com` (and `AUTH0_DOMAIN` for sign-in), no inline code, no framing;
  `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive
  `Permissions-Policy`; HSTS on Railway; `Cache-Control: no-store` on `/api`.
- **Guard tests:** `tests/test_guards.py` (sign-in on every route, headers) and
  `tests/test_frontend_rules.py` (no inline styles/scripts, outside hosts, color literals,
  unescaped data in HTML, missing `?v=N`).

## API access levels
| Endpoint | Access |
|---|---|
| `GET /api/health` | public |
| `GET /api/me` | signed-in family user |
| `GET /api/activities` (upcoming = planned, soonest first; past = done/cancelled, latest first) | signed-in; all types; family activities + own private |
| `GET /api/activities/{id}` | signed-in; 404 if not visible |
| `POST /api/activities` (10/minute) | signed-in; creates as owner |
| `PUT /api/activities/{id}` (10/minute; replaces places, people, itinerary) | owner only (403); 404 if not visible |
| `DELETE /api/activities/{id}` (10/minute) | owner only (403); 404 if not visible |
| `POST /api/shared/view` (planned) | public, with a valid share code; rate-limited |
| `POST /api/activities/extract` | signed-in family user; 5/minute; saves nothing |
| `POST /api/activities/transcribe` | signed-in family user; 5/minute; saves nothing |
| `GET /api/occasions` (by month and day) | signed-in; family ones + own private |
| `POST /api/occasions` (10/minute; 1 to 200 at once) | signed-in; creates as owner |
| `PUT /api/occasions/{id}` / `DELETE /api/occasions/{id}` (10/minute) | owner only (403); 404 if not visible |
| `POST /api/occasions/extract` | signed-in family user; 5/minute; saves nothing |
| share link create / change / turn off (planned) | signed-in owner of the activity |
| family list admin (planned) | signed-in admin |
| everything else under `/api` | signed-in family user |
