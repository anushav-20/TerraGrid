from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db, set_context
from app.core.security import CurrentUser, create_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    organization: str = Field(min_length=2, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    org_id: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    try:
        user_id = db.execute(
            text("INSERT INTO users (email, password_hash, full_name) VALUES (lower(:e), :p, :f) RETURNING id"),
            {"e": body.email, "p": hash_password(body.password), "f": body.full_name},
        ).scalar_one()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    org_id = db.execute(text("INSERT INTO organizations (name) VALUES (:n) RETURNING id"),
                        {"n": body.organization}).scalar_one()
    set_context(db, user_id=user_id, org_id=org_id)
    db.execute(text("INSERT INTO memberships (org_id, user_id, role) VALUES (:o, :u, 'owner')"),
               {"o": org_id, "u": user_id})
    audit(db, org_id=org_id, user_id=user_id, action="create", entity="organization", entity_id=org_id)
    return TokenOut(access_token=create_token(user_id, org_id))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.execute(text("SELECT id, password_hash FROM users WHERE email = lower(:e)"),
                      {"e": body.email}).mappings().first()
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    set_context(db, user_id=user["id"], org_id=None)
    orgs = db.execute(text("SELECT org_id FROM memberships WHERE user_id = :u ORDER BY created_at"),
                      {"u": user["id"]}).scalars().all()
    if not orgs:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is not a member of any organization")
    org_id = body.org_id if body.org_id in orgs else orgs[0]
    set_context(db, user_id=user["id"], org_id=org_id)
    audit(db, org_id=org_id, user_id=user["id"], action="login", entity="user", entity_id=user["id"])
    return TokenOut(access_token=create_token(user["id"], org_id))


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    orgs = db.execute(
        text("""SELECT m.org_id AS id, o.name, m.role FROM memberships m
                JOIN organizations o ON o.id = m.org_id WHERE m.user_id = :u ORDER BY o.name"""),
        {"u": user.id},
    ).mappings().all()
    return {"id": user.id, "email": user.email, "full_name": user.full_name,
            "org_id": user.org_id, "org_name": user.org_name, "role": user.role,
            "organizations": [dict(o) for o in orgs]}


@router.post("/switch-org/{org_id}", response_model=TokenOut)
def switch_org(org_id: int, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    ok = db.execute(text("SELECT 1 FROM memberships WHERE user_id = :u AND org_id = :o"),
                    {"u": user.id, "o": org_id}).first()
    if not ok:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of that organization")
    return TokenOut(access_token=create_token(user.id, org_id))
