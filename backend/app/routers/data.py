"""Regions, indicators (map, trends, comparisons) and comments."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user, require_role

router = APIRouter(prefix="/api", tags=["data"])


def _ids(raw: str | None, limit: int = 8) -> list[int]:
    if not raw:
        return []
    try:
        ids = [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, "region_ids must be a comma-separated list of integers")
    if len(ids) > limit:
        raise HTTPException(422, f"Compare at most {limit} regions at once")
    return ids


@router.get("/regions")
def regions(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(text("SELECT id, name, region_type, country, lat, lng, population FROM regions ORDER BY name"))
    return [dict(r) for r in rows.mappings()]


@router.get("/regions/{region_id}")
def region_detail(region_id: int, year: int | None = None, db: Session = Depends(get_db),
                  _: CurrentUser = Depends(get_current_user)):
    region = db.execute(text("SELECT * FROM regions WHERE id = :id"), {"id": region_id}).mappings().first()
    if not region:
        raise HTTPException(404, "Region not found")
    year = year or db.execute(text("SELECT max(year) FROM indicators WHERE region_id = :id"),
                              {"id": region_id}).scalar()
    stats = db.execute(
        text("""SELECT DISTINCT ON (metric) metric, category, value, unit, year, dataset_id
                FROM indicators WHERE region_id = :id AND year = :y
                ORDER BY metric, (org_id IS NULL), id DESC"""),
        {"id": region_id, "y": year},
    ).mappings().all()
    return {"region": dict(region), "year": year, "indicators": [dict(s) for s in stats]}


@router.get("/indicators/metrics")
def metrics(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(text("""SELECT metric, category, min(unit) AS unit, min(year) AS min_year, max(year) AS max_year
                              FROM indicators GROUP BY metric, category ORDER BY category, metric"""))
    return [dict(r) for r in rows.mappings()]


@router.get("/indicators/map")
def map_values(metric: str, year: int, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    # Organization uploads take precedence over the public baseline for the same region/year/metric.
    rows = db.execute(
        text("""SELECT DISTINCT ON (i.region_id) i.region_id, r.name, r.lat, r.lng, i.value, i.unit
                FROM indicators i JOIN regions r ON r.id = i.region_id
                WHERE i.metric = :m AND i.year = :y
                ORDER BY i.region_id, (i.org_id IS NULL), i.id DESC"""),
        {"m": metric, "y": year},
    )
    return [dict(r) for r in rows.mappings()]


@router.get("/indicators/trend")
def trend(metric: str, region_ids: str = Query(...), db: Session = Depends(get_db),
          _: CurrentUser = Depends(get_current_user)):
    ids = _ids(region_ids)
    stmt = text("""SELECT DISTINCT ON (i.region_id, i.year) i.region_id, r.name, i.year, i.value, i.unit
                   FROM indicators i JOIN regions r ON r.id = i.region_id
                   WHERE i.metric = :m AND i.region_id IN :ids
                   ORDER BY i.region_id, i.year, (i.org_id IS NULL), i.id DESC""").bindparams(
        bindparam("ids", expanding=True))
    return [dict(r) for r in db.execute(stmt, {"m": metric, "ids": ids}).mappings()]


@router.get("/indicators/compare")
def compare(region_ids: str, year: int, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    ids = _ids(region_ids)
    stmt = text("""SELECT DISTINCT ON (i.region_id, i.metric) i.region_id, r.name, i.metric, i.category, i.value, i.unit
                   FROM indicators i JOIN regions r ON r.id = i.region_id
                   WHERE i.year = :y AND i.region_id IN :ids
                   ORDER BY i.region_id, i.metric, (i.org_id IS NULL), i.id DESC""").bindparams(
        bindparam("ids", expanding=True))
    return [dict(r) for r in db.execute(stmt, {"y": year, "ids": ids}).mappings()]


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.get("/regions/{region_id}/comments")
def list_comments(region_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(
        text("""SELECT c.id, c.body, c.created_at, u.full_name AS author
                FROM comments c JOIN users u ON u.id = c.user_id
                WHERE c.region_id = :r ORDER BY c.created_at DESC LIMIT 100"""),
        {"r": region_id},
    )
    return [dict(r) for r in rows.mappings()]


@router.post("/regions/{region_id}/comments", status_code=201)
def add_comment(region_id: int, body: CommentIn, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_role("analyst"))):
    if not db.execute(text("SELECT 1 FROM regions WHERE id = :r"), {"r": region_id}).first():
        raise HTTPException(404, "Region not found")
    cid = db.execute(
        text("INSERT INTO comments (org_id, region_id, user_id, body) VALUES (:o, :r, :u, :b) RETURNING id"),
        {"o": user.org_id, "r": region_id, "u": user.id, "b": body.body},
    ).scalar_one()
    audit(db, org_id=user.org_id, user_id=user.id, action="create", entity="comment", entity_id=cid,
          detail={"region_id": region_id})
    return {"id": cid}
