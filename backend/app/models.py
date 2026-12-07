"""Tables.

Core (every activity type): users, activities, activity_people, itinerary_items (the dated
lines of any activity: a flight, a hotel stay, a doctor visit, a meeting), itinerary_item_people.
Travel only: trip_places (older stay entries; new stays are itinerary lines).

Itinerary dates and times are local to the place (wall-clock, no time zone): "8:16 PM in Charlotte"
is stored as 20:16 and shown as 8:16 PM.
"""
from datetime import date, datetime, time, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# Changing this list changes a CHECK constraint: existing schemas need a migration (backend/migrations).
ACTIVITY_TYPES = ("travel", "work", "health", "family", "social", "home", "exercise", "reading", "other")
STATUSES = ("planned", "done", "cancelled")
VISIBILITIES = ("family", "private")
ITEM_KINDS = ("flight", "train", "bus", "car", "ferry", "hotel", "event", "note", "other")
BOOKINGS = ("booked", "to_book", "cancelled", "none")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _in(column: str, values: tuple) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    """A family member allowed to sign in (Google or email code via Auth0)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    auth0_sub: Mapped[str | None] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Activity(Base):
    """One activity of any type: a trip ('travel'), a doctor visit ('health'), a board meeting
    ('work'), a birthday ('family') ... Its dated lines are itinerary_items."""

    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(_in("type", ACTIVITY_TYPES), name="ck_activities_type"),
        CheckConstraint(_in("status", STATUSES), name="ck_activities_status"),
        CheckConstraint(_in("visibility", VISIBILITIES), name="ck_activities_visibility"),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
                        name="ck_activities_dates"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    type: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="planned")
    visibility: Mapped[str] = mapped_column(String(20), default="family")
    start_date: Mapped[date | None] = mapped_column(Date, index=True)
    end_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    actual_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    owner: Mapped[User] = relationship()
    people: Mapped[list["ActivityPerson"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan", order_by="ActivityPerson.id")
    places: Mapped[list["TripPlace"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan", order_by="TripPlace.seq")
    items: Mapped[list["ItineraryItem"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan", order_by="ItineraryItem.seq")


class ActivityPerson(Base):
    """Who went or is going: a family user, or just a name."""

    __tablename__ = "activity_people"

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(100))

    activity: Mapped[Activity] = relationship(back_populates="people")


class TripPlace(Base):
    """A stay on a trip, in order (e.g. San Francisco Bay Area, Dec 23 - 25)."""

    __tablename__ = "trip_places"

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    city: Mapped[str] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    arrive_date: Mapped[date | None] = mapped_column(Date)
    leave_date: Mapped[date | None] = mapped_column(Date)

    activity: Mapped[Activity] = relationship(back_populates="places")


itinerary_item_people = Table(
    "itinerary_item_people",
    Base.metadata,
    Column("item_id", ForeignKey("itinerary_items.id", ondelete="CASCADE"), primary_key=True),
    Column("person_id", ForeignKey("activity_people.id", ondelete="CASCADE"), primary_key=True),
)


class ItineraryItem(Base):
    """One line of a trip's itinerary: a flight or train leg, a hotel stay, an event or a note.

    No people linked = everyone on the trip.
    """

    __tablename__ = "itinerary_items"
    __table_args__ = (
        CheckConstraint(_in("kind", ITEM_KINDS), name="ck_itinerary_items_kind"),
        CheckConstraint(_in("booking", BOOKINGS), name="ck_itinerary_items_booking"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_date: Mapped[date | None] = mapped_column(Date)
    end_time: Mapped[time | None] = mapped_column(Time)
    from_place: Mapped[str | None] = mapped_column(String(120))
    to_place: Mapped[str | None] = mapped_column(String(120))
    provider: Mapped[str | None] = mapped_column(String(100))
    number: Mapped[str | None] = mapped_column(String(40))
    confirmation: Mapped[str | None] = mapped_column(String(100))
    details: Mapped[str | None] = mapped_column(String(1000))
    booking: Mapped[str] = mapped_column(String(20), default="booked")
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))

    activity: Mapped[Activity] = relationship(back_populates="items")
    people: Mapped[list[ActivityPerson]] = relationship(
        secondary=itinerary_item_people, order_by="ActivityPerson.id")


OCCASION_KINDS = ("birthday", "anniversary", "other")
CIRCLES = ("family", "friend", "other")


class Occasion(Base):
    """A date that comes back every year: a birthday or anniversary of family or friends.
    Entered once; the calendar and "coming up" show it every year. The year is optional
    (it gives the age: "turns 42")."""

    __tablename__ = "occasions"
    __table_args__ = (
        CheckConstraint(_in("kind", OCCASION_KINDS), name="ck_occasions_kind"),
        CheckConstraint(_in("circle", CIRCLES), name="ck_occasions_circle"),
        CheckConstraint(_in("visibility", VISIBILITIES), name="ck_occasions_visibility"),
        CheckConstraint("month BETWEEN 1 AND 12 AND day BETWEEN 1 AND 31", name="ck_occasions_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), default="birthday")
    circle: Mapped[str] = mapped_column(String(20), default="family")
    month: Mapped[int] = mapped_column(Integer)
    day: Mapped[int] = mapped_column(Integer)
    year: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(500))
    visibility: Mapped[str] = mapped_column(String(20), default="family")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    owner: Mapped[User] = relationship()
