"""Dataset import from CSV/Excel uploads and external JSON APIs."""
import ipaddress
import socket
from urllib.parse import urlparse

import httpx
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import settings
from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.services.ingest import ValidationResult, read_table, validate

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def _region_lookup(db: Session) -> dict[str, int]:
    return {r["name"]: r["id"] for r in db.execute(text("SELECT id, name FROM regions")).mappings()}


def _store(db: Session, user: CurrentUser, name: str, source: str, result: ValidationResult) -> dict:
    if not result.ok:
        raise HTTPException(422, {"message": "Validation failed; nothing was imported", "errors": result.errors})
    dataset_id = db.execute(
        text("""INSERT INTO datasets (org_id, name, source, uploaded_by, row_count)
                VALUES (:o, :n, :s, :u, :c) RETURNING id"""),
        {"o": user.org_id, "n": name, "s": source, "u": user.id, "c": len(result.rows)},
    ).scalar_one()
    db.execute(
        text("""INSERT INTO indicators (dataset_id, org_id, region_id, year, category, metric, value, unit)
                VALUES (:d, :o, :region_id, :year, :category, :metric, :value, :unit)"""),
        [{**r, "d": dataset_id, "o": user.org_id} for r in result.rows],
    )
    audit(db, org_id=user.org_id, user_id=user.id, action="import", entity="dataset", entity_id=dataset_id,
          detail={"source": source, "rows": len(result.rows)})
    return {"id": dataset_id, "rows_imported": len(result.rows)}


@router.get("")
def list_datasets(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    rows = db.execute(
        text("""SELECT d.id, d.name, d.source, d.row_count, d.created_at, (d.org_id IS NULL) AS is_public,
                       u.full_name AS uploaded_by
                FROM datasets d LEFT JOIN users u ON u.id = d.uploaded_by ORDER BY d.created_at DESC""")
    )
    return [dict(r) for r in rows.mappings()]


@router.post("/upload", status_code=201)
async def upload(name: str = Form(..., min_length=2, max_length=120), file: UploadFile = File(...),
                 db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("analyst"))):
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(413, "File is too large")
    try:
        df = read_table(file.filename or "", content)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception:
        raise HTTPException(422, "Could not parse the file")
    return _store(db, user, name, "upload", validate(df, _region_lookup(db)))


@router.post("/validate")
async def validate_only(file: UploadFile = File(...), db: Session = Depends(get_db),
                        _: CurrentUser = Depends(require_role("analyst"))):
    """Dry run: report validation errors without importing anything."""
    content = await file.read(settings.max_upload_bytes + 1)
    try:
        df = read_table(file.filename or "", content)
    except Exception as exc:
        raise HTTPException(422, str(exc))
    result = validate(df, _region_lookup(db))
    return {"valid_rows": len(result.rows), "errors": result.errors, "preview": result.rows[:10]}


class ApiImportIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: HttpUrl


def _assert_public_url(url: str) -> None:
    """Block server-side request forgery: only public https hosts may be fetched."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(422, "Only https URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror:
        raise HTTPException(422, "Could not resolve host")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise HTTPException(422, "URL resolves to a non-public address")


@router.post("/import-api", status_code=201)
def import_api(body: ApiImportIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("analyst"))):
    """Fetch a JSON array of {region, year, category, metric, value, unit} objects."""
    url = str(body.url)
    _assert_public_url(url)
    try:
        resp = httpx.get(url, timeout=15, follow_redirects=False)
        resp.raise_for_status()
        payload = resp.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Could not fetch JSON from that URL")
    if isinstance(payload, dict):
        payload = payload.get("data", payload.get("results", []))
    if not isinstance(payload, list):
        raise HTTPException(422, "Expected a JSON array of records")
    return _store(db, user, body.name, "api", validate(pd.DataFrame(payload), _region_lookup(db)))


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("admin"))):
    # RLS limits the delete to this organization's datasets; public baseline rows are untouched.
    deleted = db.execute(text("DELETE FROM datasets WHERE id = :id RETURNING id"), {"id": dataset_id}).first()
    if not deleted:
        raise HTTPException(404, "Dataset not found")
    audit(db, org_id=user.org_id, user_id=user.id, action="delete", entity="dataset", entity_id=dataset_id)
