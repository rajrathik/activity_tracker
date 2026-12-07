from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import app
from app.config import check_schema
from app.models import Activity, ActivityPerson, ItineraryItem, TripPlace, User


def test_health_and_home_page():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert client.get("/").status_code == 200


def test_local_run_cannot_use_prod_schema():
    with pytest.raises(RuntimeError):
        check_schema("at_prod", on_railway=False, allow_prod_local=False)
    with pytest.raises(RuntimeError):
        check_schema("public", on_railway=True, allow_prod_local=False)
    check_schema("at_prod", on_railway=True, allow_prod_local=False)
    check_schema("at_dev", on_railway=False, allow_prod_local=False)


def test_login_must_match_schema():
    from app.database import check_login

    check_login("at_dev", "at_dev", "at_dev")
    with pytest.raises(RuntimeError):
        check_login("at_prod", "at_prod", "at_dev")  # prod login with dev setting
    with pytest.raises(RuntimeError):
        check_login("postgres", "public", "at_dev")  # admin login in an app
    with pytest.raises(RuntimeError):
        check_login("at_dev", None, "at_dev")  # schema missing


def test_add_app_script_builds_app_urls():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "shared-pg" / "add_app.py"
    if not path.exists():
        pytest.skip("shared-pg folder not present")
    spec = importlib.util.spec_from_file_location("add_app", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    url = mod.app_url("postgresql://postgres:adminpw@host.proxy.rlwy.net:12345/railway",
                      "at_dev", "p@ss/word")
    assert url == "postgresql://at_dev:p%40ss%2Fword@host.proxy.rlwy.net:12345/railway?sslmode=require"
    assert "adminpw" not in url
    assert mod.plan("at") == ["at_dev", "at_prod"]
    assert mod.PREFIX_RE.match("at") and not mod.PREFIX_RE.match("At; DROP")


def test_trip_with_places_people_itinerary(db):
    me = User(email="me@example.com", name="Me")
    trip = Activity(owner=me, type="travel", title="Lisbon", start_date=date(2027, 5, 1),
                    end_date=date(2027, 5, 8))
    trip.places = [TripPlace(seq=1, city="Lisbon", country="Portugal"),
                   TripPlace(seq=2, city="Porto", country="Portugal")]
    me_on_trip = ActivityPerson(name="Me")
    trip.people = [me_on_trip]
    trip.items = [ItineraryItem(seq=1, kind="flight", start_date=date(2027, 5, 1), number="TP 202",
                                confirmation="ABC123", people=[me_on_trip])]
    db.add(trip)
    db.commit()

    saved = db.get(Activity, trip.id)
    assert saved.status == "planned"
    assert saved.visibility == "family"
    assert [p.city for p in saved.places] == ["Lisbon", "Porto"]

    db.delete(saved)
    db.commit()
    assert db.query(TripPlace).count() == 0
    assert db.query(ItineraryItem).count() == 0
    assert db.query(ActivityPerson).count() == 0


def test_bad_status_is_rejected(db):
    me = User(email="me@example.com", name="Me")
    db.add(Activity(owner=me, type="travel", title="X", status="maybe"))
    with pytest.raises(IntegrityError):
        db.commit()
