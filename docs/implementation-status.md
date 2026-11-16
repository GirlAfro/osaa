# Implementation status

Assessment date: 2026-11-03. Repository inspection only; application code was not changed.

## VERIFIED

- Worktree: `main`, ahead of `origin/main` by one commit.
- Existing uncommitted changes: modified `backend/app/main.py`, `backend/app/schemas.py`; untracked `backend/app/api/engagements.py`, `backend/app/services/masking.py`, `backend/tests/test_pan_sanitisation.py`, and `Microsoft/`.
- Backend: FastAPI under `backend/`; frontend: React/Vite/TypeScript under `frontend/`.
- `backend/app/main.py` defines `GET /api/health` and registers auth, users, and engagements routers.
- Frontend has one health-status landing page calling `/api/health`.
- Alembic and three migration revisions are present. Backend tests are present under `backend/tests/`.
- User-confirmed basic backend API response is verified. The repository identifies `/api/health` as that endpoint, but this inspection did not independently reproduce it.

## PRESENT BUT UNVERIFIED

- Compose defines PostgreSQL 16 (`db`), FastAPI/Uvicorn (`backend`), and Vite (`frontend`) services with named volumes.
- `backend/Dockerfile` runs `alembic upgrade head`, `python -m app.seed`, then Uvicorn on port 8000.
- Backend settings use Pydantic Settings with `.env` and process-environment overrides. Compose supplies PostgreSQL configuration; code has a SQLite fallback URL for local development.
- The untracked sanitisation endpoint/code redacts PAN-like candidates, warns on Luhn failures, and logs an audit event. Runtime effectiveness and integration are unverified.
- `frontend/package.json` has `npm run dev`, `npm run build`, and `npm run preview`.
- Pytest and frontend build were not run: Python environment configuration did not complete.

## MISSING

- Verified end-to-end Docker startup.
- Verified PostgreSQL migration run.
- Verified browser-level frontend-to-backend flow beyond the health-call code.
- Evidence that thesis-scope application features are complete; the visible frontend is currently only a health-status landing page.

## BLOCKED

- Docker remains unresolved: definitions exist, runtime success is not established.
- Runtime checks require working Docker/Compose and local ignored environment configuration. Secrets are intentionally omitted.
- Automated Python verification is blocked by incomplete Python environment setup.

## Actual stack

- Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2, Alembic, Pydantic Settings, psycopg, JWT, Argon2, multipart uploads.
- React 18, TypeScript, Vite, Mantine, React Router, TanStack React Query.
- PostgreSQL 16 in Compose; SQLite fallback locally.

## Existing startup commands

From the repository root: `docker compose up --build`.

Backend container: `alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000`.

Frontend container: `npm install && npm run dev -- --host 0.0.0.0`.

README instructs creating local ignored `.env` from `.env.example`; values are not reproduced here.

## Files inspected

`README.md`, `.env.example`, `.gitignore`, `.vscode/settings.json`, `docker-compose.yml`; backend Dockerfile, requirements, config, database, routes, models, schemas, services, migrations, and tests; frontend package/config/source files. No `AGENTS.md` was found.

## Proposed next diagnostic checks

1. Confirm Docker Desktop/Engine and Compose, then run `docker compose config` without printing environment values.
2. With local ignored environment values, run Compose and capture service health/exit status plus non-secret errors.
3. Verify database health, Alembic head, `/api/health`, and frontend separately.
4. Configure Python, install backend requirements, run pytest from `backend/`, then run `npm run build` from `frontend/`.
5. Record dated pass/fail results here; never commit `.env` or expose credentials.

## Latest diagnostic update — 2026-11-03

- Docker Engine access was confirmed through the existing Compose project. Backend and PostgreSQL are running; frontend is stopped with exit code 137.
- `GET http://localhost:8001/api/health` returned HTTP 200 and `{"status":"ok"}`.
- The health endpoint is application-only and does not test PostgreSQL.
- A read-only SQL query through the backend SQLAlchemy engine reached PostgreSQL database `osaa`; `pg_isready` also passed.
- Alembic current revision equals repository head: `64465d0f63ea`.
- Frontend metadata reports `OOMKilled=false`, no Docker state error, no memory limit, and logs show Vite reached ready state. Exit 137 therefore does not establish an OOM failure; external container termination is the leading diagnosis.
- Detailed evidence and the safe next-step plan are in `docs/environment-diagnosis.md`.

## Latest recovery attempt — 2026-11-03

- `C:\PCI_DSS_AUDIT\.env` is present and readable by the current CLI process.
- Detected names only: `CORS_ORIGINS`, `JWT_SECRET`.
- Required missing Compose interpolation variable names: `POSTGRES_PASSWORD`, `OSAA_DEMO_PASSWORD`.
- No values were printed, changed, or generated.
- Compose quiet validation and `docker compose -p pci_dss_audit -f C:\PCI_DSS_AUDIT\docker-compose.yml --env-file C:\PCI_DSS_AUDIT\.env config --quiet` were not run because required configuration is incomplete.
- `docker compose start frontend` was not run because validation did not succeed.
- Authorised input required: add local values for `POSTGRES_PASSWORD` and `OSAA_DEMO_PASSWORD` to the existing root `.env`. Do not replace the file or change the database password.

## Frontend recovery attempt — 2026-11-03

- Authorised command attempted: `docker start pci_dss_audit-frontend-1`.
- Outcome: failed before startup because Docker could not bind host port `5173`: Windows reported that access to the socket was forbidden.
- No container recreation, rebuild, restart of backend/database, database change, migration, volume operation, or dependency fix was performed.
- Container status after the attempt: exited with code `137`; no new start occurred.
- Existing recent logs were inspected. They show npm install completed and Vite previously reported ready on port `5173`; no frontend application exception was present.
- Host port `5173` had no listening process in the diagnostic check.
- Request to `http://localhost:5173`: connection failed; no HTTP status was returned.
- Browser rendering: NOT VERIFIED. Browser opening failed because the frontend was not listening.
- Remaining blockers: host port `5173` cannot currently be bound, and the root Compose `.env` remains incomplete with missing names `POSTGRES_PASSWORD` and `OSAA_DEMO_PASSWORD`.
- Next action requiring approval: diagnose the Windows/Docker port-binding restriction and select an authorised recovery path. Do not change the Compose port mapping or recreate the container without explicit approval.

## Part 0 feature inspection — 2026-11-04

### Authentication — WORKING

- Login endpoint: `POST /api/auth/login` using OAuth2 form fields; normalizes the username/email and rejects unknown or inactive users.
- Password hashing: Argon2 via `argon2-cffi`; passwords are stored as `password_hash`, never returned by `UserOut`.
- JWT creation: PyJWT access tokens contain subject, issued-at, and expiry claims.
- Token checking: bearer token dependency decodes and validates required claims, resolves the user, and rejects missing, invalid, expired, or inactive-user tokens.
- Roles: stored on `users.role`; request schemas allow `admin`, `lead_assessor`, and `assessor`. System-role dependencies enforce authorization.
- Verified by passing login, wrong-password, inactive-user, token-required, user-list, and role-authorization tests.

### Seeded demo users — WORKING

- Seed definitions exist for these usernames and roles only:
  - `admin@osaa.local` — `admin`
  - `lead@osaa.local` — `lead_assessor`
  - `assessor@osaa.local` — `assessor`
  - `outsider@osaa.local` — `assessor`
- Seed behavior is idempotent and refuses production mode.
- Tests verify the seeded user count, engagement membership count, evidence count, and outsider exclusion. Passwords are intentionally not recorded.

### Users and roles — WORKING / PRESENT BUT UNTESTED

- User listing endpoint: `GET /api/users`, authenticated, returns active users without password hashes — WORKING.
- User creation endpoint: `POST /api/users`, administrator-only, validates the role literal and records an audit event — WORKING; covered by passing tests for administrator creation and assessor rejection.
- Assessor role — WORKING for authentication and authorization paths covered by tests.
- Administrator role — WORKING for the tested user-creation authorization path.
- Lead Assessor role — PRESENT BUT UNTESTED as a distinct end-to-end system-role workflow.
- Reviewer role — PRESENT BUT UNTESTED/MISSING as a named role. The code has `lead_assessor` as a system role and `lead` as an engagement membership role, but no separate `reviewer` role literal was found.

### Engagements — PRESENT BUT UNTESTED / MISSING

- Engagement model exists with client, location, purpose, scope, dates, AI consent, status, creator, members, evidence, observations, and audit-log relationships.
- Engagement membership model exists with unique user/engagement pairing and `lead` or `assessor` membership roles.
- Seed creates one fictional engagement and assigns the lead and assessor users.
- Membership checks and lead checks are covered by passing tests; these model/dependency paths are WORKING.
- No general engagement create/list/update/member-management API router was found in the visible backend API.
- The currently untracked engagements router exposes only `POST /api/engagements/{engagement_id}/sanitise`, which requires authentication and engagement membership. Its PAN sanitisation behavior is covered by the passing suite.

### Evidence — PRESENT BUT UNTESTED / MISSING

- Evidence model exists with type, title, source metadata, collection timestamp/user, notes, engagement relationship, and observation relationship.
- Attachment model exists with filename, storage path, SHA-256, size, content type, uploader, and timestamp.
- Seed creates three fictional evidence records.
- Upload directory configuration and a Docker upload volume are present.
- No evidence CRUD endpoint, attachment upload/download endpoint, or file-storage service endpoint was found in the visible API routers.
- Therefore evidence data structures are PRESENT BUT UNTESTED at runtime, while evidence and attachment HTTP workflows are MISSING.

### Test result

- User-provided execution inside `pci_dss_audit-backend-1`: `python -m pytest -q`.
- Tests folder was present at `/app/tests`.
- Result: **15 passed, 1 warning, 6.67 seconds**.
- The warning is a Starlette deprecation warning concerning the installed httpx/TestClient combination; it did not fail the suite.
- Tests use temporary SQLite databases and dependency overrides, not the running PostgreSQL database.

## Part 1 engagement management implementation — 2026-11-05

- Existing untracked `backend/app/api/engagements.py` was committed as-is before extension in commit `5df94b2` (`Add engagement sanitisation router`).
- Added engagement endpoints without changing auth, seed, or sanitisation logic:
  - `POST /api/engagements` for administrators and lead assessors; creator is added as engagement lead.
  - `GET /api/engagements` with member scoping and administrator-wide listing.
  - `GET /api/engagements/{id}` with membership-only access and 404 for non-members.
  - `PATCH /api/engagements/{id}` for engagement leads, limited to scope, dates, status, and AI consent.
  - `POST /api/engagements/{id}/members` and `DELETE /api/engagements/{id}/members/{user_id}` for leads, with last-lead protection.
- Added Pydantic patch/output handling and audit events for engagement creation, updates, member addition, and member removal.
- Added `backend/tests/test_engagements.py` covering creation, list scoping, outsider 404, assessor update denial, member add/remove, audit events, and last-lead protection.
- The existing running backend container was inspected and does not contain the new router extension or test file because it predates the current worktree and has no source bind mount.
- Current worktree tests were executed in an ephemeral container using the existing backend image and a read-only `backend/` mount; no dependencies were installed and running services were not changed.
- Test result: **29 passed, 2 warnings in 68.50 seconds**.
- Warnings: existing Starlette/httpx TestClient deprecation and pytest cache write failure caused by the intentional read-only mount. Neither failed a test.
- The existing running container was not restarted or replaced, so its previously observed 15-test result remains a result for the older container contents, not the new Part 1 implementation.

### Part 0 correction note — 2026-11-05

The earlier 15-test result came from a stale backend container image and did not include the PAN sanitisation tests. PAN sanitisation was first verified in the Part 1 run, where all 7 PAN sanitisation tests passed. The 16th existing pre-Part-1 test is `test_health_returns_ok` in `backend/tests/test_main.py`.

## Part 2 criteria, evidence upload, and PDF extraction — 2026-11-06

### VERIFIED

- Added a `Criterion` model with `id`, `standard_version` defaulting to `4.0.1`, `requirement_id`, `title`, and `assessment_question`.
- Added three idempotent placeholder criteria in `backend/app/seed.py` using `TBD-01`, `TBD-02`, and `TBD-03`; no PCI DSS requirement wording was invented.
- Added member-only evidence upload, list, and detail endpoints under `/api/engagements/{id}/evidence`.
- Upload validation checks PDF, PNG, and JPEG signatures, enforces the configurable maximum size (default 10 MB), uses server-generated storage names, and records hash, size, content type, uploader, timestamp, optional criterion, and status.
- PDF pages are extracted with `pdf_text`; pages without text are recorded as `NEEDS_OCR` without failing the upload. Audit events record the operation without file content.
- Added synthetic files and manifest under `test-data/`.
- Full backend suite executed in an isolated temporary Docker image with the worktree mounted read-only: **37 passed, 2 warnings, 105.36 seconds**. The suite included upload authorization, signature/type/size rejection, SHA-256 persistence, PDF page extraction, blank-page handling, and cleanup checks.

### PRESENT BUT UNVERIFIED

- The new migration has not been applied to the running PostgreSQL database, so the running application/database does not yet verify the new criteria, evidence columns, or page table.
- The currently running backend container predates these source changes and was not restarted or replaced.
- Frontend-to-backend evidence integration and browser rendering were not tested in this task.

### MISSING

- OCR implementation is intentionally not included.
- DLP and AI processing are intentionally not included.

### BLOCKED

- Database verification is blocked until the migration is reviewed and separately approved for application.
- The migration to review is `backend/alembic/versions/8b7f5c2e9a10_criteria_evidence_storage.py`; it is **created but not applied**.
- The test run emitted two deprecation warnings: the existing Starlette/httpx TestClient warning and the deprecated FastAPI 413 status constant used by the oversized-file path.

## Part 3 local OCR for images and scanned PDF pages — 2026-11-07

### VERIFIED

- Added Tesseract English to `backend/Dockerfile` and added `pytesseract`, `pypdfium2`, and Pillow to `backend/requirements.txt`.
- PNG and JPEG uploads are OCR-processed after signature and dimension validation. OCR text is stored in `evidence_pages` with method `ocr`.
- OCR word bounding boxes are stored with text, x, y, width, and height in `evidence_page_words`.
- PDF pages with no extractable text are rendered with pypdfium2 and OCR-processed; successful pages change from `NEEDS_OCR` to method `ocr`.
- Enforced a maximum of 20 PDF pages and 4000x4000 pixels per image/rendered page with HTTP 413 responses using `HTTP_413_CONTENT_TOO_LARGE`.
- OCR failures set evidence status to `FAILED` and store a bounded failure reason; failed evidence is not marked `EXTRACTED`.
- Replaced `test-data/screenshot.png` with an 800x400 synthetic screenshot containing the approved test PAN and a non-card reference number; updated `test-data/manifest.csv`.
- Full backend suite ran in a separate OCR test image with `backend/` mounted read-only and `test-data/` mounted read-only: **41 passed, 1 warning, 158.25 seconds**.

### PRESENT BUT UNVERIFIED

- The running application container was not rebuilt or restarted, so OCR is not yet verified through the currently running service.
- The new OCR migration has not been applied to PostgreSQL.

- Browser/frontend upload### Detector update — v3

- `DETECTOR_VERSION` is now `pan-redactor-v3-luhn-windows`.
- Text and OCR use the same run/window Luhn core. It checks every 13–19 digit window, prefers the longest non-overlapping valid windows, preserves failed candidates for later review, and records Luhn failures without storing digits.

## Part 4 PAN DLP sanitisation approval and database-at-rest controls — 2026-11-11

### VERIFIED

- `Evidence.status` is widened from `String(20)` to `String(40)` in the model and in the existing unapplied migration `e7f8a9b0c1d2`; no new migration was created.
- The same migration adds nullable `sanitisation_decided_by` (FK to `users.id`), `sanitisation_decided_at` (`timestamptz`), and `sanitisation_comment` (`Text`), with reverse operations in `downgrade()`.
- PDF text is sanitised by `sanitize_pan_candidates()` before assignment to `evidence_pages.text` in `_store_text()`.
- OCR words belonging to a Luhn-valid 13–19 digit PAN are stored as `[PAN_REDACTED]`; bounding-box coordinates are retained. This covers split OCR words and separator-containing words while excluding date-like OCR tokens.
- Approval and rejection persist the deciding user, UTC timestamp, and approval/rejection comment. Existing `sanitisation_approve` and `sanitisation_reject` audit events remain in place.
- Approve, reject, sanitisation inspection, and sanitised-image access use the evidence membership guard; approval operations require membership role `assessor` or `lead`. `manual_check_confirmed=true` is enforced in the approve endpoint when `manual_check_required` is true, returning HTTP 400 otherwise.
- Tests directly query `evidence_pages.text` and `evidence_page_words.text` after a PAN upload and reject any Luhn-valid 13–19 digit sequence.
- The full suite ran against disposable PostgreSQL 16 with `test-data` mounted read-only: **48 passed, 1 warning, 183.41 seconds**. The warning is the existing Starlette/httpx TestClient deprecation warning.

### PRESENT BUT UNVERIFIED

- Migration `e7f8a9b0c1d2` remains unapplied by design; this task did not alter any database schema.

## Part 5 PAN DLP union masking — 2026-11-13

### VERIFIED

- `_scan_group_run` now masks the union of overlapping Luhn-valid windows, preventing an adjacent number from winning selection while leaving PAN digits exposed.
- `candidate_count` continues to report the number of non-overlapping PANs selected by the greedy scan.
- Luhn failures that overlap a masked span no longer require manual review; standalone failures still do.
- The detector warning now documents the supported 13–19 digit range, and `DETECTOR_VERSION` is `pan-redactor-v4-union`.
- Added targeted leak, seeded 2000-case property, date-prefix, invalid-PAN, and OCR word-index coverage.
- Full backend suite ran against a fresh disposable PostgreSQL 16 container with `test-data/` mounted read-only: **59 passed, 1 warning, 108.75 seconds**. No migration was run.
