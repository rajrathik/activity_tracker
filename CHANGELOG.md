# Changelog

## 2026-12-07
- The "Activity tracker" title is a link back to the Activities list, from any tab or the editor.
  Leaving the editor (title or Cancel) with unsaved changes asks first.
- Fix: AI trip entry failed with the real API ("Schema is too complex", after about 3 minutes;
  tests use a fake AI so it didn't show). The answer shape sent to the API now has only required
  fields, with a blank value for "not given" (`WireTrip`); `from_wire()` turns blanks back into
  empty fields before the grounding check. Tried with a real key: trip text, a birthday list and
  a boarding-pass picture all read correctly.
- Birthdays and anniversaries of family and friends (new `occasions` table, created on startup;
  `/api/occasions`). A Birthdays tab to add them by hand or paste a list for AI to read
  (prompt `backend/prompts/occasions_extract.md`, grounded, saves nothing; you tick which to add).
  Each shows its next date with age or years married; click one you added to change or delete it.
  A "Coming up" strip on the Activities tab shows the next 30 days, and the calendar includes them
  (Type filter "Birthdays and anniversaries").
- Activities of any type, not only trips: travel, work, health, family, social, home, exercise,
  reading, other (`TripIn.type`; migration `2026-12-07-activity-types.sql`, run on at_dev). The API
  moves from `/api/trips` to `/api/activities`. Lists and calendar get a Type filter, cards a type
  tag; a new activity's first line is a flight for travel and an event/appointment otherwise. The AI
  prompt covers appointments, meetings and family events too. Event lines show what, who runs it
  and where ("Dr. Patel, Main St Clinic"); lines with nobody named no longer start with the kind.
- Fix: after "Add line", the date kept for the next line no longer blocks saving.
- Trip editor in two panes under a slim trip bar (title, status, private; notes fold away). Left,
  "Add": the AI box (text or picture) and a form for one new line ("Add line" keeps the kind and
  date for the next one). Right: every line as one readable text line in date order; click a line
  to change or remove it in place. Save trip stays visible at the bottom. The panes stack on narrow
  screens. AI lines without a date found go last, marked "No date", and must get one before saving.
- Trip form keeps only title, status, private and notes. The trip's start and end dates are the
  first and last day of its lines (set on every save); the trip currency field is gone, each line
  has its own currency (AI-read costs without one take the currency the AI found for the trip).
- AI from pictures: "Add picture" (or paste a screenshot) in the AI box. Step 1
  (`POST /api/trips/transcribe`, prompt `backend/prompts/image_transcribe.md`) copies the picture's
  text into the box for you to check; step 2 is the normal "Read text with AI" with its grounding
  check. Picture type and size are checked on the server; large photos are shrunk in the page.
  Tests use fake AI answers.
- Trip editor works from itinerary lines only: Budget, Actual cost, Places and People are gone
  from the form. People come from each line's "Who", stays are "Hotel / stay" lines with dates
  (older place entries become stay lines when the trip is edited), trip dates fill in from the
  lines if left empty, and the trip card shows the lines' cost total (cancelled shown apart).
  "Add itinerary line" and the AI box sit at the top of the itinerary; new lines go on top and
  move into date order when you leave the section. The AI box is always shown and says when
  the server has no key. On the same day an untimed stay now comes after the travel to it.
- Calendar leaves out months with nothing in them (and says so if nothing matches the filters).
  The day at the start of each itinerary line is shown in bold, in the calendar and trip list,
  with half a line of space between lines and the line numbers in bold accent color.
- Booking tags on every itinerary line (Booked / Needs booking / Cancelled), in the trip list and
  the calendar, to check card charges and refunds. A line can be marked Cancelled
  (migration `2026-12-07-booking-cancelled.sql`); every line of a cancelled trip shows as
  cancelled. The calendar now includes cancelled trips and has a Booking filter. Month and
  itinerary headings count lines to book and cancelled lines.
- Calendar view (tab next to Trips): everything from today through the next 12 months, grouped
  by month; months open and close, with Expand all / Collapse all; a person filter shows only
  that person's lines (plus lines for everyone on their trips).
  Built in the page from the loaded trips; other activity types will add their lines later.
- AI trip entry built: "Read with AI" box in the trip editor sends the pasted text to
  `POST /api/trips/extract` (prompt in `backend/prompts/trip_extract.md`). Every value needs
  evidence from the text; the server drops the rest and reports them. Fills empty fields only;
  on an existing trip it adds new itinerary lines and skips duplicates. Nothing is saved until
  the user presses Save. Tests use a fake AI answer.
- Itinerary lines always show in date and time order, wherever they were typed: the trip view
  sorts by date and time, and the editor re-sorts its lines after an AI fill and when you leave
  the itinerary section.
- Fix: trip dates and currency in the editor are read by their grid field, since itinerary lines
  reuse the same field names.
- Project skeleton: FastAPI app, health endpoint, placeholder page, core and travel tables,
  dev/prod schema guard, tests.
- Guards: fail-closed sign-in check, security headers on every response, tests that every API
  route needs sign-in and that frontend files follow the HTML/CSS/JS rules.
- Design (not built): sign-in by Google or emailed code through Auth0, family list in `users`,
  session length, and view-only share links that can be turned off.
- Features list in README; emailed sign-in code confirmed as a feature, with its setup steps.
- Itinerary replaces reservations: one line per flight, train, hotel, event or note, with who
  (one, several or everyone), local dates/times, from/to, flight/train number, seats/room,
  booked or needs booking. Trip view lists it as plain-text lines in date order.
  `reservations` table dropped in `at_dev` (`backend/migrations/2026-12-07-itinerary.sql`).
- Trips, first version: API and page to add, list (upcoming / past), edit and delete trips with
  places, people and reservations; family/private filter in one place (`crud.visible_activities`);
  owner-only changes; local-only test sign-in (`DEV_USER_EMAIL`) until Auth0; tests for privacy,
  sign-in and input limits.
- Use the shared Railway PostgreSQL: own logins per schema (`at_dev`, `at_prod`), SSL required,
  startup check that login and schema match; the app no longer creates its schema.
- Design (not built): AI trip entry from pasted text, with the prompt in its own file and a
  server-side check that every value comes from the pasted text.
