# Architecture

This document collects the architecture sections of the [README](../README.md) in one place for someone about to change TerraGrid.

## How it works

### 1. System overview

```mermaid
flowchart LR
    U[Planner / researcher] -->|browser or phone| W[React app]
    W -->|JWT over HTTPS| A[FastAPI]
    A -->|"SET app.org_id<br/>as terragrid_app"| P[(PostgreSQL<br/>Row-Level Security)]
    A -->|retrieved rows only| C[Claude API]
    A -->|https + SSRF checks| X[External data APIs]
```

TerraGrid keeps **public baseline data** (visible to everyone) and **organization data** (visible only to that organization) in the same tables. The database decides which rows each request can see.

### 2. What a user does

```mermaid
flowchart TD
    S[Sign in] --> E[Explorer: pick indicator and year]
    E --> M[Select a city on the map or in the ranking]
    M --> P[City panel: all indicators + team comments]
    E --> D[Dashboard: compare up to 5 cities]
    D --> R[Download CSV report]
    D --> SV[Save view for the team]
    S --> AI[Ask the AI assistant]
    AI --> REF[Answer with cited data rows]
    S --> UP[Data: validate and import CSV / Excel / API]
    UP --> E
    S --> T[Team: invite, manage roles, audit log, analytics]
```

### 3. How a request is authorized

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    B->>API: GET /api/indicators/map (Bearer JWT)
    API->>API: Verify JWT signature and expiry
    API->>DB: set_config('app.user_id'), set_config('app.org_id')
    API->>DB: SELECT role FROM memberships (RLS-filtered)
    alt not a member any more
        API-->>B: 401
    else role too low for endpoint
        API-->>B: 403
    else allowed
        API->>DB: SELECT indicators ... (RLS adds org filter)
        DB-->>API: public rows + this org's rows only
        API-->>B: 200 JSON
    end
```

### 4. Data import

```mermaid
stateDiagram-v2
    [*] --> Uploaded: CSV / Excel / API JSON
    Uploaded --> Parsed: read with Pandas
    Parsed --> Rejected: missing columns or unreadable
    Parsed --> Validated: check every row
    Validated --> Rejected: any row invalid (row-level errors returned)
    Validated --> Stored: all rows valid
    Stored --> Audited: audit_log entry
    Audited --> [*]
    Rejected --> [*]: nothing is imported
```

Imports are **all-or-nothing**, so a half-imported file can never skew a comparison.

### 5. AI assistant

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant DB as PostgreSQL
    participant C as Claude
    U->>API: "How have emissions changed in Delhi and Berlin?"
    API->>API: Detect metric (co2_emissions) and regions
    API->>DB: Fetch matching rows (RLS applies)
    DB-->>API: rows, numbered [1]..[n]
    alt ANTHROPIC_API_KEY set
        API->>C: System prompt + rows + question
        C-->>API: Answer citing [n]
    else no key or API error
        API->>API: Deterministic summary of the same rows
    end
    API-->>U: Answer + references table
```

### 6. Invitations

```mermaid
sequenceDiagram
    participant A as Admin
    participant API as FastAPI
    participant N as New teammate
    participant DB as PostgreSQL
    A->>API: POST /api/team/invitations {email, role}
    API->>DB: INSERT invitation (random token)
    API-->>A: accept link
    A->>N: shares link
    N->>API: POST /api/team/invitations/accept {token}
    API->>DB: accept_invitation(token, user) SECURITY DEFINER
    DB->>DB: check token, 7-day expiry, matching email
    DB-->>API: org_id, role
    API-->>N: new JWT for that organization
```

---

## Architecture

### Full-stack view

```mermaid
flowchart LR
    subgraph Browser
        UI[Pages: Explorer · Dashboard · Assistant · Data · Team]
        AC[AuthProvider]
        H[useApi hook]
        UI --> H
        UI --> AC
    end
    subgraph API[FastAPI]
        R1[auth] --- R2[data] --- R3[datasets] --- R4[team] --- R5[insights]
        SEC[security.py: JWT + require_role]
        DBS[db.py: session + RLS context]
        ING[services/ingest.py]
        AIS[services/assistant.py]
    end
    subgraph PG[PostgreSQL]
        T1[(organizations · users · memberships · invitations)]
        T2[(regions · datasets · indicators)]
        T3[(comments · dashboards · audit_log · analytics_events)]
    end
    H -->|/api| API
    R3 --> ING
    R5 --> AIS
    API --> DBS --> PG
```

### Database schema

```mermaid
erDiagram
    organizations ||--o{ memberships : has
    users ||--o{ memberships : has
    organizations ||--o{ invitations : sends
    organizations ||--o{ datasets : owns
    datasets ||--o{ indicators : contains
    regions ||--o{ indicators : measured_in
    regions ||--o{ comments : about
    organizations ||--o{ comments : scoped_to
    organizations ||--o{ dashboards : saves
    organizations ||--o{ audit_log : records
    organizations ||--o{ analytics_events : records
```

`datasets.org_id` and `indicators.org_id` are `NULL` for the public baseline. RLS allows reading `org_id IS NULL OR org_id = app_org_id()` and writing only `org_id = app_org_id()`.

---

## State management

| State | Where it lives | Why |
| --- | --- | --- |
| Signed-in user, role, organization | `lib/auth.tsx` (React context) | Needed by the layout and by role-aware buttons on every page |
| Session token | `localStorage` | Survives reloads; cleared on sign-out or any 401 |
| Server data (regions, indicators, datasets, members) | `lib/hooks.ts` `useApi` per component | Each view fetches what it shows, with loading and error states |
| Selected indicator, year, regions | Component state | Local to one view |
| Saved dashboards | PostgreSQL `dashboards` table | Shared with the whole organization |
| Analytics events | Sent fire-and-forget to `/api/analytics/events` | Never blocks the UI |

The UI hides actions a role cannot perform, but **every permission is enforced by the API and the database**. The UI check is only a convenience.

---
