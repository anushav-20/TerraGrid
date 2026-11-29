"""Password hashing, JWT handling and role-based access control dependencies."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, set_context

ROLE_RANK = {"viewer": 1, "analyst": 2, "admin": 3, "owner": 4}

bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int, org_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "org": org_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass
class CurrentUser:
    id: int
    email: str
    full_name: str
    org_id: int
    org_name: str
    role: str

    def has_role(self, minimum: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[minimum]


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id, org_id = int(payload["sub"]), int(payload["org"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")

    set_context(db, user_id=user_id, org_id=org_id)
    # The role is re-read from the database on every request, so a role change or
    # removal takes effect immediately instead of when the token expires.
    row = db.execute(
        text(
            """SELECT u.id, u.email, u.full_name, m.role, o.name AS org_name
               FROM memberships m JOIN users u ON u.id = m.user_id
               JOIN organizations o ON o.id = m.org_id
               WHERE m.user_id = :uid AND m.org_id = :oid"""
        ),
        {"uid": user_id, "oid": org_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Membership no longer active")
    return CurrentUser(row["id"], row["email"], row["full_name"], org_id, row["org_name"], row["role"])


def require_role(minimum: str):
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not user.has_role(minimum):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {minimum} role or higher")
        return user

    return checker
