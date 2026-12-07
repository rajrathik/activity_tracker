"""Request and response shapes. Input models cap every length and range and reject unknown fields."""
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Status = Literal["planned", "done", "cancelled"]
ActivityType = Literal["travel", "work", "health", "family", "social", "home", "exercise", "reading", "other"]
Visibility = Literal["family", "private"]
ItemKind = Literal["flight", "train", "bus", "car", "ferry", "hotel", "event", "note", "other"]
Booking = Literal["booked", "to_book", "cancelled", "none"]

Money = Annotated[Decimal, Field(ge=0, le=10_000_000, max_digits=12, decimal_places=2)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _check_order(start, end, label: str) -> None:
    if start and end and end < start:
        raise ValueError(f"{label}: end is before start")


class PlaceIn(_In):
    city: str = Field(min_length=1, max_length=100)
    country: str | None = Field(None, max_length=100)
    arrive_date: date | None = None
    leave_date: date | None = None

    @model_validator(mode="after")
    def _dates(self):
        _check_order(self.arrive_date, self.leave_date, "Place")
        return self


class PersonIn(_In):
    name: str = Field(min_length=1, max_length=100)


class ItemIn(_In):
    """One itinerary line. Dates/times are local to the place. Empty `who` = everyone."""
    kind: ItemKind
    start_date: date
    start_time: time | None = None
    end_date: date | None = None
    end_time: time | None = None
    from_place: str | None = Field(None, max_length=120)
    to_place: str | None = Field(None, max_length=120)
    provider: str | None = Field(None, max_length=100)
    number: str | None = Field(None, max_length=40)
    confirmation: str | None = Field(None, max_length=100)
    details: str | None = Field(None, max_length=1000)
    booking: Booking = "booked"
    cost: Money | None = None
    currency: Currency | None = None
    who: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _dates(self):
        _check_order(self.start_date, self.end_date, "Itinerary")
        return self


class TripIn(_In):
    """An activity of any type (the name stays from when only trips existed)."""
    type: ActivityType = "travel"
    title: str = Field(min_length=1, max_length=200)
    status: Status = "planned"
    visibility: Visibility = "family"
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = Field(None, max_length=5000)
    budget: Money | None = None
    actual_cost: Money | None = None
    currency: Currency | None = None
    places: list[PlaceIn] = Field(default_factory=list, max_length=30)
    people: list[PersonIn] = Field(default_factory=list, max_length=30)
    items: list[ItemIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _check(self):
        _check_order(self.start_date, self.end_date, "Trip")
        names = [p.name.casefold() for p in self.people]
        if len(names) != len(set(names)):
            raise ValueError("People: each name can appear only once")
        for item in self.items:
            for who in item.who:
                if who.casefold() not in names:
                    raise ValueError(f"Itinerary: '{who}' is not in People")
        return self


class OccasionIn(_In):
    """A birthday or anniversary, entered once and shown every year."""
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["birthday", "anniversary", "other"] = "birthday"
    circle: Literal["family", "friend", "other"] = "family"
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    year: int | None = Field(None, ge=1900, le=2100)
    notes: str | None = Field(None, max_length=500)
    visibility: Visibility = "family"

    @model_validator(mode="after")
    def _real_date(self):
        try:  # 2000 is a leap year, so Feb 29 is allowed when the year isn't known
            date(self.year or 2000, self.month, self.day)
        except ValueError:
            raise ValueError("Not a real date")
        return self


class OccasionsIn(_In):
    """Add one or many at once (a pasted list read by the AI can have dozens)."""
    items: list[OccasionIn] = Field(min_length=1, max_length=200)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PlaceOut(_Out):
    seq: int
    city: str
    country: str | None
    arrive_date: date | None
    leave_date: date | None


class PersonOut(_Out):
    name: str


class ItemOut(BaseModel):
    kind: str
    start_date: date
    start_time: time | None
    end_date: date | None
    end_time: time | None
    from_place: str | None
    to_place: str | None
    provider: str | None
    number: str | None
    confirmation: str | None
    details: str | None
    booking: str
    cost: Decimal | None
    currency: str | None
    who: list[str]


class TripOut(_Out):
    id: int
    type: str
    title: str
    status: str
    visibility: str
    start_date: date | None
    end_date: date | None
    notes: str | None
    budget: Decimal | None
    actual_cost: Decimal | None
    currency: str | None
    owner_name: str
    is_owner: bool
    places: list[PlaceOut]
    people: list[PersonOut]
    items: list[ItemOut]


class TripLists(BaseModel):
    upcoming: list[TripOut]
    past: list[TripOut]


class ExtractIn(_In):
    text: str = Field(min_length=1, max_length=20_000)
    # Dates without a year are placed on or after this (the trip's start when editing; else today).
    reference_date: date | None = None


ImageType = Literal["image/png", "image/jpeg", "image/gif", "image/webp"]


class TranscribeIn(_In):
    """One picture, base64-encoded (at most 3.75 MB before encoding)."""
    media_type: ImageType
    data: str = Field(min_length=1, max_length=5_000_000)


class TranscribeOut(BaseModel):
    text: str


class ExtractOut(BaseModel):
    """A draft for the trip form; nothing is saved."""
    draft: dict
    summary: str
    dropped: list[str]
    years_guessed: bool


class Me(BaseModel):
    name: str
    email: str
    ai_enabled: bool = False


class OccasionOut(_Out):
    id: int
    name: str
    kind: str
    circle: str
    month: int
    day: int
    year: int | None
    notes: str | None
    visibility: str
    owner_name: str
    is_owner: bool


class OccasionExtractOut(BaseModel):
    """Draft occasions from pasted text; nothing is saved."""
    items: list[dict]
    dropped: list[str]
