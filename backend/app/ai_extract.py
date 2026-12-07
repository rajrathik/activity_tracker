"""AI trip entry: turn pasted or typed text into a DRAFT trip. Nothing here touches the database.

1. The prompt comes from backend/prompts/trip_extract.md (read on every call, never in code).
2. Claude returns a fixed shape (AITrip); every value carries the exact words it came from.
3. ground() keeps a value only if its evidence (and, for text values, the value itself) is found
   in the user's text, and converts it to the shape the trip form and TripIn use.
The pasted text is not stored or logged.
"""
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.config import AI_MODEL

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "trip_extract.md"


# ---------- What the model returns ----------

class Val(BaseModel):
    value: str = Field(description="The value, as described in the instructions.")
    evidence: str = Field(description="Exact words copied from the text that this value came from.")


class AIPerson(BaseModel):
    name: Val


class AIPlace(BaseModel):
    city: Val
    country: Val | None = None
    arrive_date: Val | None = None
    leave_date: Val | None = None


class AIItem(BaseModel):
    kind: Literal["flight", "train", "bus", "car", "ferry", "hotel", "event", "note", "other"]
    booking: Literal["booked", "to_book", "none"] = "booked"
    start_date: Val | None = None
    start_time: Val | None = None
    end_date: Val | None = None
    end_time: Val | None = None
    from_place: Val | None = None
    to_place: Val | None = None
    provider: Val | None = None
    number: Val | None = None
    confirmation: Val | None = None
    details: Val | None = None
    cost: Val | None = None
    currency: Val | None = None
    who: list[Val] = []


class AITrip(BaseModel):
    title: str
    summary: str
    start_date: Val | None = None
    end_date: Val | None = None
    budget: Val | None = None
    currency: Val | None = None
    people: list[AIPerson] = []
    places: list[AIPlace] = []
    items: list[AIItem] = []


# What is sent to the API as the answer's shape. Structured output refuses schemas with many
# optional or "value or null" fields ("Schema is too complex"), so every field here is required
# and "not given" is a blank value. from_wire() turns blanks back into None for AITrip.

class WireVal(BaseModel):
    value: str = Field(description="The value, as described in the instructions; empty if the text doesn't give it.")
    evidence: str = Field(description="Exact words copied from the text that this value came from; empty if value is empty.")


class WirePerson(BaseModel):
    name: WireVal


class WirePlace(BaseModel):
    city: WireVal
    country: WireVal
    arrive_date: WireVal
    leave_date: WireVal


class WireItem(BaseModel):
    kind: Literal["flight", "train", "bus", "car", "ferry", "hotel", "event", "note", "other"]
    booking: Literal["booked", "to_book", "none"]
    start_date: WireVal
    start_time: WireVal
    end_date: WireVal
    end_time: WireVal
    from_place: WireVal
    to_place: WireVal
    provider: WireVal
    number: WireVal
    confirmation: WireVal
    details: WireVal
    cost: WireVal
    currency: WireVal
    who: list[WireVal]


class WireTrip(BaseModel):
    title: str
    summary: str
    start_date: WireVal
    end_date: WireVal
    budget: WireVal
    currency: WireVal
    people: list[WirePerson]
    places: list[WirePlace]
    items: list[WireItem]


def _blank_to_none(x):
    """A {value, evidence} pair with an empty value becomes None; lists drop such entries."""
    if isinstance(x, dict):
        if set(x) == {"value", "evidence"}:
            return x if x["value"].strip() else None
        return {k: _blank_to_none(v) for k, v in x.items()}
    if isinstance(x, list):
        return [y for y in map(_blank_to_none, x) if y is not None]
    return x


def from_wire(wire: WireTrip) -> AITrip:
    data = _blank_to_none(wire.model_dump())
    data["people"] = [p for p in data["people"] if p["name"]]   # a person or place needs its name
    data["places"] = [p for p in data["places"] if p["city"]]
    return AITrip.model_validate(data)


class ExtractError(Exception):
    """A plain message that is safe to show the user."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ---------- Calling Claude ----------

def call_model(text: str) -> AITrip:
    """One Claude call. Replaced by a fake in tests; never called from tests."""
    import anthropic

    safe = text.replace("</trip_text>", "</ trip_text>")
    client = anthropic.Anthropic(timeout=120.0)
    try:
        response = client.beta.messages.parse(
            model=AI_MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if the model declines, the API retries on a fallback model
            system=PROMPT_FILE.read_text(encoding="utf-8"),
            messages=[{"role": "user", "content": f"<trip_text>\n{safe}\n</trip_text>"}],
            output_format=WireTrip,
        )
    except anthropic.AuthenticationError:
        raise ExtractError("The AI key isn't valid. Check ANTHROPIC_API_KEY.", 503)
    except anthropic.RateLimitError:
        raise ExtractError("The AI service is busy. Try again in a minute.", 429)
    except (anthropic.APIConnectionError, anthropic.APIStatusError):
        raise ExtractError("The AI service couldn't be reached. Try again.", 502)

    if response.stop_reason == "refusal":
        raise ExtractError("The AI couldn't read this text. Enter the trip by hand.", 422)
    if response.stop_reason == "max_tokens":
        raise ExtractError("The text is too long to read in one go. Paste a shorter part.", 422)
    if response.parsed_output is None:
        raise ExtractError("The AI's answer couldn't be read. Try again.", 502)
    return from_wire(response.parsed_output)


# ---------- Grounding: keep only what the text supports ----------

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
_QUOTES = {ord("‘"): "'", ord("’"): "'", ord("“"): '"', ord("”"): '"'}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate(_DASHES).translate(_QUOTES).casefold()
    return re.sub(r"\s+", " ", s).strip()


class Grounder:
    def __init__(self, text: str, today: date):
        self.text = norm(text)
        self.today = today
        self.dropped: list[str] = []
        self.years_guessed = False

    def _found(self, val: Val | None, label: str, value_in_text: bool) -> str | None:
        if val is None or not val.value.strip():
            return None
        value = val.value.strip()
        ok = bool(val.evidence.strip()) and norm(val.evidence) in self.text
        if ok and value_in_text:
            ok = norm(value) in self.text
        if not ok:
            self.dropped.append(f"{label}: “{value}”")
            return None
        return value

    def text_value(self, val, label, max_len):
        value = self._found(val, label, value_in_text=True)
        return value[:max_len] if value else None

    def date_value(self, val, label):
        value = self._found(val, label, value_in_text=False)
        if not value:
            return None
        m = re.fullmatch(r"(?:(\d{4})-)?(\d{1,2})-(\d{1,2})", value)
        try:
            if not m:
                raise ValueError
            year, month, day = m.group(1), int(m.group(2)), int(m.group(3))
            if year:
                return date(int(year), month, day).isoformat()
            # No year in the text: the next such date, allowing for trips that started recently.
            self.years_guessed = True
            guess = date(self.today.year, month, day)
            if guess < self.today - timedelta(days=60):
                guess = date(self.today.year + 1, month, day)
            return guess.isoformat()
        except ValueError:
            self.dropped.append(f"{label}: “{value}” (not a date)")
            return None

    def time_value(self, val, label):
        value = self._found(val, label, value_in_text=False)
        if not value:
            return None
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            self.dropped.append(f"{label}: “{value}” (not a time)")
            return None
        return f"{int(m.group(1)):02d}:{m.group(2)}"

    def money_value(self, val, label):
        value = self._found(val, label, value_in_text=False)
        if not value:
            return None
        try:
            amount = Decimal(re.sub(r"[^\d.]", "", value))
        except InvalidOperation:
            amount = Decimal(-1)
        digits_in_text = re.sub(r"[,\s]", "", self.text)  # "$4,000" -> "$4000"
        if amount < 0 or amount > 10_000_000 or str(int(amount)) not in digits_in_text:
            self.dropped.append(f"{label}: “{value}”")
            return None
        return str(amount.quantize(Decimal("0.01")))

    def currency_value(self, val, label):
        value = self._found(val, label, value_in_text=False)
        if value and re.fullmatch(r"[A-Za-z]{3}", value):
            return value.upper()
        if value:
            self.dropped.append(f"{label}: “{value}” (not a currency code)")
        return None


def ground(ai: AITrip, text: str, today: date | None = None) -> dict:
    """Turn the model's answer into a draft trip (TripIn shape), keeping only grounded values."""
    g = Grounder(text, today or date.today())

    people, seen = [], set()
    for i, p in enumerate(ai.people, 1):
        name = g.text_value(p.name, f"Person {i}", 100)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            people.append({"name": name})

    places = []
    for i, p in enumerate(ai.places, 1):
        city = g.text_value(p.city, f"Place {i} city", 100)
        if not city:
            continue
        places.append({
            "city": city,
            "country": g.text_value(p.country, f"Place {i} country", 100),
            "arrive_date": g.date_value(p.arrive_date, f"Place {i} arrive"),
            "leave_date": g.date_value(p.leave_date, f"Place {i} leave"),
        })

    items = []
    for i, it in enumerate(ai.items, 1):
        label = f"Itinerary line {i}"
        who = []
        for w in it.who:
            name = g.text_value(w, f"{label} who", 100)
            if name and name.casefold() in seen and name.casefold() not in {x.casefold() for x in who}:
                who.append(next(p["name"] for p in people if p["name"].casefold() == name.casefold()))
        item = {
            "kind": it.kind,
            "booking": it.booking,
            "start_date": g.date_value(it.start_date, f"{label} date"),
            "start_time": g.time_value(it.start_time, f"{label} time"),
            "end_date": g.date_value(it.end_date, f"{label} end date"),
            "end_time": g.time_value(it.end_time, f"{label} end time"),
            "from_place": g.text_value(it.from_place, f"{label} from", 120),
            "to_place": g.text_value(it.to_place, f"{label} to", 120),
            "provider": g.text_value(it.provider, f"{label} provider", 100),
            "number": g.text_value(it.number, f"{label} number", 40),
            "confirmation": g.text_value(it.confirmation, f"{label} confirmation", 100),
            "details": g.text_value(it.details, f"{label} details", 1000),
            "cost": g.money_value(it.cost, f"{label} cost"),
            "currency": g.currency_value(it.currency, f"{label} currency"),
            "who": who,
        }
        if item["end_date"] and item["start_date"] and item["end_date"] < item["start_date"]:
            item["end_date"] = None
        if any(v for k, v in item.items() if k not in ("kind", "booking", "who")):
            items.append(item)

    start = g.date_value(ai.start_date, "Trip start")
    end = g.date_value(ai.end_date, "Trip end")
    dated = sorted(d for d in [*(x["start_date"] for x in items), *(p["arrive_date"] for p in places),
                               *(p["leave_date"] for p in places)] if d)
    draft = {
        "title": ai.title.strip()[:200],
        "status": "planned",
        "visibility": "family",
        "start_date": start or (dated[0] if dated else None),
        "end_date": end or (dated[-1] if dated else None),
        "notes": None,
        "budget": g.money_value(ai.budget, "Budget"),
        "actual_cost": None,
        "currency": g.currency_value(ai.currency, "Currency"),
        "places": places[:30],
        "people": people[:30],
        "items": items[:100],
    }
    if draft["start_date"] and draft["end_date"] and draft["end_date"] < draft["start_date"]:
        draft["end_date"] = None
    return {"draft": draft, "summary": ai.summary.strip()[:2000],
            "dropped": g.dropped, "years_guessed": g.years_guessed}


def extract(text: str, today: date | None = None) -> dict:
    return ground(call_model(text), text, today)
