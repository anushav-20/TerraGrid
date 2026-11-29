import io

import pandas as pd

from tests.conftest import login


def csv_file(rows):
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    return {"file": ("data.csv", buf.getvalue().encode(), "text/csv")}


# ------------------------------------------------------------------ auth
def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_requires_authentication(client):
    assert client.get("/api/regions").status_code == 401
    assert client.get("/api/regions", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_wrong_password_rejected(client):
    resp = client.post("/api/auth/login", json={"email": "owner@terragrid.dev", "password": "wrong-password"})
    assert resp.status_code == 401


def test_register_creates_org_owner(client):
    resp = client.post("/api/auth/register", json={
        "email": "new@example.com", "password": "LongPassword1", "full_name": "New Person", "organization": "New Org"})
    assert resp.status_code == 201
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {resp.json()['access_token']}"}).json()
    assert me["role"] == "owner" and me["org_name"] == "New Org"
    dup = client.post("/api/auth/register", json={
        "email": "new@example.com", "password": "LongPassword1", "full_name": "X", "organization": "Other"})
    assert dup.status_code == 409


# ------------------------------------------------------------------ geographic data
def test_map_trend_compare(client, viewer):
    regions = client.get("/api/regions", headers=viewer).json()
    assert len(regions) == 16
    metrics = client.get("/api/indicators/metrics", headers=viewer).json()
    assert {"co2_emissions", "renewable_share"} <= {m["metric"] for m in metrics}

    values = client.get("/api/indicators/map", params={"metric": "co2_emissions", "year": 2025}, headers=viewer).json()
    assert len(values) == 16

    ids = ",".join(str(r["id"]) for r in regions[:3])
    trend = client.get("/api/indicators/trend", params={"metric": "renewable_share", "region_ids": ids}, headers=viewer).json()
    assert len(trend) == 3 * 8
    compare = client.get("/api/indicators/compare", params={"region_ids": ids, "year": 2024}, headers=viewer).json()
    assert len({r["region_id"] for r in compare}) == 3


def test_compare_limits_regions(client, viewer):
    resp = client.get("/api/indicators/compare", params={"region_ids": ",".join(map(str, range(1, 12))), "year": 2024},
                      headers=viewer)
    assert resp.status_code == 422


# ------------------------------------------------------------------ RBAC
def test_viewer_cannot_upload_or_comment(client, viewer):
    rows = [{"region": "Pune", "year": 2025, "category": "energy", "metric": "solar_capacity", "value": 10, "unit": "MW"}]
    assert client.post("/api/datasets/upload", data={"name": "x"}, files=csv_file(rows), headers=viewer).status_code == 403
    assert client.post("/api/regions/1/comments", json={"body": "hi"}, headers=viewer).status_code == 403


def test_analyst_cannot_manage_team(client, analyst):
    assert client.post("/api/team/invitations", json={"email": "a@b.com"}, headers=analyst).status_code == 403
    assert client.get("/api/team/audit", headers=analyst).status_code == 403


# ------------------------------------------------------------------ data import + validation
def test_upload_validation_errors(client, analyst):
    bad = [{"region": "Atlantis", "year": "soon", "category": "energy", "metric": "x", "value": "abc", "unit": "MW"}]
    resp = client.post("/api/datasets/upload", data={"name": "Bad"}, files=csv_file(bad), headers=analyst)
    assert resp.status_code == 422
    errors = resp.json()["detail"]["errors"]
    assert "unknown region 'Atlantis'" in errors[0] and "invalid year" in errors[0]

    missing = client.post("/api/datasets/upload", data={"name": "Bad"},
                          files=csv_file([{"region": "Pune", "year": 2024}]), headers=analyst)
    assert "Missing required columns" in missing.json()["detail"]["errors"][0]


def test_upload_and_row_level_isolation(client, analyst, other_org):
    rows = [{"region": "Pune", "year": y, "category": "energy", "metric": "rooftop_solar_mw", "value": 10 * y - 20000,
             "unit": "MW"} for y in (2023, 2024, 2025)]
    resp = client.post("/api/datasets/upload", data={"name": "Pune rooftop solar"}, files=csv_file(rows), headers=analyst)
    assert resp.status_code == 201, resp.text
    assert resp.json()["rows_imported"] == 3

    mine = client.get("/api/indicators/map", params={"metric": "rooftop_solar_mw", "year": 2025}, headers=analyst).json()
    assert len(mine) == 1

    # Another organization cannot see the private dataset or its indicator rows (enforced by PostgreSQL RLS).
    theirs = client.get("/api/indicators/map", params={"metric": "rooftop_solar_mw", "year": 2025}, headers=other_org).json()
    assert theirs == []
    names = [d["name"] for d in client.get("/api/datasets", headers=other_org).json()]
    assert "Pune rooftop solar" not in names and any("Baseline" in n for n in names)


def test_cannot_delete_public_baseline(client, owner):
    baseline = next(d for d in client.get("/api/datasets", headers=owner).json() if d["is_public"])
    assert client.delete(f"/api/datasets/{baseline['id']}", headers=owner).status_code == 404


def test_api_import_blocks_private_hosts(client, analyst):
    for url in ("http://example.com/data.json", "https://127.0.0.1/data.json", "https://localhost/x"):
        resp = client.post("/api/datasets/import-api", json={"name": "x", "url": url}, headers=analyst)
        assert resp.status_code == 422, url


# ------------------------------------------------------------------ collaboration
def test_comments_are_org_scoped(client, analyst, other_org):
    assert client.post("/api/regions/2/comments", json={"body": "Check the 2025 spike"}, headers=analyst).status_code == 201
    assert any(c["body"] == "Check the 2025 spike" for c in client.get("/api/regions/2/comments", headers=analyst).json())
    assert client.get("/api/regions/2/comments", headers=other_org).json() == []


def test_invitation_flow_and_roles(client, owner):
    inv = client.post("/api/team/invitations", json={"email": "invitee@example.com", "role": "analyst"}, headers=owner)
    assert inv.status_code == 201
    token = inv.json()["token"]

    reg = client.post("/api/auth/register", json={
        "email": "invitee@example.com", "password": "LongPassword1", "full_name": "Invitee", "organization": "Own Org"})
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    accepted = client.post("/api/team/invitations/accept", json={"token": token}, headers=headers)
    assert accepted.status_code == 200 and accepted.json()["role"] == "analyst"
    # A token cannot be reused.
    assert client.post("/api/team/invitations/accept", json={"token": token}, headers=headers).status_code == 400

    members = client.get("/api/team/members", headers=owner).json()
    invitee = next(m for m in members if m["email"] == "invitee@example.com")
    assert client.patch(f"/api/team/members/{invitee['id']}", json={"role": "viewer"}, headers=owner).status_code == 200

    actions = {a["action"] for a in client.get("/api/team/audit", headers=owner).json()}
    assert {"invite", "change_role", "import"} <= actions


def test_role_change_takes_effect_immediately(client, owner):
    reg = client.post("/api/auth/register", json={
        "email": "temp@example.com", "password": "LongPassword1", "full_name": "Temp", "organization": "Temp Org"})
    inv = client.post("/api/team/invitations", json={"email": "temp@example.com", "role": "analyst"}, headers=owner).json()
    temp = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    token = client.post("/api/team/invitations/accept", json={"token": inv["token"]}, headers=temp).json()["access_token"]
    temp = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/regions/3/comments", json={"body": "ok"}, headers=temp).status_code == 201

    uid = client.get("/api/auth/me", headers=temp).json()["id"]
    client.delete(f"/api/team/members/{uid}", headers=owner)
    # The same token stops working as soon as the membership is removed.
    assert client.get("/api/regions", headers=temp).status_code == 401


# ------------------------------------------------------------------ assistant, dashboards, analytics
def test_assistant_returns_referenced_answer(client, viewer):
    resp = client.post("/api/assistant/ask", json={"question": "How have emissions changed in Delhi and Berlin?"},
                       headers=viewer)
    assert resp.status_code == 200
    body = resp.json()
    assert body["metric"] == "co2_emissions" and body["engine"] == "summary"
    assert {r["region"] for r in body["references"]} == {"Delhi", "Berlin"}
    assert "[1]" in body["answer"] or "[" in body["answer"]


def test_dashboards_and_analytics(client, analyst, owner, viewer):
    assert client.post("/api/dashboards", json={"name": "Energy", "config": {"metric": "renewable_share"}},
                       headers=viewer).status_code == 403
    assert client.post("/api/dashboards", json={"name": "Energy", "config": {"metric": "renewable_share"}},
                       headers=analyst).status_code == 201
    assert client.post("/api/analytics/events", json={"event": "comparison_run"}, headers=viewer).status_code == 202
    assert client.post("/api/analytics/events", json={"event": "not_allowed"}, headers=viewer).status_code == 422
    summary = client.get("/api/analytics/summary", headers=owner).json()
    assert summary["active_users"] >= 1 and any(e["event"] == "comparison_run" for e in summary["by_event"])
