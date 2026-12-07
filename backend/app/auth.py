"""Sign-in check used by every non-public API endpoint.

Until Auth0 is set up there are two cases:
- Local test sign-in: DEV_USER_EMAIL is set (local run on at_dev only; the app refuses to start
  otherwise). Every request acts as that family member, who is added to `users` if missing.
- Otherwise every request is refused (fails closed).

When Auth0 is added this will verify the token (signature, issuer, audience, expiry), require a
verified email, and return the matching row from `users` (the family list), or refuse with 401/403.
"""
from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEV_USER_EMAIL, DEV_USER_NAME
from app.database import get_db
from app.models import User


def current_user(db: Session = Depends(get_db)) -> User:
    if DEV_USER_EMAIL:
        user = db.scalar(select(User).where(User.email == DEV_USER_EMAIL))
        if user is None:
            user = User(email=DEV_USER_EMAIL, name=DEV_USER_NAME or DEV_USER_EMAIL.split("@")[0])
            db.add(user)
            db.commit()
            db.refresh(user)
        return user
    raise HTTPException(status_code=401, detail="Not signed in")
