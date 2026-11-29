"""Organization members, invitations, roles and the audit log."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import ROLE_RANK, CurrentUser, create_token, get_current_user, require_role

router = APIRouter(prefix="/api/team", tags=["team"])


@router.get("/members")
def members(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(
        text("""SELECT u.id, u.email, u.full_name, m.role, m.created_at AS joined_at
                FROM memberships m JOIN users u ON u.id = m.user_id
                WHERE m.org_id = app_org_id() ORDER BY m.created_at""")
    )
    return [dict(r) for r in rows.mappings()]


class RoleIn(BaseModel):
    role: Literal["admin", "analyst", "viewer"]


def _target_role(db: Session, user_id: int) -> str:
    role = db.execute(text("SELECT role FROM memberships WHERE org_id = app_org_id() AND user_id = :u"),
                      {"u": user_id}).scalar()
    if role is None:
        raise HTTPException(404, "Member not found")
    return role


@router.patch("/members/{user_id}")
def change_role(user_id: int, body: RoleIn, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_role("admin"))):
    current = _target_role(db, user_id)
    if user_id == user.id:
        raise HTTPException(400, "You cannot change your own role")
    if current == "owner":
        raise HTTPException(403, "Owners cannot be changed")
    # Admins may only manage roles strictly below their own; owners may assign any non-owner role.
    if user.role != "owner" and (ROLE_RANK[current] >= ROLE_RANK[user.role]
                                 or ROLE_RANK[body.role] >= ROLE_RANK[user.role]):
        raise HTTPException(403, "You can only manage members below your own role")
    db.execute(text("UPDATE memberships SET role = :r WHERE org_id = app_org_id() AND user_id = :u"),
               {"r": body.role, "u": user_id})
    audit(db, org_id=user.org_id, user_id=user.id, action="change_role", entity="membership", entity_id=user_id,
          detail={"from": current, "to": body.role})
    return {"user_id": user_id, "role": body.role}


@router.delete("/members/{user_id}", status_code=204)
def remove_member(user_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("admin"))):
    current = _target_role(db, user_id)
    if user_id == user.id or ROLE_RANK[current] >= ROLE_RANK[user.role]:
        raise HTTPException(403, "You can only remove members below your own role")
    db.execute(text("DELETE FROM memberships WHERE org_id = app_org_id() AND user_id = :u"), {"u": user_id})
    audit(db, org_id=user.org_id, user_id=user.id, action="remove", entity="membership", entity_id=user_id)


class InviteIn(BaseModel):
    email: EmailStr
    role: Literal["admin", "analyst", "viewer"] = "viewer"


@router.get("/invitations")
def invitations(db: Session = Depends(get_db), _: CurrentUser = Depends(require_role("admin"))):
    rows = db.execute(text("""SELECT id, email, role, created_at, accepted_at FROM invitations
                              ORDER BY created_at DESC"""))
    return [dict(r) for r in rows.mappings()]


@router.post("/invitations", status_code=201)
def invite(body: InviteIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("admin"))):
    if ROLE_RANK[body.role] >= ROLE_RANK[user.role] and user.role != "owner":
        raise HTTPException(403, "You cannot invite someone at or above your own role")
    token = secrets.token_urlsafe(24)
    inv_id = db.execute(
        text("""INSERT INTO invitations (org_id, email, role, token, invited_by)
                VALUES (:o, lower(:e), :r, :t, :u) RETURNING id"""),
        {"o": user.org_id, "e": body.email, "r": body.role, "t": token, "u": user.id},
    ).scalar_one()
    audit(db, org_id=user.org_id, user_id=user.id, action="invite", entity="invitation", entity_id=inv_id,
          detail={"email": body.email, "role": body.role})
    # Email delivery is not configured in this project; the invite link is returned to the admin to share.
    return {"id": inv_id, "token": token, "accept_path": f"/accept-invite?token={token}"}


class AcceptIn(BaseModel):
    token: str


@router.post("/invitations/accept")
def accept(body: AcceptIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    try:
        row = db.execute(text("SELECT org_id, role FROM accept_invitation(:t, :u)"),
                         {"t": body.token, "u": user.id}).mappings().first()
    except DBAPIError:
        raise HTTPException(400, "Invitation is invalid, expired, or for a different email")
    return {"org_id": row["org_id"], "role": row["role"], "access_token": create_token(user.id, row["org_id"])}


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db), _: CurrentUser = Depends(require_role("admin"))):
    rows = db.execute(
        text("""SELECT a.id, a.action, a.entity, a.entity_id, a.detail, a.created_at, u.full_name AS actor
                FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
                ORDER BY a.created_at DESC LIMIT :l"""),
        {"l": min(max(limit, 1), 500)},
    )
    return [dict(r) for r in rows.mappings()]
