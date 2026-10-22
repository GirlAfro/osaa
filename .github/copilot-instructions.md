# OSAA – OnSite Assessment Assistant: rules for Copilot

## Project

A web app that supports PCI DSS assessors (QSAs) during the onsite phase of an assessment.
It follows the Business Process Auditing Toolkit (BPATK) and the PCI SSC guidance
"Integrating Artificial Intelligence in PCI Assessments" (2025). This is a bachelor's thesis prototype.
Only fictional data is used.

## Stack

- Backend: Python 3.12, FastAPI, SQLAlchemy 2.0 (typed Mapped[] style), Pydantic v2, Alembic, PostgreSQL 16.
- Auth: Argon2 password hashing (argon2-cffi), JWT bearer tokens (PyJWT).
- Frontend: React 18 + TypeScript + Vite + Mantine v7 + React Router + TanStack Query.
- Tests: pytest + FastAPI TestClient with a temporary SQLite database.
- Run: Docker Compose (db, backend, frontend).

## Folder layout

backend/app/{main.py, config.py, database.py, models.py, schemas.py, security.py, deps.py, seed.py}
backend/app/api/{auth, users, engagements, evidence, observations}.py
backend/app/services/{audit.py, files.py} (Sprint 2 adds lifecycle, rule_check, ai_gateway, masking, export)
backend/tests/
frontend/src/{api, pages, components}

## Roles

- System roles on User: "admin", "lead_assessor", "assessor".
- Engagement roles on EngagementMember: "lead", "assessor".
- Only a lead_assessor can create an engagement; the creator becomes its "lead".
- Administrators manage users but are never engagement members and cannot see engagement content.

## Security rules (always apply)

- Every engagement endpoint must check that the current user is a member of that engagement.
  Return 404 (not 403) for non-members so they cannot learn the engagement exists.
- Lead-only actions (edit engagement, add members, view activity log) must check role "lead".
- Every create/update/delete writes an AuditLog row via services/audit.log(). Never update or delete AuditLog rows.
- Uploaded files: stream to disk, compute SHA-256, enforce a size limit, sanitise the filename.
- No secrets in code. Read all settings from environment variables (pydantic-settings).
- Pydantic request models use extra="forbid".

## Domain rules (always apply)

- Evidence types: "interview", "document", "record", "observation".
- Observations follow BPATK section 8: criteria, requirement_ref, requirement_text, observation_text,
  problem, cause, conclusion_category (existence|compliance|effectiveness|economy|efficiency), severity (major|minor).
- Observations have NO recommendation field. Never add one.
- Observation status: draft | checked | approved | locked | withdrawn. Only draft/checked can be edited.
  Locked observations can never be edited.
- AI (Sprint 2): never call an AI provider directly; always use services/ai_gateway.py.
  AI output is always a suggestion until a user accepts, edits or rejects it.

## Code style

- Small functions, type hints everywhere, docstrings on services.
- Write or update pytest tests for every endpoint and service you change.
- Do not change files unrelated to the current task.
