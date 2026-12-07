// Activity tracker: trips page.
// Data is put on the page only through textContent / element properties (see el()), never innerHTML.

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Build an element. props are set as properties (className, textContent, value, type ...).
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value !== undefined && value !== null) node[key] = value;
  }
  for (const child of children) {
    if (child !== null && child !== undefined && child !== false) {
      node.append(child instanceof Node ? child : String(child));
    }
  }
  return node;
}

const $ = (id) => document.getElementById(id);
// A trip-level field. Itinerary lines reuse names like start_date and currency, so never use
// form.elements[name] (it returns a list once lines exist); look inside the trip grid only.
const tripField = (name) => document.querySelector(`#trip-form .grid [name="${name}"]`);
const show = (node, visible) => node.classList.toggle("hidden", !visible);

let trips = [];          // upcoming + past, for finding a trip to edit
let editingId = null;    // null = adding
let editorStart = null;  // the activity as it was when the editor opened (JSON), to spot unsaved changes
let aiEnabled = false;   // AI trip entry available (server has a key)
let keptPlaces = [];     // an edited trip's places without dates: not shown, sent back unchanged

// ---------- API ----------

async function api(method, path, body) {
  const r = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(errorText(data, r.status));
    err.status = r.status;
    throw err;
  }
  return data;
}

function errorText(data, status) {
  if (Array.isArray(data.detail)) {
    const LIST = { items: "Itinerary line", places: "Place", people: "Person" };
    return data.detail.map((d) => {
      const loc = (d.loc || []).filter((p) => p !== "body");
      const words = [];
      for (let i = 0; i < loc.length; i += 1) {
        if (LIST[loc[i]] && Number.isInteger(loc[i + 1])) {
          words.push(`${LIST[loc[i]]} ${loc[i + 1] + 1}`);
          i += 1;
        } else if (typeof loc[i] === "string") {
          words.push(loc[i].replace(/_/g, " "));
        }
      }
      const msg = String(d.msg || "").replace(/^Value error, /, "");
      return words.length ? `${words.join(", ")}: ${msg}` : msg;
    }).join(". ");
  }
  return data.detail || `Request failed (${status})`;
}

// ---------- Formatting ----------

function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined,
    { day: "numeric", month: "short", year: "numeric" });
}

function fmtRange(start, end) {
  if (start && end && start !== end) return `${fmtDate(start)} – ${fmtDate(end)}`;
  return fmtDate(start || end) || "No dates yet";
}

const toDate = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};

// "Tue, Dec 22"
const fmtDay = (iso) => toDate(iso).toLocaleDateString(undefined,
  { weekday: "short", month: "short", day: "numeric" });

// "Dec 23 – 25" or "Dec 27 – Jan 3"
function fmtDayRange(start, end) {
  if (!end || end === start) return toDate(start).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const a = toDate(start);
  const b = toDate(end);
  const first = a.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const last = a.getMonth() === b.getMonth()
    ? String(b.getDate())
    : b.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return `${first} – ${last}`;
}

// "20:16:00" -> "8:16 PM" (local time at the place; no time zone)
function fmtClock(hms) {
  if (!hms) return "";
  const [h, m] = hms.split(":").map(Number);
  return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function fmtMoney(amount, currency) {
  if (amount === null || amount === undefined) return "";
  const n = Number(amount).toLocaleString(undefined,
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${n} ${currency}` : n;
}

// Activity types (same list as the server's ActivityType).
const TYPE_LABEL = {
  travel: "Travel", work: "Work", health: "Health", family: "Family", social: "Social",
  home: "Home", exercise: "Exercise", reading: "Reading", other: "Other",
};

const KIND_LABEL = {
  flight: "Flight", train: "Train", bus: "Bus", car: "Car", ferry: "Ferry",
  hotel: "Hotel / stay", event: "Event / appointment", note: "Note", other: "Other",
};
const BOOKING_LABEL = { booked: "Booked", to_book: "Needs to be booked", cancelled: "Cancelled", none: "No booking" };
// Short tags shown on each line, so lines can be checked against card charges and refunds.
const STATUS_TAG = { booked: "Booked", to_book: "Needs booking", cancelled: "Cancelled" };

// ---------- Itinerary as text ----------

function whoLabel(names, people) {
  if (names.length && names.length < people.length) return names.join(" & ");
  if (people.length === 2) return "Both";
  if (people.length === 1) return people[0].name;
  return people.length ? "All" : "";
}

function withTime(place, clock) {
  return [place, fmtClock(clock)].filter(Boolean).join(" ");
}

function itemText(item) {
  const name = [item.provider, item.number].filter(Boolean).join(" ");
  const extras = [];
  let main;
  if (item.kind === "hotel") {
    const where = item.to_place || item.from_place;
    main = [name, where].filter(Boolean).join(", ") || "Stay";
    if (item.start_time) extras.push(`check-in ${fmtClock(item.start_time)}`);
    if (item.end_time) extras.push(`check-out ${fmtClock(item.end_time)}`);
    if (item.details) extras.push(item.details);
  } else if (item.kind === "event" || item.kind === "note") {
    // "Quarterly board meeting, Dr. Patel, Main St Clinic": what, who runs it, where.
    main = [item.details, name, item.to_place || item.from_place].filter(Boolean).join(", ")
      || KIND_LABEL[item.kind];
    if (item.start_time) extras.push(fmtClock(item.start_time));
  } else {
    let arrive = withTime(item.to_place, item.end_time);
    if (item.end_date && item.end_date !== item.start_date) arrive += ` (${fmtDay(item.end_date)})`;
    const route = [withTime(item.from_place, item.start_time), arrive.trim()].filter(Boolean).join(" → ");
    main = [name || KIND_LABEL[item.kind], route].filter(Boolean).join(", ");
    if (item.details) extras.push(item.details);
  }
  if (item.confirmation) extras.push(`Conf. ${item.confirmation}`);
  if (item.cost !== null) extras.push(fmtMoney(item.cost, item.currency));
  return extras.length ? `${main} (${extras.join(", ")})` : main;
}

// Order within a day (same rule as the server): untimed events and notes first, then by time,
// then untimed stays, after the travel that leads to them ("99:99" sorts after any real time).
const timeKey = (kind, start) => (start ? hm(start) : kind === "hotel" ? "99:99" : "");

// Itinerary items and stays (places with dates), in date order, one line each. Sorted here by
// date and time, so order never depends on where a line was typed; on the same day, untimed
// lines come first, and travel comes before the stay it leads to.
function itineraryLines(t) {
  const lines = [];
  const tripCancelled = t.status === "cancelled";   // every line of a cancelled trip is cancelled
  t.places.forEach((p, i) => {
    if (!p.arrive_date) return;
    const where = p.country ? `${p.city}, ${p.country}` : p.city;
    lines.push({ date: p.arrive_date, end: p.leave_date, who: [], order: 1, time: "99:99", seq: i,
      day: fmtDayRange(p.arrive_date, p.leave_date), text: `${whoLabel([], t.people) || "Stay"}: ${where}`,
      status: tripCancelled ? "cancelled" : null });
  });
  t.items.forEach((item, i) => {
    // A line from the AI may have no date yet (none found in the text): it goes last, marked.
    const dated = Boolean(item.start_date);
    lines.push({ date: item.start_date || "9999-12-31", end: item.end_date, who: item.who || [], order: 0,
      time: timeKey(item.kind, item.start_time), seq: i,
      // A stay over several days shows its range ("Dec 26 – 27"); everything else its day.
      day: !dated ? "No date"
        : item.kind === "hotel" && item.end_date && item.end_date !== item.start_date
          ? fmtDayRange(item.start_date, item.end_date) : fmtDay(item.start_date),
      // "Rajkumar: …" when it names who; just the line when nobody is named.
      text: [whoLabel(item.who || [], t.people), itemText(item)].filter(Boolean).join(": "),
      status: tripCancelled ? "cancelled" : (STATUS_TAG[item.booking] ? item.booking : null) });
  });
  lines.sort((a, b) => a.date.localeCompare(b.date)
    || a.time.localeCompare(b.time) || a.order - b.order || a.seq - b.seq);
  return lines;
}

// One itinerary line as a list item: the text, the trip name (calendar only) and a booking tag.
function lineItem(l, trip) {
  const cls = l.status === "to_book" ? "todo" : l.status === "cancelled" ? "cancelled" : "";
  return el("li", { className: cls }, el("strong", { className: "day", textContent: l.day }), ` – ${l.text}`,
    trip ? el("span", { className: "cal-trip", textContent: ` · ${trip}` }) : null,
    l.status ? el("span", { className: `tag st-${l.status}`, textContent: STATUS_TAG[l.status] }) : null);
}

// "7 lines, 1 to book, 2 cancelled"
function lineCount(lines) {
  const toBook = lines.filter((l) => l.status === "to_book").length;
  const cancelled = lines.filter((l) => l.status === "cancelled").length;
  return [plural(lines.length, "line"), toBook && `${toBook} to book`, cancelled && `${cancelled} cancelled`]
    .filter(Boolean).join(", ");
}

// Places of the trip, in date order: stays (hotel / stay lines) and any older place entries.
function tripPlaces(t) {
  const stays = [
    ...t.places.map((p) => ({ date: p.arrive_date || "", name: p.country ? `${p.city}, ${p.country}` : p.city })),
    ...t.items.filter((i) => i.kind === "hotel" && (i.to_place || i.from_place))
      .map((i) => ({ date: i.start_date, name: i.to_place || i.from_place })),
  ].sort((a, b) => a.date.localeCompare(b.date));
  const seen = new Set();
  return stays.map((x) => x.name).filter((n) => !seen.has(fold(n)) && seen.add(fold(n)));
}

// "Costs 1,234.00 USD · cancelled 300.00 USD", added up from the lines' costs, per currency.
function lineCosts(t) {
  const sums = { active: new Map(), cancelled: new Map() };
  for (const i of t.items) {
    if (i.cost === null || i.cost === undefined) continue;
    const bucket = t.status === "cancelled" || i.booking === "cancelled" ? "cancelled" : "active";
    const cur = i.currency || t.currency || "";
    sums[bucket].set(cur, (sums[bucket].get(cur) || 0) + Number(i.cost));
  }
  const fmt = (m) => [...m].map(([cur, n]) => fmtMoney(n, cur)).join(" + ");
  const parts = [];
  if (sums.active.size) parts.push(`Costs ${fmt(sums.active)}`);
  if (sums.cancelled.size) parts.push(`cancelled ${fmt(sums.cancelled)}`);
  return parts.join(" · ");
}

// ---------- Lists ----------

function tripCard(t) {
  const tags = el("span", { className: "tags" },
    el("span", { className: "tag type-tag", textContent: TYPE_LABEL[t.type] || t.type }));
  if (t.status === "cancelled") tags.append(el("span", { className: "tag", textContent: "Cancelled" }));
  if (t.visibility === "private") tags.append(el("span", { className: "tag", textContent: "Private" }));

  const lines = [el("p", { className: "meta", textContent: fmtRange(t.start_date, t.end_date) })];
  const where = tripPlaces(t);
  if (where.length) lines.push(el("p", { textContent: where.join(" → ") }));
  if (t.people.length) {
    lines.push(el("p", { className: "muted", textContent: `With ${t.people.map((p) => p.name).join(", ")}` }));
  }
  const costs = lineCosts(t);
  if (costs) lines.push(el("p", { className: "muted", textContent: costs }));

  const plan = itineraryLines(t);
  let itinerary = null;
  if (plan.length) {
    itinerary = el("details", { open: t.status === "planned" },
      el("summary", { textContent: `${t.type === "travel" ? "Itinerary" : "Schedule"} (${lineCount(plan)})` }),
      el("ol", { className: "itinerary" }, ...plan.map((l) => lineItem(l))));
  }
  const notes = t.notes
    ? el("details", {}, el("summary", { textContent: "Notes" }),
      el("p", { className: "notes", textContent: t.notes }))
    : null;

  const actions = el("div", { className: "actions" });
  if (t.is_owner) {
    const edit = el("button", { type: "button", className: "btn-secondary", textContent: "Edit" });
    edit.addEventListener("click", () => openEditor(t));
    const del = el("button", { type: "button", className: "btn-danger", textContent: "Delete" });
    del.addEventListener("click", () => deleteTrip(t));
    actions.append(edit, del);
  } else {
    actions.append(el("span", { className: "muted", textContent: `Added by ${t.owner_name}` }));
  }

  return el("li", { className: "card trip" },
    el("div", { className: "trip-head" }, el("h4", { textContent: t.title }), tags),
    ...lines, itinerary, notes, actions);
}

let listData = { upcoming: [], past: [] };

function renderList(listId, emptyId, items) {
  const type = $("list-type").value;
  const shown = type ? items.filter((t) => t.type === type) : items;
  $(listId).replaceChildren(...shown.map(tripCard));
  show($(emptyId), shown.length === 0);
}

function renderLists() {
  renderList("upcoming", "upcoming-empty", listData.upcoming);
  renderList("past", "past-empty", listData.past);
}

// Fills a type <select> from TYPE_LABEL, keeping its first option ("All") if it has one.
function fillTypeSelect(sel) {
  const first = sel.querySelector('option[value=""]');
  sel.replaceChildren(...(first ? [first] : []),
    ...Object.entries(TYPE_LABEL).map(([value, label]) => el("option", { value, textContent: label })));
}

async function loadTrips() {
  const data = await api("GET", "/api/activities");
  trips = [...data.upcoming, ...data.past];
  listData = data;
  renderLists();
  renderCalendar();
}

// ---------- Calendar: the next 12 months, by month ----------
// Built from the trips already loaded. Other activity types will add their own entries in
// calendarEntries() as they are built.

const openMonths = new Set();   // "YYYY-MM" keys the user has open
let calendarTouched = false;     // false: open the first month with something in it

const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function calendarRange() {
  const today = new Date();
  const last = new Date(today.getFullYear() + 1, today.getMonth(), today.getDate() - 1);
  return { from: isoDay(today), to: isoDay(last), first: today, last };
}

// Lines from every trip (cancelled ones too, tagged, so refunds can be matched), with the trip
// and its people attached.
function calendarEntries() {
  const entries = [];
  for (const t of trips) {
    const people = t.people.map((p) => p.name);
    const lines = itineraryLines(t);
    if (!lines.length && t.start_date) {      // an activity with dates but no lines yet
      lines.push({ date: t.start_date, end: t.end_date, who: [], order: 0, time: "", seq: 0,
        day: fmtDayRange(t.start_date, t.end_date), text: TYPE_LABEL[t.type] || "Activity",
        status: t.status === "cancelled" ? "cancelled" : null });
    }
    for (const l of lines) entries.push({ ...l, trip: t.title, type: t.type, people });
  }
  return entries;
}

// Whether a line involves the chosen person: named in "who", or a line for everyone on a trip
// they are on (or a trip with no people listed).
function involves(entry, person) {
  if (!person) return true;
  const p = fold(person);
  if (entry.who.length) return entry.who.some((w) => fold(w) === p);
  return entry.people.length === 0 || entry.people.some((n) => fold(n) === p);
}

function fillPersonFilter() {
  const sel = $("cal-person");
  const current = sel.value;
  const names = new Map();
  for (const t of trips) for (const p of t.people) if (!names.has(fold(p.name))) names.set(fold(p.name), p.name);
  const sorted = [...names.values()].sort((a, b) => a.localeCompare(b));
  sel.replaceChildren(el("option", { value: "", textContent: "Everyone" }),
    ...sorted.map((n) => el("option", { value: n, textContent: n })));
  sel.value = sorted.includes(current) ? current : "";
}

function renderCalendar() {
  fillPersonFilter();
  const { from, to, first } = calendarRange();
  const person = $("cal-person").value;
  const booking = $("cal-booking").value;
  const type = $("cal-type").value;
  // A line counts if it is still going on today or later, and starts within the year.
  const entries = [...calendarEntries(), ...occasionEntries(from, to)]
    .filter((e) => (e.end || e.date) >= from && e.date <= to && involves(e, person)
      && (!booking || e.status === booking) && (!type || e.type === type))
    .sort((a, b) => a.date.localeCompare(b.date)
      || a.time.localeCompare(b.time) || a.order - b.order || a.seq - b.seq);

  const months = [];
  for (let i = 0; i <= 12; i += 1) {
    const d = new Date(first.getFullYear(), first.getMonth() + i, 1);
    const key = isoDay(d).slice(0, 7);
    if (key > to.slice(0, 7)) break;
    months.push({ key, label: d.toLocaleDateString(undefined, { month: "long", year: "numeric" }), lines: [] });
  }
  for (const e of entries) {
    // Lines that started before today (a stay already under way) go in this month.
    const key = e.date < from ? from.slice(0, 7) : e.date.slice(0, 7);
    const month = months.find((m) => m.key === key);
    if (month) month.lines.push(e);
  }
  if (!calendarTouched) {
    const firstBusy = months.find((m) => m.lines.length);
    if (firstBusy) openMonths.add(firstBusy.key);
  }

  // Months with nothing in them are left out.
  const busy = months.filter((m) => m.lines.length);
  show($("cal-empty"), busy.length === 0);
  $("cal-months").replaceChildren(...busy.map((m) => {
    const count = lineCount(m.lines);
    const box = el("details", { className: "cal-month", open: openMonths.has(m.key) },
      el("summary", { className: "cal-title" }, m.label, el("span", { className: "muted", textContent: ` – ${count}` })),
      el("ol", { className: "itinerary" }, ...m.lines.map((l) => lineItem(l, l.trip))));
    box.dataset.month = m.key;
    box.addEventListener("toggle", () => {
      calendarTouched = true;
      if (box.open) openMonths.add(m.key); else openMonths.delete(m.key);
    });
    return box;
  }));
}

function setAllMonths(open) {
  calendarTouched = true;
  for (const box of $("cal-months").querySelectorAll("details.cal-month")) {
    box.open = open;
    if (open) openMonths.add(box.dataset.month); else openMonths.delete(box.dataset.month);
  }
}

// ---------- Views (tabs) ----------

// Tabs: name -> [tab button, section, address hash]
const VIEWS = {
  trips: ["tab-trips", "lists", ""],
  calendar: ["tab-calendar", "calendar", "#calendar"],
  occasions: ["tab-occasions", "occasions", "#birthdays"],
};

function showView(name) {
  for (const [view, [tab, section]] of Object.entries(VIEWS)) {
    $(tab).setAttribute("aria-pressed", String(view === name));
    show($(section), view === name);
  }
  const hash = VIEWS[name][2];
  if (location.hash !== hash) history.replaceState(null, "", hash || location.pathname);
}

const viewFromHash = () => Object.keys(VIEWS).find((v) => VIEWS[v][2] && VIEWS[v][2] === location.hash) || "trips";

async function deleteTrip(t) {
  if (!confirm(`Delete "${t.title}"? This can't be undone.`)) return;
  try {
    await api("DELETE", `/api/activities/${t.id}`);
    await loadTrips();
  } catch (e) {
    notice(e.message);
  }
}

// ---------- Editor ----------

function field(label, input, cls) {
  return el("label", { className: cls || "" }, label, input);
}

function select(name, labels, current) {
  const s = el("select", { name });
  for (const [value, label] of Object.entries(labels)) {
    s.append(el("option", { value, textContent: label, selected: current === value }));
  }
  return s;
}

const hm = (hms) => (hms ? hms.slice(0, 5) : "");
const val = (scope, name) => {
  const input = scope.querySelector(`[name="${name}"]`);
  const v = input ? input.value.trim() : "";
  return v === "" ? null : v;
};
const upper = (v) => (v ? v.toUpperCase() : v);
const fold = (v) => String(v ?? "").trim().toLowerCase();
const itemKey = (i) => [i.kind, i.start_date, hm(i.start_time), i.number, i.confirmation,
  i.from_place, i.to_place].map(fold).join("|");

// ---------- Editor: trip bar on top; "Add" pane on the left; the lines on the right ----------
// The lines live in `lines` (not in form fields). Each is shown as one short text line; clicking
// it opens a small form in its place. Only the open line has input fields.

let lines = [];          // the trip's itinerary lines while editing; each has a local uid
let nextUid = 1;
let openUid = null;      // the line open for editing, or null
let flashUids = new Set();   // lines just added or changed, highlighted once

// The input fields for one line (used for the new line on the left and an opened line).
function lineForm(it = {}) {
  const text = (name, max, value, placeholder) =>
    el("input", { name, maxLength: max, value: value || "", placeholder: placeholder || "" });
  return el("div", { className: "row" },
    field("Kind", select("kind", KIND_LABEL, it.kind || "flight")),
    field("Date", el("input", { type: "date", name: "start_date", value: it.start_date || "" })),
    field("Time", el("input", { type: "time", name: "start_time", value: hm(it.start_time) })),
    field("From / where", text("from_place", 120, it.from_place, "Chicago (ORD)")),
    field("To", text("to_place", 120, it.to_place, "Istanbul (IST)")),
    field("End date", el("input", { type: "date", name: "end_date", value: it.end_date || "" })),
    field("End time", el("input", { type: "time", name: "end_time", value: hm(it.end_time) })),
    field("Airline, hotel …", text("provider", 100, it.provider)),
    field("Flight / train no.", text("number", 40, it.number, "AA 2854")),
    field("Confirmation", text("confirmation", 100, it.confirmation)),
    field("Booking", select("booking", BOOKING_LABEL, it.booking || "booked")),
    field("Who (blank = everyone)", text("who", 300, (it.who || []).join(", "), "Names, comma separated")),
    field("Cost", el("input", { type: "number", name: "cost", min: 0, step: "0.01", value: it.cost ?? "" })),
    field("Currency", text("currency", 3, it.currency, "USD")),
    field("Details (seats, room, class, event)", text("details", 1000, it.details), "wide"));
}

const FREE_FIELDS = ["start_date", "start_time", "end_date", "end_time", "from_place", "to_place",
  "provider", "number", "confirmation", "details", "cost", "currency", "who"];

// Reads a line form. Returns { item } or { error }; { empty: true } if nothing was typed.
function readLine(form) {
  if (FREE_FIELDS.every((n) => val(form, n) === null)) return { empty: true };
  const item = {
    kind: val(form, "kind"), booking: val(form, "booking"),
    start_date: val(form, "start_date"), start_time: val(form, "start_time"),
    end_date: val(form, "end_date"), end_time: val(form, "end_time"),
    from_place: val(form, "from_place"), to_place: val(form, "to_place"),
    provider: val(form, "provider"), number: val(form, "number"),
    confirmation: val(form, "confirmation"), details: val(form, "details"),
    cost: val(form, "cost"), currency: upper(val(form, "currency")),
    who: (val(form, "who") || "").split(",").map((x) => x.trim()).filter(Boolean),
  };
  if (!item.start_date) return { error: "A line needs a date." };
  if (item.end_date && item.end_date < item.start_date) return { error: "The end date is before the date." };
  if (item.currency && !/^[A-Z]{3}$/.test(item.currency)) return { error: "Currency is three letters, like USD." };
  return { item };
}

const withUid = (item) => ({ ...item, uid: nextUid++ });
const withoutUid = ({ uid, ...item }) => item;

function linesTrip() {
  return { status: tripField("status").value, places: [], items: lines,
    people: namesInLines(lines).map((name) => ({ name })) };
}

// Draws the right pane: every line as text, in date order; the open line as a form.
function renderLines() {
  const view = itineraryLines(linesTrip());   // sorted; seq = index in `lines`
  $("items").replaceChildren(...view.map((v) => {
    const item = lines[v.seq];
    if (item.uid === openUid) return openLineItem(item);
    const button = el("button", { type: "button", className: "line-button" },
      el("strong", { className: "day", textContent: v.day }), ` – ${v.text}`,
      v.status ? el("span", { className: `tag st-${v.status}`, textContent: STATUS_TAG[v.status] }) : null);
    button.addEventListener("click", () => openLine(item.uid));
    const cls = [v.status === "to_book" ? "todo" : v.status === "cancelled" ? "cancelled" : "",
      flashUids.has(item.uid) ? "flash" : "", item.start_date ? "" : "no-date"].join(" ").trim();
    return el("li", { className: cls }, button);
  }));
  flashUids = new Set();
  $("lines-title").textContent = lines.length ? `Itinerary (${lineCount(view)})` : "Itinerary";
  show($("lines-empty"), lines.length === 0);
  const names = namesInLines(lines);
  $("people-note").textContent = names.length ? `People: ${names.join(", ")}` : "";
}

function openLineItem(item) {
  const form = lineForm(item);
  const error = el("p", { className: "error hidden", role: "alert" });
  const done = el("button", { type: "button", className: "btn", textContent: "Done" });
  const cancel = el("button", { type: "button", className: "btn-secondary", textContent: "Cancel" });
  const remove = el("button", { type: "button", className: "btn-danger", textContent: "Remove line" });
  done.addEventListener("click", () => { if (applyOpenLine()) renderLines(); });
  cancel.addEventListener("click", () => { openUid = null; renderLines(); });
  remove.addEventListener("click", () => {
    lines = lines.filter((x) => x.uid !== item.uid);
    openUid = null;
    renderLines();
  });
  const li = el("li", { className: "editing" }, form, error,
    el("div", { className: "item-actions" }, done, cancel, remove));
  li.dataset.uid = item.uid;
  return li;
}

// Copies the open line's form back into `lines`. False (and an error shown) if it isn't valid.
function applyOpenLine() {
  if (openUid === null) return true;
  const li = $("items").querySelector(`li[data-uid="${openUid}"]`);
  if (!li) { openUid = null; return true; }
  const { item, error, empty } = readLine(li);
  const box = li.querySelector(".error");
  if (error || empty) {
    box.textContent = error || "A line needs a date.";
    show(box, true);
    return false;
  }
  lines = lines.map((x) => (x.uid === openUid ? { ...item, uid: openUid } : x));
  flashUids.add(openUid);
  openUid = null;
  return true;
}

function openLine(uid) {
  if (!applyOpenLine()) return;   // keep the current line open until it is valid
  openUid = uid;
  renderLines();
  const li = $("items").querySelector(`li[data-uid="${uid}"]`);
  li.scrollIntoView({ block: "nearest" });
  li.querySelector('[name="start_date"]').focus();
}

// Left pane: a fresh form for the next line, keeping kind and date for quick entry. A new line
// starts as a flight on a trip, and as an event or appointment on anything else.
const defaultKind = () => (tripField("type").value === "travel" ? "flight" : "event");

let keptDate = null;   // the date carried over into the new-line form (not typed by the user)

function resetNewLine(keep = {}) {
  keptDate = keep.start_date || null;
  $("new-line").replaceChildren(lineForm({ kind: keep.kind || defaultKind(), start_date: keptDate }));
  show($("new-line-error"), false);
}

// Whether the user has typed into the new-line form (a carried-over date alone doesn't count).
function newLineTyped() {
  const form = $("new-line");
  const date = val(form, "start_date");
  return FREE_FIELDS.some((n) => n !== "start_date" && val(form, n) !== null)
    || (date !== null && date !== keptDate);
}

function addNewLine() {
  const { item, error, empty } = readLine($("new-line"));
  if (error || empty) {
    $("new-line-error").textContent = error || "Fill in the line first (at least its date).";
    show($("new-line-error"), true);
    return;
  }
  const added = withUid(item);
  lines.push(added);
  flashUids.add(added.uid);
  renderLines();
  resetNewLine(item);
  $("new-line").querySelector('[name="start_time"]').focus();
}

function openEditor(t = null) {
  editingId = t ? t.id : null;
  $("trip-form").reset();
  $("editor-title").textContent = t ? "Edit activity" : "Add activity";
  if (t) {
    for (const name of ["type", "title", "status", "notes"]) tripField(name).value = t[name] ?? "";
    tripField("private").checked = t.visibility === "private";
  }
  $("notes-box").open = Boolean(t && t.notes);
  // Older trips may have places with dates: they become stay lines here.
  const stays = t ? t.places.filter((p) => p.arrive_date).map(placeToLine) : [];
  keptPlaces = t ? t.places.filter((p) => !p.arrive_date) : [];
  lines = (t ? [...t.items, ...stays] : []).map(withUid);
  openUid = null;
  flashUids = new Set();
  renderLines();
  resetNewLine();
  show($("form-error"), false);
  $("ai-text").disabled = !aiEnabled;
  $("ai-read").disabled = !aiEnabled;
  $("ai-picture-button").disabled = !aiEnabled;
  show($("ai-off"), !aiEnabled);
  $("ai-text").value = "";
  $("ai-result").replaceChildren();
  show($("ai-result"), false);
  show($("lists"), false);
  show($("calendar"), false);
  show($("occasions"), false);
  show($("tabs"), false);
  document.querySelector("main").classList.add("wide-main");
  show($("editor"), true);
  tripField("title").focus();
  editorStart = JSON.stringify(collect());
}

// Anything that leaving the editor now would lose: changed fields or lines, a line open for
// editing, a half-typed new line, or text in the AI box.
function editorChanged() {
  return JSON.stringify(collect()) !== editorStart || openUid !== null || newLineTyped()
    || $("ai-text").value.trim() !== "";
}

// Cancel and the title link: ask first if there are unsaved changes.
function leaveEditor() {
  if (editorChanged() && !confirm("Leave without saving? Your changes to this activity will be lost.")) return;
  closeEditor();
}

function goHome(event) {
  event.preventDefault();   // stay on the page; a full reload would also drop unsaved changes silently
  if (!$("editor").classList.contains("hidden")) leaveEditor();
  else showView("trips");
  window.scrollTo(0, 0);
}

function closeEditor() {
  show($("editor"), false);
  document.querySelector("main").classList.remove("wide-main");
  show($("tabs"), true);
  showView("trips");
}

function collect() {
  const f = document.querySelector("#trip-form .grid");
  const items = lines.map(withoutUid);
  const [start, end] = lineSpan(items);   // the trip's dates are its lines' first and last day
  return {
    type: tripField("type").value,
    title: val(f, "title") || "",
    status: tripField("status").value,
    visibility: tripField("private").checked ? "private" : "family",
    start_date: start,
    end_date: end,
    notes: val(f, "notes"),
    budget: null,
    actual_cost: null,
    currency: null,     // each line has its own currency
    places: keptPlaces.map(({ city, country, arrive_date, leave_date }) => ({ city, country, arrive_date, leave_date })),
    people: namesInLines(items).map((name) => ({ name })),
    items,
  };
}

// First and last day over all lines (start and end dates), or [null, null] with no lines.
function lineSpan(items) {
  const days = items.flatMap((i) => [i.start_date, i.end_date]).filter(Boolean).sort();
  return days.length ? [days[0], days[days.length - 1]] : [null, null];
}

// Everyone named in a line's "Who", first spelling kept.
function namesInLines(items) {
  const names = new Map();
  for (const i of items) for (const n of i.who || []) if (!names.has(fold(n))) names.set(fold(n), n);
  return [...names.values()];
}

// A place with dates from an older trip or the AI, as a stay line.
function placeToLine(p) {
  return { kind: "hotel", start_date: p.arrive_date, end_date: p.leave_date || null,
    to_place: p.country ? `${p.city}, ${p.country}` : p.city, booking: "none", who: [] };
}

async function save(event) {
  event.preventDefault();
  if (!applyOpenLine()) {
    formError("Finish the open line (Done or Cancel) before saving.");
    return;
  }
  if (newLineTyped()) {
    formError("The line on the left isn't added yet: press Add line, or Clear.");
    return;
  }
  const undated = lines.filter((x) => !x.start_date).length;
  if (undated) {
    formError(`${plural(undated, "line")} at the end of the list need${undated === 1 ? "s" : ""} a date: click to add it.`);
    return;
  }
  const body = collect();
  if (!body.title) {
    formError("Title is needed.");
    return;
  }
  $("save").disabled = true;
  try {
    if (editingId === null) await api("POST", "/api/activities", body);
    else await api("PUT", `/api/activities/${editingId}`, body);
    await loadTrips();
    closeEditor();
  } catch (e) {
    formError(e.message);
  } finally {
    $("save").disabled = false;
  }
}

// ---------- AI fill ----------
// The server keeps only values found in the pasted text. Here the draft is added to the lines:
// title and notes fill only if empty; lines already on the trip are skipped; nothing is saved.

function setIfEmpty(name, value) {
  const input = tripField(name);
  if (value !== null && value !== undefined && input.value.trim() === "") input.value = value;
}

function mergeDraft(result) {
  const d = result.draft;
  setIfEmpty("title", d.title);
  setIfEmpty("notes", result.summary);
  if (tripField("notes").value) $("notes-box").open = true;

  const counts = { items: 0, skipped: 0 };
  // Places the AI found with dates become stay lines; people come from each line's "Who".
  // A cost without its own currency takes the one the AI found for the trip.
  const found = [...d.items, ...d.places.filter((p) => p.arrive_date).map(placeToLine)]
    .map((i) => (i.cost !== null && i.cost !== undefined && !i.currency ? { ...i, currency: d.currency } : i));
  if (!applyOpenLine()) openUid = null;
  const have = new Set(lines.map(itemKey));
  for (const item of found) {
    if (have.has(itemKey(item))) {
      counts.skipped += 1;
      continue;
    }
    const added = withUid(item);
    lines.push(added);
    flashUids.add(added.uid);
    have.add(itemKey(item));
    counts.items += 1;
  }
  renderLines();
  return counts;
}

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function showAiResult(result, counts) {
  const box = $("ai-result");
  const added = [counts.items && plural(counts.items, "itinerary line")].filter(Boolean);
  const parts = [el("p", { textContent: added.length
    ? `Added ${added.join(", ")}. Check them in the list on the right, then Save.`
    : "Nothing new found to add." })];
  if (counts.skipped) parts.push(el("p", { className: "muted", textContent: `Skipped ${plural(counts.skipped, "line")} already on this activity.` }));
  if (result.years_guessed) parts.push(el("p", { className: "muted", textContent: "The text had no year for some dates; check the years." }));
  if (result.dropped.length) {
    parts.push(el("details", {},
      el("summary", { textContent: `Left out ${plural(result.dropped.length, "value")} not found in your text` }),
      el("ul", {}, ...result.dropped.map((x) => el("li", { textContent: x })))));
  }
  box.replaceChildren(...parts);
  show(box, true);
}

// ---------- AI from a picture: step 1 turns it into text in the AI box ----------

const PICTURE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
const PICTURE_MAX_BYTES = 3_500_000;
const PICTURE_MAX_SIDE = 2400;   // larger photos are shrunk before sending; text stays readable

// Shrinks a large photo to a JPEG; small pictures are sent as they are.
async function preparePicture(file) {
  if (!PICTURE_TYPES.includes(file.type)) throw new Error("Only PNG, JPEG, GIF or WebP pictures can be read.");
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, PICTURE_MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size <= PICTURE_MAX_BYTES) return file;
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.9));
  if (!blob || blob.size > PICTURE_MAX_BYTES) throw new Error("The picture is too large. Use a smaller one.");
  return blob;
}

const toBase64 = (blob) => new Promise((done, fail) => {
  const reader = new FileReader();
  reader.onload = () => done(String(reader.result).split(",", 2)[1]);
  reader.onerror = () => fail(new Error("The picture couldn't be read. Try another file."));
  reader.readAsDataURL(blob);
});

async function readPicture(file) {
  if (!file || !aiEnabled) return;
  const button = $("ai-picture-button");
  button.disabled = true;
  button.textContent = "Reading picture…";
  show($("form-error"), false);
  try {
    const picture = await preparePicture(file);
    const data = await toBase64(picture);
    const result = await api("POST", "/api/activities/transcribe", { media_type: picture.type, data });
    const box = $("ai-text");
    box.value = [box.value.trim(), result.text].filter(Boolean).join("\n\n");
    $("ai-result").replaceChildren(el("p", {
      textContent: "The text from the picture is in the box above. Check it and correct anything "
        + "misread (look for [unclear]), then press Read text with AI." }));
    show($("ai-result"), true);
    box.focus();
  } catch (e) {
    formError(e.message);
  } finally {
    button.disabled = !aiEnabled;
    button.textContent = "Add picture";
    $("ai-picture").value = "";
  }
}

async function readWithAI() {
  const text = $("ai-text").value.trim();
  if (!text) return;
  const button = $("ai-read");
  button.disabled = true;
  button.textContent = "Reading…";
  show($("form-error"), false);
  try {
    // Dates without a year are placed near this trip's first day (today for a new trip).
    const reference = lineSpan(lines)[0];
    const result = await api("POST", "/api/activities/extract", { text, reference_date: reference });
    showAiResult(result, mergeDraft(result));
  } catch (e) {
    formError(e.message);
  } finally {
    button.disabled = false;
    button.textContent = "Read text with AI";
  }
}

function formError(message) {
  $("form-error").textContent = message;
  show($("form-error"), true);
}

function notice(message) {
  $("notice").textContent = message;
  show($("notice"), true);
}

// ---------- Start ----------

async function showHealth() {
  try {
    const data = await api("GET", "/api/health");
    $("health").textContent = data.database === "configured"
      ? `Server ok, database schema ${data.schema}`
      : "Server ok, no database configured yet";
  } catch {
    $("health").textContent = "Server not reachable";
  }
}

async function start() {
  $("add-trip").addEventListener("click", () => openEditor());
  $("cancel").addEventListener("click", leaveEditor);
  $("home").addEventListener("click", goHome);
  $("trip-form").addEventListener("submit", save);
  $("add-line").addEventListener("click", addNewLine);
  $("clear-line").addEventListener("click", () => resetNewLine());
  // Enter in a line's fields adds it (left) or finishes it (right), instead of saving the trip.
  $("trip-form").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    if ($("new-line").contains(e.target)) {
      e.preventDefault();
      addNewLine();
    } else if (e.target.closest("li.editing")) {
      e.preventDefault();
      if (applyOpenLine()) renderLines();
    }
  });
  $("ai-read").addEventListener("click", readWithAI);
  $("ai-picture-button").addEventListener("click", () => $("ai-picture").click());
  $("ai-picture").addEventListener("change", () => readPicture($("ai-picture").files[0]));
  // A screenshot pasted into the AI box is read as a picture.
  $("ai-text").addEventListener("paste", (e) => {
    const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
    if (!item) return;
    e.preventDefault();
    readPicture(item.getAsFile());
  });
  $("tab-trips").addEventListener("click", () => showView("trips"));
  $("tab-calendar").addEventListener("click", () => showView("calendar"));
  $("cal-person").addEventListener("change", renderCalendar);
  $("cal-booking").addEventListener("change", renderCalendar);
  $("cal-type").addEventListener("change", renderCalendar);
  for (const sel of [$("list-type"), $("cal-type"), tripField("type")]) fillTypeSelect(sel);
  $("cal-type").append(el("option", { value: "occasion", textContent: "Birthdays and anniversaries" }));
  $("tab-occasions").addEventListener("click", () => showView("occasions"));
  $("list-type").addEventListener("change", renderLists);
  // Changing the type changes the new line's starting kind, if nothing was typed in it yet.
  tripField("type").addEventListener("change", () => {
    if (!newLineTyped()) resetNewLine();
  });
  $("cal-expand").addEventListener("click", () => setAllMonths(true));
  $("cal-collapse").addEventListener("click", () => setAllMonths(false));
  showHealth();
  $("who").textContent = "Loading…";

  try {
    const me = await api("GET", "/api/me");
    $("who").textContent = `Signed in as ${me.name}`;
    aiEnabled = me.ai_enabled;
    setUpOccasions();
    await loadOccasions();   // before the trips, so the calendar has them when it is drawn
    await loadTrips();
    show($("tabs"), true);
    showView(viewFromHash());
  } catch (e) {
    notice(e.status === 401
      ? "Not signed in. Sign-in isn't set up yet; for a local test run, set DEV_USER_EMAIL in backend/.env."
      : e.message);
  }
}

start();
