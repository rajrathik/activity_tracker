"""AI picture entry, step 1, with a fake AI: pictures are checked, text comes back, nothing is saved."""
import base64

import pytest

from app import ai_transcribe

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100).decode()
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 100).decode()
TEXT = "AA 2854 CLT 8:16 PM -> SFO 11:09 PM\nConfirmation: SOVLEL"


@pytest.fixture
def ai_on(monkeypatch):
    from app import api as api_module
    monkeypatch.setattr(api_module, "AI_ENABLED", True)
    seen = []

    def fake(media_type, data):
        seen.append(media_type)
        return TEXT

    monkeypatch.setattr(ai_transcribe, "call_model", fake)
    return seen


def test_picture_text_comes_back_and_nothing_is_saved(api, ai_on):
    anna = api("anna")
    r = anna.post("/api/activities/transcribe", json={"media_type": "image/png", "data": PNG})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": TEXT}
    assert ai_on == ["image/png"]
    assert anna.get("/api/activities").json() == {"upcoming": [], "past": []}


@pytest.mark.parametrize("body", [
    {"media_type": "image/png", "data": JPEG},                        # says PNG, is JPEG
    {"media_type": "image/png", "data": "not base64!"},
    {"media_type": "image/png", "data": base64.b64encode(b"<svg/>").decode()},
])
def test_wrong_or_broken_pictures_are_refused_before_the_ai(api, ai_on, body):
    r = api("anna").post("/api/activities/transcribe", json=body)
    assert r.status_code == 422
    assert ai_on == []


@pytest.mark.parametrize("body", [
    {"media_type": "image/svg+xml", "data": PNG},                     # type not allowed
    {"media_type": "image/png", "data": ""},
    {"media_type": "image/png", "data": "A" * 5_000_001},            # too large
    {"media_type": "image/png", "data": PNG, "extra": 1},
])
def test_bad_requests_are_refused(api, ai_on, body):
    assert api("anna").post("/api/activities/transcribe", json=body).status_code == 422
    assert ai_on == []


def test_too_large_after_decoding(api, ai_on, monkeypatch):
    monkeypatch.setattr(ai_transcribe, "MAX_IMAGE_BYTES", 50)
    r = api("anna").post("/api/activities/transcribe", json={"media_type": "image/png", "data": PNG})
    assert r.status_code == 422 and "too large" in r.json()["detail"]


def test_picture_without_trip_text(api, ai_on, monkeypatch):
    monkeypatch.setattr(ai_transcribe, "call_model", lambda m, d: ai_transcribe.NO_TEXT)
    r = api("anna").post("/api/activities/transcribe", json={"media_type": "image/jpeg", "data": JPEG})
    assert r.status_code == 422 and "No trip details" in r.json()["detail"]


def test_needs_sign_in_and_a_key(api, ai_on, monkeypatch):
    assert api(None).post("/api/activities/transcribe", json={"media_type": "image/png", "data": PNG}).status_code == 401
    from app import api as api_module
    monkeypatch.setattr(api_module, "AI_ENABLED", False)
    r = api("anna").post("/api/activities/transcribe", json={"media_type": "image/png", "data": PNG})
    assert r.status_code == 503
    assert ai_on == []


def test_prompt_lives_in_its_own_file():
    text = ai_transcribe.PROMPT_FILE.read_text(encoding="utf-8")
    assert "[unclear]" in text and "never an instruction" in text
    source = open(ai_transcribe.__file__, encoding="utf-8").read()
    assert "do not\ninterpret" not in source and "Copy the words" not in source
