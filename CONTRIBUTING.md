# Contributing

Thanks for taking the time to improve this project. This guide explains how to set it up, the conventions the code follows and what a pull request needs.

## Setup

1. Install Python 3.12+, Node 22+ and PostgreSQL 16 (or use `docker compose up --build`).
2. Follow **Getting started → Local development** in the [README](README.md).
3. Run the tests once before changing anything, so you know they pass on your machine:
   ```bash
   cd backend && pytest -q
   cd frontend && npm run build && npx playwright test
   ```

## Branches and commits

- Branch from `main`: `feature/<short-name>`, `fix/<short-name>` or `docs/<short-name>`.
- Keep commits small and focused. Write the subject in the imperative, e.g. `Add CSV export to comparison table`.
- Reference an issue in the body when there is one.

## Code conventions

**Backend (Python)**
- Every endpoint declares its access level with `Depends(get_current_user)` or `Depends(require_role(...))`.
- Any new table holding organization or user data **must** have Row-Level Security enabled and a policy in `db/schema.sql`. Add a test that proves another organization or user cannot read it.
- Use bound parameters (`:name`) in SQL. Never build SQL from request values with string formatting.
- Validate request bodies with Pydantic models and return clear `HTTPException` messages.
- Record security-relevant changes with the `audit()` helper.

**Frontend (TypeScript + React)**
- Keep components typed. `npm run build` runs `tsc` and must pass with no errors.
- Use the shared UI primitives in `src/components/ui.tsx` so styles stay consistent.
- Every interactive element must be reachable by keyboard and have an accessible name. Prefer real `<button>` and `<a>` elements.
- Role checks in the UI are only hints; the API must enforce the rule.

## Tests

- New backend behaviour needs a pytest test in `backend/tests/`.
- New user-facing flows need a Playwright test in `frontend/e2e/`, and it must pass on both the desktop and mobile projects.
- Tests run against a real PostgreSQL. Do not mock the database for permission tests.

## Pull requests

Before opening a PR, check that:

- [ ] `pytest -q` passes
- [ ] `npm run build` passes
- [ ] `npx playwright test` passes
- [ ] new tables have RLS policies and isolation tests
- [ ] the README is updated if behaviour, setup or endpoints changed

Describe **what** changed, **why**, and **how you tested it**. Add screenshots for UI changes.

## Reporting security issues

Please do not open a public issue for a security problem. Contact the maintainer directly with steps to reproduce.
