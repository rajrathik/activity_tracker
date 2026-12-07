# Activity tracker

A private family app to keep track of activities: what's planned and what's done.
Travel is the first module: upcoming trips and past trips, with places, people, costs and
a day-by-day itinerary. Exercise, events, reading/media and work will come later as their own modules.

Sign-in will be by Google or an emailed one-time code (through Auth0, no passwords), limited to a
list of family emails. Each activity
is shared with the family by default; its owner can make it private.

## Features

| Feature | State |
|---|---|
| Trips: add, list (upcoming / past), edit, delete. Everything is entered as itinerary lines; the trip's people, places (stays) and cost total come from them | built |
| Family / private visibility per activity | built |
| Itinerary: one line per flight, train, hotel, event or note, per person, local times, flight/train no., seats/rooms, needs-booking; shown as plain-text lines by date | built |
| Calendar: the next 12 months, by month (expand/collapse, expand all), filter by person, type and booking (booked / needs booking / cancelled); each line names its activity and shows a booking tag, with cost and confirmation, to check card charges and refunds. Cancelled activities are included | built |
| Side-by-side view: one column per person | later |
| AI trip entry: type notes, paste an email/itinerary, or add a picture (ticket, screenshot; its text is shown first for you to check); AI fills a draft trip and summary from that text only, you check and save; also adds lines to an existing trip | built |
| Sign in with Google (no password) | planned |
| Sign in with an emailed one-time code (no password, for devices not signed into Gmail) | planned |
| Family list: only listed emails can sign in; admin page to manage it | planned |
| Stay signed in (7 days without use, 30 days at most) | planned |
| Share links: view-only link to one activity, no sign-in, chosen fields, can be turned off | planned |
| Activities of any type, not only trips: travel, work (board meeting, planning day), health (doctor visit), family (birthday), social, home, other. Same editor, lists filter by type | built |
| Birthdays and anniversaries of family and friends: entered once (month, day, optional year), shown every year with age or years married; a "Coming up" strip (next 30 days) on the Activities tab, and in the calendar. Add by hand or paste a list for AI to read; you tick which ones to add | built |
| Repeating activities (a monthly meeting) | later |

Details of each are in [Architecture.md](Architecture.md).

## Run locally

```powershell
cd C:\pythonprojects\activity_tracker
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy backend\.env.example backend\.env   # then fill in POSTGRES_URL; keep DB_SCHEMA=at_dev
cd backend
uvicorn app.api:app --reload
```

Open http://127.0.0.1:8000. With no `POSTGRES_URL` the app still starts; the page says
"no database configured yet".

Local runs use the `at_dev` schema. The app refuses to start locally on `at_prod`.

## Tests

```powershell
cd backend
pytest
```

Tests use in-memory SQLite and never connect to Railway.

## More

- [Architecture.md](Architecture.md): hosting, database, tables, API
- [CHANGELOG.md](CHANGELOG.md): history
- [CLAUDE.md](CLAUDE.md): working rules for Claude
