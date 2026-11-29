-- TerraGrid schema with PostgreSQL Row-Level Security.
-- Applied by `python -m app.migrate` using the owner (admin) connection.
-- The API connects as the non-owner role :app_role, so every policy below is enforced.

CREATE OR REPLACE FUNCTION app_user_id() RETURNS int LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.user_id', true), '')::int $$;

CREATE OR REPLACE FUNCTION app_org_id() RETURNS int LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.org_id', true), '')::int $$;

CREATE TABLE IF NOT EXISTS organizations (
    id          serial PRIMARY KEY,
    name        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id             serial PRIMARY KEY,
    email          text NOT NULL UNIQUE,
    password_hash  text NOT NULL,
    full_name      text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS memberships (
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        text NOT NULL CHECK (role IN ('owner', 'admin', 'analyst', 'viewer')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, user_id)
);

CREATE TABLE IF NOT EXISTS invitations (
    id           serial PRIMARY KEY,
    org_id       int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email        text NOT NULL,
    role         text NOT NULL CHECK (role IN ('admin', 'analyst', 'viewer')),
    token        text NOT NULL UNIQUE,
    invited_by   int REFERENCES users(id),
    accepted_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Shared reference data: cities and regions.
CREATE TABLE IF NOT EXISTS regions (
    id           serial PRIMARY KEY,
    name         text NOT NULL UNIQUE,
    region_type  text NOT NULL CHECK (region_type IN ('city', 'region')),
    country      text NOT NULL,
    lat          double precision NOT NULL,
    lng          double precision NOT NULL,
    population   int
);

-- org_id NULL = public baseline data visible to everyone; otherwise private to one organization.
CREATE TABLE IF NOT EXISTS datasets (
    id           serial PRIMARY KEY,
    org_id       int REFERENCES organizations(id) ON DELETE CASCADE,
    name         text NOT NULL,
    source       text NOT NULL CHECK (source IN ('baseline', 'upload', 'api')),
    uploaded_by  int REFERENCES users(id),
    row_count    int NOT NULL DEFAULT 0,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS indicators (
    id          bigserial PRIMARY KEY,
    dataset_id  int NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    org_id      int REFERENCES organizations(id) ON DELETE CASCADE,
    region_id   int NOT NULL REFERENCES regions(id),
    year        int NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    category    text NOT NULL CHECK (category IN ('infrastructure', 'energy', 'transport', 'emissions', 'environment')),
    metric      text NOT NULL,
    value       double precision NOT NULL,
    unit        text NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_indicators_metric_year ON indicators (metric, year);
CREATE INDEX IF NOT EXISTS ix_indicators_region ON indicators (region_id);

CREATE TABLE IF NOT EXISTS comments (
    id          serial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    region_id   int NOT NULL REFERENCES regions(id),
    user_id     int NOT NULL REFERENCES users(id),
    body        text NOT NULL CHECK (length(body) BETWEEN 1 AND 2000),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dashboards (
    id          serial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    name        text NOT NULL,
    config      jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          bigserial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int REFERENCES users(id),
    action      text NOT NULL,
    entity      text NOT NULL,
    entity_id   int,
    detail      jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS analytics_events (
    id          bigserial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int REFERENCES users(id),
    event       text NOT NULL,
    properties  jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- Row-Level Security
ALTER TABLE memberships       ENABLE ROW LEVEL SECURITY;
ALTER TABLE invitations       ENABLE ROW LEVEL SECURITY;
ALTER TABLE datasets          ENABLE ROW LEVEL SECURITY;
ALTER TABLE indicators        ENABLE ROW LEVEL SECURITY;
ALTER TABLE comments          ENABLE ROW LEVEL SECURITY;
ALTER TABLE dashboards        ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log         ENABLE ROW LEVEL SECURITY;
ALTER TABLE analytics_events  ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS memberships_access ON memberships;
CREATE POLICY memberships_access ON memberships
    USING (org_id = app_org_id() OR user_id = app_user_id())
    WITH CHECK (org_id = app_org_id());

DROP POLICY IF EXISTS invitations_org ON invitations;
CREATE POLICY invitations_org ON invitations
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id());

DROP POLICY IF EXISTS datasets_read ON datasets;
CREATE POLICY datasets_read ON datasets FOR SELECT
    USING (org_id IS NULL OR org_id = app_org_id());
DROP POLICY IF EXISTS datasets_write ON datasets;
CREATE POLICY datasets_write ON datasets FOR ALL
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id());

DROP POLICY IF EXISTS indicators_read ON indicators;
CREATE POLICY indicators_read ON indicators FOR SELECT
    USING (org_id IS NULL OR org_id = app_org_id());
DROP POLICY IF EXISTS indicators_write ON indicators;
CREATE POLICY indicators_write ON indicators FOR ALL
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id());

DROP POLICY IF EXISTS comments_org ON comments;
CREATE POLICY comments_org ON comments
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id() AND user_id = app_user_id());

DROP POLICY IF EXISTS dashboards_org ON dashboards;
CREATE POLICY dashboards_org ON dashboards
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id() AND user_id = app_user_id());

-- Audit log is append-only for the API role: it can insert and read, never update or delete.
DROP POLICY IF EXISTS audit_read ON audit_log;
CREATE POLICY audit_read ON audit_log FOR SELECT USING (org_id = app_org_id());
DROP POLICY IF EXISTS audit_insert ON audit_log;
CREATE POLICY audit_insert ON audit_log FOR INSERT WITH CHECK (org_id = app_org_id());

DROP POLICY IF EXISTS analytics_org ON analytics_events;
CREATE POLICY analytics_org ON analytics_events
    USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id());

-- Accepting an invitation happens before the user belongs to the org, so it runs as a
-- narrowly scoped SECURITY DEFINER function instead of loosening the invitations policy.
CREATE OR REPLACE FUNCTION accept_invitation(p_token text, p_user_id int)
RETURNS TABLE (org_id int, role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
#variable_conflict use_column
DECLARE inv invitations%ROWTYPE;
BEGIN
    SELECT * INTO inv FROM invitations i
     WHERE i.token = p_token AND i.accepted_at IS NULL
       AND i.created_at > now() - interval '7 days'
       AND lower(i.email) = (SELECT lower(u.email) FROM users u WHERE u.id = p_user_id);
    IF NOT FOUND THEN
        RAISE EXCEPTION 'invalid_invitation';
    END IF;
    INSERT INTO memberships (org_id, user_id, role) VALUES (inv.org_id, p_user_id, inv.role)
        ON CONFLICT (org_id, user_id) DO NOTHING;
    UPDATE invitations SET accepted_at = now() WHERE id = inv.id;
    RETURN QUERY SELECT inv.org_id, inv.role;
END $$;
