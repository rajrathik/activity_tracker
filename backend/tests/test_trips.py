"""Trips API: add, list, edit, delete, and who can see or change what."""
import pytest

from app.config import check_dev_user

TRIP = {
    "title": "Lisbon and Porto",
    "status": "planned",
    "start_date": "2027-05-01",
    "end_date": "2027-05-08",
    "budget": "2500.00",
    "currency": "USD",
    "places": [{"city": "Lisbon", "country": "Portugal"}, {"city": "Porto"}],
    "people": [{"name": "Anna"}, {"name": "Ben"}],
    "items": [
        {"kind": "hotel", "start_date": "2027-05-01", "start_time": "16:00",
         "end_date": "2027-05-04", "end_time": "11:00", "provider": "Hotel Lisboa",
         "confirmation": "H-77"},
        {"kind": "flight", "start_date": "2027-05-01", "start_time": "10:30", "end_time": "13:05",
         "from_place": "Chicago (ORD)", "to_place": "Lisbon (LIS)", "number": "TP 202",
         "confirmation": "ABC123", "who": ["Anna"]},
        {"kind": "train", "start_date": "2027-05-04", "booking": "to_book",
         "from_place": "Lisbon", "to_place": "Porto"},
    ],
}


def _add(client, **changes):
    r = client.post("/api/activities", json={**TRIP, **changes})
    assert r.status_code == 201, r.text
    return r.json()


def test_add_list_edit_delete(api):
    anna = api("anna")
    trip = _add(anna)
    assert trip["is_owner"] and trip["owner_name"] == "Anna"
    assert [p["city"] for p in trip["places"]] == ["Lisbon", "Porto"]
    assert trip["visibility"] == "family"

    lists = anna.get("/api/activities").json()
    assert [t["id"] for t in lists["upcoming"]] == [trip["id"]]
    assert lists["past"] == []

    changed = {**TRIP, "status": "done", "actual_cost": "2310.50",
               "places": [{"city": "Porto"}], "items": []}
    r = anna.put(f"/api/activities/{trip['id']}", json=changed)
    assert r.status_code == 200, r.text
    assert [p["city"] for p in r.json()["places"]] == ["Porto"]
    assert r.json()["items"] == []
    lists = anna.get("/api/activities").json()
    assert lists["upcoming"] == [] and [t["id"] for t in lists["past"]] == [trip["id"]]

    assert anna.delete(f"/api/activities/{trip['id']}").status_code == 204
    assert anna.get(f"/api/activities/{trip['id']}").status_code == 404


def test_upcoming_sorted_soonest_first(api):
    anna = api("anna")
    later = _add(anna, title="Later", start_date="2027-09-01", end_date=None)
    sooner = _add(anna, title="Sooner", start_date="2027-03-01", end_date=None)
    undated = _add(anna, title="Someday", start_date=None, end_date=None)
    ids = [t["id"] for t in anna.get("/api/activities").json()["upcoming"]]
    assert ids == [sooner["id"], later["id"], undated["id"]]


def test_family_trip_visible_but_not_editable_by_others(api):
    trip = _add(api("anna"))
    ben = api("ben")
    seen = ben.get(f"/api/activities/{trip['id']}")
    assert seen.status_code == 200 and seen.json()["is_owner"] is False
    assert ben.put(f"/api/activities/{trip['id']}", json=TRIP).status_code == 403
    assert ben.delete(f"/api/activities/{trip['id']}").status_code == 403
    assert api("anna").get(f"/api/activities/{trip['id']}").json()["title"] == TRIP["title"]


def test_private_trip_hidden_from_others(api):
    trip = _add(api("anna"), visibility="private", title="Surprise")
    ben = api("ben")
    lists = ben.get("/api/activities").json()
    assert all(t["id"] != trip["id"] for t in lists["upcoming"] + lists["past"])
    assert "Surprise" not in str(lists)
    # Same answer as a trip that doesn't exist, so private trips can't be detected.
    for r in (ben.get(f"/api/activities/{trip['id']}"),
              ben.put(f"/api/activities/{trip['id']}", json=TRIP),
              ben.delete(f"/api/activities/{trip['id']}")):
        assert r.status_code == 404
        assert "Surprise" not in r.text
    assert api("anna").get(f"/api/activities/{trip['id']}").status_code == 200


def test_signed_out_is_refused_by_the_real_check(api):
    from app.api import app
    from app.auth import current_user

    app.dependency_overrides.pop(current_user)  # the real check, with test sign-in off
    r = api("anna").get("/api/activities")
    assert r.status_code == 401


def test_signed_out_is_refused(api):
    trip = _add(api("anna"))
    visitor = api(None)
    for r in (visitor.get("/api/me"), visitor.get("/api/activities"),
              visitor.get(f"/api/activities/{trip['id']}"), visitor.post("/api/activities", json=TRIP),
              visitor.put(f"/api/activities/{trip['id']}", json=TRIP),
              visitor.delete(f"/api/activities/{trip['id']}")):
        assert r.status_code == 401
        assert TRIP["title"] not in r.text


@pytest.mark.parametrize("bad", [
    {"title": ""},
    {"title": "x" * 201},
    {"start_date": "2027-05-08", "end_date": "2027-05-01"},
    {"status": "maybe"},
    {"visibility": "public"},
    {"currency": "usd"},
    {"budget": "-1"},
    {"owner_id": 2},
    {"places": [{"city": ""}]},
    {"places": [{"city": "X"}] * 31},
    {"items": [{"kind": "boat", "start_date": "2027-05-01"}]},
    {"items": [{"kind": "flight"}]},
    {"items": [{"kind": "flight", "start_date": "2027-05-02", "end_date": "2027-05-01"}]},
    {"items": [{"kind": "flight", "start_date": "2027-05-01", "who": ["Carl"]}]},
    {"items": [{"kind": "flight", "start_date": "2027-05-01", "booking": "maybe"}]},
    {"items": [{"kind": "flight", "start_date": "2027-05-01", "start_time": "25:00"}]},
    {"people": [{"name": "Anna"}, {"name": "anna"}]},
])
def test_bad_input_is_refused(api, bad):
    r = api("anna").post("/api/activities", json={**TRIP, **bad})
    assert r.status_code == 422


def test_me(api):
    assert api("ben").get("/api/me").json() == {"name": "Ben", "email": "ben@example.com",
                                                "ai_enabled": False}


def test_local_test_sign_in_only_runs_locally_on_dev():
    check_dev_user("", on_railway=True, schema="at_prod")  # off: always fine
    check_dev_user("me@example.com", on_railway=False, schema="at_dev")
    with pytest.raises(RuntimeError):
        check_dev_user("me@example.com", on_railway=True, schema="at_dev")
    with pytest.raises(RuntimeError):
        check_dev_user("me@example.com", on_railway=False, schema="at_prod")


def test_itinerary_order_who_and_local_times(api):
    trip = _add(api("anna"))
    items = trip["items"]
    # Sorted by date then time; times come back exactly as entered (local, no time zone).
    assert [(i["kind"], i["start_time"]) for i in items] == [
        ("flight", "10:30:00"), ("hotel", "16:00:00"), ("train", None)]
    assert items[0]["who"] == ["Anna"]          # one traveller
    assert items[1]["who"] == []                # everyone
    assert items[2]["booking"] == "to_book"
    assert "Z" not in str([i["start_time"] for i in items])


def test_who_names_match_people_ignoring_case_and_repeats(api):
    items = [{"kind": "event", "start_date": "2027-05-02", "details": "Festival",
              "who": ["ben", "Ben", "ANNA"]}]
    trip = _add(api("anna"), items=items)
    assert trip["items"][0]["who"] == ["Anna", "Ben"]


def test_renaming_people_keeps_itinerary_consistent(api):
    anna = api("anna")
    trip = _add(anna)
    changed = {**TRIP, "people": [{"name": "Anna"}, {"name": "Benjamin"}],
               "items": [{**TRIP["items"][1], "who": ["Benjamin"]}]}
    r = anna.put(f"/api/activities/{trip['id']}", json=changed)
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["who"] == ["Benjamin"]


def test_line_can_be_marked_cancelled(api):
    items = [{**TRIP["items"][1], "booking": "cancelled"}, TRIP["items"][0]]
    trip = _add(api("anna"), items=items)
    assert sorted(i["booking"] for i in trip["items"]) == ["booked", "cancelled"]


def test_untimed_stay_comes_after_travel_on_the_same_day(api):
    items = [{"kind": "hotel", "start_date": "2027-05-01", "end_date": "2027-05-04", "to_place": "Lisbon"},
             {"kind": "flight", "start_date": "2027-05-01", "start_time": "10:30", "to_place": "Lisbon"},
             {"kind": "note", "start_date": "2027-05-01", "details": "Pack"}]
    trip = _add(api("anna"), items=items)
    assert [i["kind"] for i in trip["items"]] == ["note", "flight", "hotel"]


def test_activities_of_any_type_are_listed_together(api):
    anna = api("anna")
    _add(anna)                                           # a trip (type travel by default)
    visit = {"type": "health", "title": "Dr. Patel check-up", "start_date": "2027-03-02", "items": [
        {"kind": "event", "start_date": "2027-03-02", "start_time": "09:30",
         "to_place": "Main St Clinic", "who": ["Anna"]}], "people": [{"name": "Anna"}]}
    r = anna.post("/api/activities", json=visit)
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "health"
    upcoming = anna.get("/api/activities").json()["upcoming"]
    assert [(a["type"], a["title"]) for a in upcoming] == [
        ("health", "Dr. Patel check-up"), ("travel", TRIP["title"])]


def test_unknown_activity_type_is_refused(api):
    assert api("anna").post("/api/activities", json={**TRIP, "type": "party"}).status_code == 422
