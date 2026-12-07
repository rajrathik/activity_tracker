"""FastAPI app: JSON API under /api, static frontend at /."""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app import ai_extract, ai_occasions, ai_transcribe, crud
from app.auth import current_user
from app.config import (AI_ENABLED, AUTH0_DOMAIN, DB_SCHEMA, DEV_USER_EMAIL, ON_RAILWAY,
                        check_dev_user)
from app.database import db_configured, get_db, init_db
from app.models import User
from app.schemas import (ExtractIn, ExtractOut, Me, OccasionExtractOut, OccasionIn, OccasionOut,
                         OccasionsIn, TranscribeIn, TranscribeOut, TripIn, TripLists,
                         TripOut)
from app.security import SecurityHeadersMiddleware, security_headers

check_dev_user(DEV_USER_EMAIL, ON_RAILWAY, DB_SCHEMA)

limiter = Limiter(key_func=get_remote_address)
READ = "60/minute"
WRITE = "10/minute"
AI = "5/minute"

# The only API paths that work without sign-in. Every other /api route must depend on
# auth.current_user; tests/test_guards.py fails if one doesn't.
PUBLIC_API_PATHS = {"/api/health"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="activity_tracker", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SecurityHeadersMiddleware,
                   headers=security_headers(AUTH0_DOMAIN, https_only=ON_RAILWAY))


@app.get("/api/health")
@limiter.limit("60/minute")
def health(request: Request):
    """Public. Says whether a database is configured and which schema is in use."""
    return {
        "status": "ok",
        "database": "configured" if db_configured() else "not configured",
        "schema": DB_SCHEMA if db_configured() else None,
    }


@app.get("/api/me", response_model=Me)
@limiter.limit(READ)
def me(request: Request, user: User = Depends(current_user)):
    """Who is signed in."""
    return Me(name=user.name, email=user.email, ai_enabled=AI_ENABLED)


@app.get("/api/activities", response_model=TripLists)
@limiter.limit(READ)
def list_trips(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Activities (all types) the user can see: upcoming (planned) and past (done or cancelled)."""
    return crud.list_trips(db, user)


@app.post("/api/activities/extract", response_model=ExtractOut)
@limiter.limit(AI)
def extract_trip(request: Request, data: ExtractIn, user: User = Depends(current_user)):
    """AI trip entry: returns a draft from the user's text. Saves nothing; no database access."""
    if not AI_ENABLED:
        raise HTTPException(status_code=503, detail="AI trip entry isn't set up (no ANTHROPIC_API_KEY).")
    try:
        return ai_extract.extract(data.text, data.reference_date)
    except ai_extract.ExtractError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@app.post("/api/activities/transcribe", response_model=TranscribeOut)
@limiter.limit(AI)
def transcribe_picture(request: Request, data: TranscribeIn, user: User = Depends(current_user)):
    """AI picture entry, step 1: the text in a picture, for the user to check. Saves nothing."""
    if not AI_ENABLED:
        raise HTTPException(status_code=503, detail="AI reading isn't set up (no ANTHROPIC_API_KEY).")
    try:
        return TranscribeOut(text=ai_transcribe.transcribe(data.media_type, data.data))
    except ai_extract.ExtractError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@app.get("/api/activities/{trip_id}", response_model=TripOut)
@limiter.limit(READ)
def get_trip(request: Request, trip_id: int, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    return crud.to_out(crud.visible_trip(db, user, trip_id), user)


@app.post("/api/activities", response_model=TripOut, status_code=201)
@limiter.limit(WRITE)
def create_trip(request: Request, data: TripIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return crud.create_trip(db, user, data)


@app.put("/api/activities/{trip_id}", response_model=TripOut)
@limiter.limit(WRITE)
def update_trip(request: Request, trip_id: int, data: TripIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """Owner only. Replaces the trip, including its places, people and itinerary."""
    return crud.update_trip(db, user, trip_id, data)


@app.delete("/api/activities/{trip_id}", status_code=204)
@limiter.limit(WRITE)
def delete_trip(request: Request, trip_id: int, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """Owner only."""
    crud.delete_trip(db, user, trip_id)
    return Response(status_code=204)


# ---------- Birthdays and anniversaries ----------

@app.get("/api/occasions", response_model=list[OccasionOut])
@limiter.limit(READ)
def list_occasions(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Birthdays and anniversaries the user can see (family ones + own private ones)."""
    return crud.list_occasions(db, user)


@app.post("/api/occasions", response_model=list[OccasionOut], status_code=201)
@limiter.limit(WRITE)
def add_occasions(request: Request, data: OccasionsIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Adds one or many (up to 200) in one request."""
    return crud.add_occasions(db, user, data.items)


@app.post("/api/occasions/extract", response_model=OccasionExtractOut)
@limiter.limit(AI)
def extract_occasions(request: Request, data: ExtractIn, user: User = Depends(current_user)):
    """AI: drafts from a pasted list. Saves nothing; no database access."""
    if not AI_ENABLED:
        raise HTTPException(status_code=503, detail="AI reading isn't set up (no ANTHROPIC_API_KEY).")
    try:
        return ai_occasions.extract(data.text)
    except ai_extract.ExtractError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@app.put("/api/occasions/{occasion_id}", response_model=OccasionOut)
@limiter.limit(WRITE)
def update_occasion(request: Request, occasion_id: int, data: OccasionIn,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Only the person who added it."""
    return crud.update_occasion(db, user, occasion_id, data)


@app.delete("/api/occasions/{occasion_id}", status_code=204)
@limiter.limit(WRITE)
def delete_occasion(request: Request, occasion_id: int, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Only the person who added it."""
    crud.delete_occasion(db, user, occasion_id)
    return Response(status_code=204)


_frontend = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
app.mount("/", StaticFiles(directory=_frontend, html=True), name="frontend")
