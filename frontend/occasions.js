// Activity tracker: birthdays and anniversaries (entered once, shown every year).
// Loaded before app.js; uses its helpers (el, $, show, api, fmtDay, plural, fold ...) only when
// called, after both files have loaded. Data goes on the page only through textContent / el().

let occasions = [];      // what /api/occasions returned
let openOccasion = null; // id of the one open for editing, or null

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];
const CIRCLE_LABEL = { family: "Family", friend: "Friend", other: "Other" };
const OCC_KIND_LABEL = { birthday: "Birthday", anniversary: "Anniversary", other: "Other" };

const isLeap = (y) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

// The occasion's date in a given year (Feb 29 falls on Feb 28 in other years), as "YYYY-MM-DD".
function occasionIn(o, year) {
  const day = o.month === 2 && o.day === 29 && !isLeap(year) ? 28 : o.day;
  return `${year}-${String(o.month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

// The next date on or after `fromIso` (today by default).
function nextOccasion(o, fromIso = isoDay(new Date())) {
  const year = Number(fromIso.slice(0, 4));
  const thisYear = occasionIn(o, year);
  return thisYear >= fromIso ? thisYear : occasionIn(o, year + 1);
}

function daysFromToday(iso) {
  const today = toDate(isoDay(new Date()));
  return Math.round((toDate(iso) - today) / 86_400_000);
}

// "birthday, turns 42" / "anniversary, 25 years" / "birthday"
function occasionWhat(o, onIso) {
  const what = o.kind === "other" ? "" : o.kind;
  if (!o.year) return what;
  const n = Number(onIso.slice(0, 4)) - o.year;
  if (n <= 0) return what;
  const age = o.kind === "birthday" ? `turns ${n}` : `${n} ${n === 1 ? "year" : "years"}`;
  return [what, age].filter(Boolean).join(", ");
}

const inDays = (n) => (n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`);

// ---------- Loading and the places that show them ----------

async function loadOccasions() {
  occasions = await api("GET", "/api/occasions");
  renderOccasions();
  renderComingUp();
}

// Calendar lines for the next 12 months (app.js adds them to its entries).
function occasionEntries(fromIso, toIso) {
  return occasions.map((o) => {
    const date = nextOccasion(o, fromIso);
    if (date > toIso) return null;
    return { date, end: null, who: [], order: 0, time: "", seq: 0, day: fmtDay(date),
      text: [o.name, occasionWhat(o, date)].filter(Boolean).join(": "), status: null,
      trip: o.circle === "friend" ? "Friends" : CIRCLE_LABEL[o.circle], type: "occasion", people: [] };
  }).filter(Boolean);
}

// The strip on the Activities tab: the next 30 days, soonest first.
function renderComingUp() {
  const soon = occasions.map((o) => ({ o, date: nextOccasion(o) }))
    .map((x) => ({ ...x, days: daysFromToday(x.date) }))
    .filter((x) => x.days <= 30)
    .sort((a, b) => a.days - b.days || a.o.name.localeCompare(b.o.name));
  $("coming-up-list").replaceChildren(...soon.map(({ o, date, days }) => el("li", {},
    el("strong", { textContent: o.name }),
    occasionWhat(o, date) ? ` – ${occasionWhat(o, date)}` : "",
    el("span", { className: "soon", textContent: ` · ${fmtDay(date)} (${inDays(days)})` }))));
  show($("coming-up"), soon.length > 0);
}

// ---------- The Birthdays tab ----------

function occasionForm(o = {}) {
  const months = el("select", { name: "month" },
    ...MONTHS.map((m, i) => el("option", { value: String(i + 1), textContent: m, selected: o.month === i + 1 })));
  return el("div", { className: "row" },
    field("Name", el("input", { name: "name", maxLength: 100, value: o.name || "", placeholder: "Anu" })),
    field("Kind", select("kind", OCC_KIND_LABEL, o.kind || "birthday")),
    field("Month", months),
    field("Day", el("input", { type: "number", name: "day", min: 1, max: 31, value: o.day ?? "" })),
    field("Year (optional)", el("input", { type: "number", name: "year", min: 1900, max: 2100, value: o.year ?? "" })),
    field("Family or friend", select("circle", CIRCLE_LABEL, o.circle || "family")),
    field("Notes", el("input", { name: "notes", maxLength: 500, value: o.notes || "" }), "wide"),
    el("label", { className: "check" },
      el("input", { type: "checkbox", name: "private", checked: o.visibility === "private" }), " Private (only me)"));
}

// Reads an occasion form: { item } or { error }.
function readOccasion(form) {
  const name = val(form, "name");
  const month = Number(val(form, "month"));
  const day = Number(val(form, "day"));
  const year = val(form, "year") ? Number(val(form, "year")) : null;
  if (!name) return { error: "A name is needed." };
  if (!day) return { error: "A day is needed." };
  const check = new Date(year || 2000, month - 1, day);   // 2000: Feb 29 allowed without a year
  if (check.getMonth() !== month - 1 || check.getDate() !== day) return { error: "That date doesn't exist." };
  if (year !== null && (year < 1900 || year > 2100)) return { error: "The year looks wrong." };
  return { item: { name, kind: val(form, "kind"), circle: val(form, "circle"), month, day, year,
    notes: val(form, "notes"), visibility: form.querySelector('[name="private"]').checked ? "private" : "family" } };
}

function occasionError(box, message) {
  box.textContent = message;
  show(box, Boolean(message));
}

function renderOccasions() {
  const circle = $("occ-circle").value;
  const shown = occasions.filter((o) => !circle || o.circle === circle)
    .map((o) => ({ o, date: nextOccasion(o) }))
    .sort((a, b) => a.date.localeCompare(b.date) || a.o.name.localeCompare(b.o.name));
  $("occ-list").replaceChildren(...shown.map(({ o, date }) => {
    if (o.id === openOccasion) return occasionEditItem(o);
    const parts = [el("strong", { className: "day", textContent: fmtDay(date) }),
      ` – ${[o.name, occasionWhat(o, date)].filter(Boolean).join(": ")}`,
      el("span", { className: "soon", textContent: ` (${inDays(daysFromToday(date))})` }),
      el("span", { className: "tag", textContent: CIRCLE_LABEL[o.circle] })];
    if (o.visibility === "private") parts.push(el("span", { className: "tag", textContent: "Private" }));
    if (o.notes) parts.push(el("span", { className: "soon", textContent: ` · ${o.notes}` }));
    if (!o.is_owner) {
      parts.push(el("span", { className: "soon", textContent: ` · added by ${o.owner_name}` }));
      return el("li", { className: "readonly" }, ...parts);
    }
    const button = el("button", { type: "button", className: "line-button" }, ...parts);
    button.addEventListener("click", () => { openOccasion = o.id; renderOccasions(); });
    return el("li", {}, button);
  }));
  $("occ-title").textContent = shown.length ? `All (${shown.length})` : "All";
  show($("occ-empty"), shown.length === 0);
}

function occasionEditItem(o) {
  const form = occasionForm(o);
  const error = el("p", { className: "error hidden", role: "alert" });
  const saveBtn = el("button", { type: "button", className: "btn", textContent: "Save" });
  const cancel = el("button", { type: "button", className: "btn-secondary", textContent: "Cancel" });
  const del = el("button", { type: "button", className: "btn-danger", textContent: "Delete" });
  saveBtn.addEventListener("click", async () => {
    const { item, error: problem } = readOccasion(form);
    if (problem) return occasionError(error, problem);
    try {
      await api("PUT", `/api/occasions/${o.id}`, item);
      openOccasion = null;
      await afterOccasionChange();
    } catch (e) {
      occasionError(error, e.message);
    }
  });
  cancel.addEventListener("click", () => { openOccasion = null; renderOccasions(); });
  del.addEventListener("click", async () => {
    if (!confirm(`Delete "${o.name}"? This can't be undone.`)) return;
    try {
      await api("DELETE", `/api/occasions/${o.id}`);
      openOccasion = null;
      await afterOccasionChange();
    } catch (e) {
      occasionError(error, e.message);
    }
  });
  return el("li", { className: "editing" }, form, error,
    el("div", { className: "item-actions" }, saveBtn, cancel, del));
}

async function afterOccasionChange() {
  await loadOccasions();
  renderCalendar();
}

async function addOccasions(items) {
  await api("POST", "/api/occasions", { items });
  await afterOccasionChange();
}

async function addOccasionByHand() {
  const { item, error } = readOccasion($("occ-new"));
  occasionError($("occ-new-error"), error || "");
  if (error) return;
  try {
    await addOccasions([item]);
    $("occ-new").replaceChildren(occasionForm());
    $("occ-new").querySelector('[name="name"]').focus();
  } catch (e) {
    occasionError($("occ-new-error"), e.message);
  }
}

// ---------- AI: read a pasted list, check it, then add the chosen ones ----------

async function readOccasionsWithAI() {
  const text = $("occ-ai-text").value.trim();
  if (!text) return;
  occasionError($("occ-new-error"), "");
  const button = $("occ-ai-read");
  button.disabled = true;
  button.textContent = "Reading…";
  try {
    const result = await api("POST", "/api/occasions/extract", { text });
    showOccasionReview(result);
  } catch (e) {
    occasionError($("occ-new-error"), e.message);
  } finally {
    button.disabled = !aiEnabled;
    button.textContent = "Read list with AI";
  }
}

function showOccasionReview(result) {
  const box = $("occ-review");
  const have = new Set(occasions.map((o) => `${fold(o.name)}|${o.month}|${o.day}`));
  const seen = new Set();   // the same name and date twice in the pasted list: keep the first
  const rows = result.items.map((d) => {
    const key = `${fold(d.name)}|${d.month}|${d.day}`;
    const already = have.has(key);
    const repeat = !already && seen.has(key);
    seen.add(key);
    const pick = el("input", { type: "checkbox", checked: !already && !repeat });
    const circle = select("circle", CIRCLE_LABEL, d.circle);
    const date = `${MONTHS[d.month - 1].slice(0, 3)} ${d.day}${d.year ? `, ${d.year}` : ""}`;
    const label = el("label", { className: "check" }, pick,
      ` ${d.name} – ${date}${d.kind === "anniversary" ? " (anniversary)" : ""}`);
    const row = el("div", { className: "occ-review-row" }, label, circle,
      already ? el("span", { className: "soon", textContent: "already in your list" })
        : repeat ? el("span", { className: "soon", textContent: "repeated above" }) : null);
    return { row, pick, circle, d };
  });
  const addBtn = el("button", { type: "button", className: "btn", textContent: "Add selected" });
  addBtn.addEventListener("click", async () => {
    const items = rows.filter((r) => r.pick.checked)
      .map((r) => ({ name: r.d.name, kind: r.d.kind, month: r.d.month, day: r.d.day, year: r.d.year,
        circle: r.circle.value }));
    if (!items.length) return;
    occasionError($("occ-new-error"), "");
    addBtn.disabled = true;
    try {
      await addOccasions(items);
      box.replaceChildren(el("p", { textContent: `Added ${plural(items.length, "date")}.` }));
      $("occ-ai-text").value = "";
    } catch (e) {
      occasionError($("occ-new-error"), e.message);
      addBtn.disabled = false;
    }
  });
  const parts = [el("p", { textContent: rows.length
    ? `Found ${plural(rows.length, "date")}. Untick any you don't want, set family or friend, then add.`
    : "No birthdays or anniversaries found in the text." }),
  ...rows.map((r) => r.row)];
  if (rows.length) parts.push(el("div", { className: "item-actions" }, addBtn));
  if (result.dropped.length) {
    parts.push(el("details", {},
      el("summary", { textContent: `Left out ${plural(result.dropped.length, "value")} not found in your text` }),
      el("ul", {}, ...result.dropped.map((x) => el("li", { textContent: x })))));
  }
  box.replaceChildren(...parts);
  show(box, true);
}

// Called once from app.js start().
function setUpOccasions() {
  $("occ-new").replaceChildren(occasionForm());
  $("occ-add").addEventListener("click", addOccasionByHand);
  $("occ-circle").addEventListener("change", renderOccasions);
  $("occ-ai-read").addEventListener("click", readOccasionsWithAI);
  $("occ-ai-read").disabled = !aiEnabled;
  $("occ-ai-text").disabled = !aiEnabled;
  show($("occ-ai-off"), !aiEnabled);
  $("occ-new").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.tagName === "INPUT") {
      e.preventDefault();
      addOccasionByHand();
    }
  });
}
