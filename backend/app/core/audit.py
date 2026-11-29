"""Audit log helper. Rows are org-scoped and protected by RLS."""
import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def audit(db: Session, *, org_id: int, user_id: int | None, action: str, entity: str,
          entity_id: int | None = None, detail: dict | None = None) -> None:
    db.execute(
        text(
            """INSERT INTO audit_log (org_id, user_id, action, entity, entity_id, detail)
               VALUES (:org, :uid, :action, :entity, :eid, CAST(:detail AS jsonb))"""
        ),
        {"org": org_id, "uid": user_id, "action": action, "entity": entity,
         "eid": entity_id, "detail": json.dumps(detail or {})},
    )
