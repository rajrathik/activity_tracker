"""Database reads and writes for activities.

All reads go through visible_activities(): family items plus the user's own private ones.
Changes go through owned_trip(): only the owner may edit or delete.
"""
from datetime import date, time

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Activity, ActivityPerson, ItineraryItem, Occasion, TripPlace, User
from app.schemas import ItemIn, ItemOut, OccasionIn, OccasionOut, TripIn, TripLists, TripOut

_TRIP_FIELDS = ("type", "title", "status", "visibility", "start_date", "end_date", "notes",
                "budget", "actual_cost", "currency")


def visible_activities(user: User) -> Select:
    """The one place that decides what a user may see."""
    return select(Activity).where(
        or_(Activity.visibility == "family", Activity.owner_id == user.id))


def visible_occasions(user: User) -> Select:
    """Same rule for birthdays and anniversaries: family ones plus the user's own private ones."""
    return select(Occasion).where(
        or_(Occasion.visibility == "family", Occasion.owner_id == user.id))


def _trips(user: User) -> Select:
    return visible_activities(user).options(
        selectinload(Activity.owner), selectinload(Activity.places),
        selectinload(Activity.people),
        selectinload(Activity.items).selectinload(ItineraryItem.people))


def to_out(trip: Activity, user: User) -> TripOut:
    data = {f: getattr(trip, f) for f in ("id",) + _TRIP_FIELDS}
    data.update(owner_name=trip.owner.name, is_owner=trip.owner_id == user.id,
                places=trip.places, people=trip.people,
                items=[_item_out(i) for i in trip.items])
    return TripOut.model_validate(data)


_ITEM_FIELDS = tuple(f for f in ItemIn.model_fields if f != "who")


def _item_out(item: ItineraryItem) -> ItemOut:
    data = {f: getattr(item, f) for f in _ITEM_FIELDS}
    return ItemOut(**data, who=[p.name for p in item.people])


def list_trips(db: Session, user: User) -> TripLists:
    trips = db.scalars(_trips(user)).all()
    upcoming = [t for t in trips if t.status == "planned"]
    past = [t for t in trips if t.status != "planned"]
    upcoming.sort(key=lambda t: (t.start_date is None, t.start_date or date.max, t.id))
    past.sort(key=lambda t: (t.start_date is None, -(t.start_date or date.min).toordinal(), -t.id))
    return TripLists(upcoming=[to_out(t, user) for t in upcoming],
                     past=[to_out(t, user) for t in past])


def visible_trip(db: Session, user: User, trip_id: int) -> Activity:
    trip = db.scalar(_trips(user).where(Activity.id == trip_id))
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def owned_trip(db: Session, user: User, trip_id: int) -> Activity:
    trip = visible_trip(db, user, trip_id)
    if trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the trip's owner can change it")
    return trip


def _item_order(item: ItemIn) -> tuple:
    """Itinerary order: by date; within a day, untimed lines (events, notes) first, then by time,
    and an untimed stay last, after the travel that leads to it."""
    return (item.start_date, _day_rank(item.kind, item.start_time), item.start_time or time.min)


def _day_rank(kind: str, start_time) -> int:
    if start_time is not None:
        return 1
    return 2 if kind == "hotel" else 0


def _apply(trip: Activity, data: TripIn) -> None:
    for field in _TRIP_FIELDS:
        setattr(trip, field, getattr(data, field))
    trip.places = [TripPlace(seq=i, **p.model_dump()) for i, p in enumerate(data.places, 1)]
    trip.people = [ActivityPerson(**p.model_dump()) for p in data.people]
    by_name = {p.name.casefold(): p for p in trip.people}
    items = sorted(data.items, key=_item_order)  # stable: same-time lines keep their order
    trip.items = [
        ItineraryItem(seq=i, **item.model_dump(exclude={"who"}),
                      people=[by_name[w] for w in dict.fromkeys(n.casefold() for n in item.who)])
        for i, item in enumerate(items, 1)
    ]


def create_trip(db: Session, user: User, data: TripIn) -> TripOut:
    trip = Activity(owner_id=user.id)
    _apply(trip, data)
    db.add(trip)
    db.commit()
    return to_out(visible_trip(db, user, trip.id), user)


def update_trip(db: Session, user: User, trip_id: int, data: TripIn) -> TripOut:
    trip = owned_trip(db, user, trip_id)
    _apply(trip, data)
    db.commit()
    db.expire_all()
    return to_out(visible_trip(db, user, trip_id), user)


def delete_trip(db: Session, user: User, trip_id: int) -> None:
    db.delete(owned_trip(db, user, trip_id))
    db.commit()


# ---------- Birthdays and anniversaries ----------

def _occasion_out(o: Occasion, user: User) -> OccasionOut:
    return OccasionOut(id=o.id, name=o.name, kind=o.kind, circle=o.circle, month=o.month, day=o.day,
                       year=o.year, notes=o.notes, visibility=o.visibility,
                       owner_name=o.owner.name, is_owner=o.owner_id == user.id)


def list_occasions(db: Session, user: User) -> list[OccasionOut]:
    rows = db.scalars(visible_occasions(user).options(selectinload(Occasion.owner))
                      .order_by(Occasion.month, Occasion.day, Occasion.name))
    return [_occasion_out(o, user) for o in rows]


def _owned_occasion(db: Session, user: User, occasion_id: int) -> Occasion:
    o = db.scalar(visible_occasions(user).where(Occasion.id == occasion_id))
    if o is None:
        raise HTTPException(status_code=404, detail="Not found")
    if o.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the person who added it can change it")
    return o


def add_occasions(db: Session, user: User, items: list[OccasionIn]) -> list[OccasionOut]:
    rows = [Occasion(owner_id=user.id, **i.model_dump()) for i in items]
    db.add_all(rows)
    db.commit()
    return [_occasion_out(o, user) for o in rows]


def update_occasion(db: Session, user: User, occasion_id: int, data: OccasionIn) -> OccasionOut:
    o = _owned_occasion(db, user, occasion_id)
    for field, value in data.model_dump().items():
        setattr(o, field, value)
    db.commit()
    return _occasion_out(o, user)


def delete_occasion(db: Session, user: User, occasion_id: int) -> None:
    db.delete(_owned_occasion(db, user, occasion_id))
    db.commit()
