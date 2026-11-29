"""AI assistant, saved dashboards and product analytics."""
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.services import assistant

router = APIRouter(prefix="/api", tags=["insights"])


# ------------------------------------------------------------------ AI assistant
class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    metric: str | None = None
    region_ids: list[int] = Field(default_factory=list, max_length=8)


@router.post("/assistant/ask")
def ask(body: AskIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    regions = {r["name"].lower(): r["id"] for r in db.execute(text("SELECT id, name FROM regions")).mappings()}
    metrics = set(db.execute(text("SELECT DISTINCT metric FROM indicators")).scalars())
    q = body.question.lower()

    # Retrieval: use explicit selections, otherwise detect region/metric names mentioned in the question.
    region_ids = body.region_ids or [rid for name, rid in regions.items() if name in q]
    metric = body.metric or next((m for m in sorted(metrics) if m.replace("_", " ") in q or m in q), None)
    if not metric:
        for word, m in [("emission", "co2_emissions"), ("renewable", "renewable_share"), ("charger", "public_ev_chargers"),
                        ("transit", "transit_ridership"), ("electric", "electricity_consumption"),
                        ("air", "pm25"), ("green", "green_space_share"), ("ev", "ev_share_new_sales")]:
            if word in q:
                metric = m
                break
    if not metric:
        raise HTTPException(422, "Choose a metric or mention one (e.g. emissions, renewable share, EV chargers)")

    params: dict[str, Any] = {"m": metric}
    where = "i.metric = :m"
    if region_ids:
        where += " AND i.region_id IN :ids"
        params["ids"] = region_ids[:8]
    stmt = text(f"""SELECT DISTINCT ON (i.region_id, i.year) i.id, r.name AS region, i.year, i.metric, i.value, i.unit,
                           i.dataset_id, d.name AS dataset
                    FROM indicators i JOIN regions r ON r.id = i.region_id JOIN datasets d ON d.id = i.dataset_id
                    WHERE {where}
                    ORDER BY i.region_id, i.year, (i.org_id IS NULL), i.id DESC""")
    if region_ids:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    rows = [dict(r) for r in db.execute(stmt, params).mappings()][:160]
    for n, r in enumerate(rows, start=1):
        r["ref"] = n

    text_answer, engine = assistant.answer(body.question, rows)
    db.execute(text("""INSERT INTO analytics_events (org_id, user_id, event, properties)
                       VALUES (:o, :u, 'assistant_question', CAST(:p AS jsonb))"""),
               {"o": user.org_id, "u": user.id, "p": json.dumps({"metric": metric, "engine": engine})})
    return {"answer": text_answer, "engine": engine, "metric": metric,
            "references": [{k: r[k] for k in ("ref", "id", "region", "year", "metric", "value", "unit", "dataset")}
                           for r in rows]}


# ------------------------------------------------------------------ dashboards
class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    config: dict[str, Any]


@router.get("/dashboards")
def list_dashboards(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(text("""SELECT d.id, d.name, d.config, d.created_at, u.full_name AS owner
                              FROM dashboards d JOIN users u ON u.id = d.user_id ORDER BY d.created_at DESC"""))
    return [dict(r) for r in rows.mappings()]


@router.post("/dashboards", status_code=201)
def save_dashboard(body: DashboardIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("analyst"))):
    did = db.execute(
        text("INSERT INTO dashboards (org_id, user_id, name, config) VALUES (:o, :u, :n, CAST(:c AS jsonb)) RETURNING id"),
        {"o": user.org_id, "u": user.id, "n": body.name, "c": json.dumps(body.config)},
    ).scalar_one()
    audit(db, org_id=user.org_id, user_id=user.id, action="create", entity="dashboard", entity_id=did)
    return {"id": did}


@router.delete("/dashboards/{dashboard_id}", status_code=204)
def delete_dashboard(dashboard_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("analyst"))):
    owner = db.execute(text("SELECT user_id FROM dashboards WHERE id = :id"), {"id": dashboard_id}).scalar()
    if owner is None:
        raise HTTPException(404, "Dashboard not found")
    if owner != user.id and not user.has_role("admin"):
        raise HTTPException(403, "Only the creator or an admin can delete this dashboard")
    db.execute(text("DELETE FROM dashboards WHERE id = :id"), {"id": dashboard_id})
    audit(db, org_id=user.org_id, user_id=user.id, action="delete", entity="dashboard", entity_id=dashboard_id)


# ------------------------------------------------------------------ product analytics
TRACKED_EVENTS = Literal["page_view", "map_region_selected", "metric_changed", "comparison_run",
                         "dashboard_saved", "dataset_uploaded", "assistant_question", "report_exported"]


class EventIn(BaseModel):
    event: TRACKED_EVENTS
    properties: dict[str, Any] = Field(default_factory=dict)


@router.post("/analytics/events", status_code=202)
def track(body: EventIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    db.execute(text("""INSERT INTO analytics_events (org_id, user_id, event, properties)
                       VALUES (:o, :u, :e, CAST(:p AS jsonb))"""),
               {"o": user.org_id, "u": user.id, "e": body.event, "p": json.dumps(body.properties)[:2000]})
    return {"status": "accepted"}


@router.get("/analytics/summary")
def analytics_summary(days: int = 30, db: Session = Depends(get_db), _: CurrentUser = Depends(require_role("admin"))):
    params = {"d": min(max(days, 1), 365)}
    by_event = db.execute(text("""SELECT event, count(*) AS count, count(DISTINCT user_id) AS users
                                  FROM analytics_events WHERE created_at > now() - make_interval(days => :d)
                                  GROUP BY event ORDER BY count DESC"""), params).mappings().all()
    daily = db.execute(text("""SELECT date_trunc('day', created_at)::date AS day, count(DISTINCT user_id) AS active_users,
                                      count(*) AS events
                               FROM analytics_events WHERE created_at > now() - make_interval(days => :d)
                               GROUP BY 1 ORDER BY 1"""), params).mappings().all()
    members = db.execute(text("SELECT count(*) FROM memberships WHERE org_id = app_org_id()")).scalar_one()
    active = db.execute(text("""SELECT count(DISTINCT user_id) FROM analytics_events
                                WHERE created_at > now() - make_interval(days => :d)"""), params).scalar_one()
    return {"days": params["d"], "members": members, "active_users": active,
            "adoption_rate": round(active / members, 2) if members else 0,
            "by_event": [dict(r) for r in by_event], "daily": [dict(r) for r in daily]}
