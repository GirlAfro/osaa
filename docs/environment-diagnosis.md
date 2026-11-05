# Environment and runtime diagnosis

Assessment date: 2026-11-03

## Verified checks and actual results

- Compose metadata on the running containers identifies project `pci_dss_audit`, working directory `C:\PCI_DSS_AUDIT`, and the single Compose file `C:\PCI_DSS_AUDIT\docker-compose.yml`.
- Compose services are `db`, `backend`, and `frontend`.
- The intended environment-file location is the repository-root `.env`, as documented by `README.md` and used by Compose's default lookup. The CLI invocation could not resolve the required values; no environment values were displayed.
- The Compose interpolation variable names reported by the configuration are `POSTGRES_PASSWORD`, `JWT_SECRET`, `CORS_ORIGINS`, `OSAA_DEMO_PASSWORD`, and `APP_ENV`. Required interpolation names are `POSTGRES_PASSWORD` and `OSAA_DEMO_PASSWORD`; the others have defaults in Compose.
- These are Compose interpolation variables. The resulting `DATABASE_URL`, `JWT_SECRET`, `CORS_ORIGINS`, `OSAA_DEMO_PASSWORD`, and `APP_ENV` are passed into the backend container; the database service receives `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`.
- Docker metadata confirms the project configuration file and working directory above. Quiet validation with `docker compose config --quiet` could not complete because required interpolation variables were unavailable to the CLI process.
- Backend container is running and its configured command is Alembic upgrade, seed, then Uvicorn.
- PostgreSQL container is running and healthy.
- `GET http://localhost:8001/api/health` returned HTTP 200 with non-sensitive body `{"status":"ok"}`.
- Source inspection shows `/api/health` is application-only; it returns a constant status and does not check database connectivity.
- A read-only SQL query executed through the backend application's SQLAlchemy engine returned database `osaa` and user `osaa`. This verifies application-side connectivity to the intended PostgreSQL service without exposing credentials.
- `pg_isready` reported PostgreSQL accepting connections.
- Alembic current revision and repository head are both `64465d0f63ea`; no revision discrepancy was found.
- The stopped frontend container is `pci_dss_audit-frontend-1`.
- Frontend termination metadata: exit code 137, `OOMKilled=false`, empty Docker state error, memory limit 0 (unlimited), started 2026-10-24T08:05:15.985057428Z, finished 2026-10-25T20:59:06.32583582Z.
- Frontend command was `sh -c npm install && npm run dev -- --host 0.0.0.0`, with port `5173/tcp` published to host port 5173.
- Frontend logs show npm install completed, Vite started successfully twice, and reported ready on port 5173. No application exception or Vite startup failure appears in the selected logs.

## Remaining failures

- The frontend is not currently running.
- Compose CLI validation cannot run until the root `.env` is accessible to that CLI process.
- Frontend browser availability, backend tests, and frontend production build remain unverified.
- No migrations were applied during this diagnostic.

## Most likely frontend failure cause

Exit code 137 commonly indicates an external SIGKILL, but it does not prove an out-of-memory kill. Here, Docker reports `OOMKilled=false` and no memory limit is configured; logs show Vite became ready and contain no application crash. The most likely explanation is an external/container lifecycle termination (for example Docker Desktop/project shutdown or forced termination) after successful startup, rather than a frontend code or Vite startup error. This remains a diagnosis, not a confirmed root cause.

## Correct Compose invocation and proposed actions requiring approval

- With the existing root `.env` available, use `docker compose -f C:\PCI_DSS_AUDIT\docker-compose.yml config --quiet` for non-secret validation.
- Use `docker compose -f C:\PCI_DSS_AUDIT\docker-compose.yml ps` and narrowly scoped logs for status inspection.
- The smallest recovery action would be to start only the existing frontend service with the same Compose project and configuration, without rebuilding or recreating other services. This was not performed.
- Do not create replacement credentials, overwrite `.env`, apply migrations, reset the database, delete volumes, or run `down -v`.

## Safe test/build execution plan

- Backend test command is `pytest` from `backend/` (or `python -m pytest` after configuring the project interpreter).
- The test fixture creates a temporary SQLite database under pytest's `tmp_path`, overrides the application's `get_db` dependency, and uses a test JWT secret. It does not target the running PostgreSQL database, so it is suitable for isolated execution once the Python environment is configured.
- Frontend build command is `npm run build` from `frontend/`. Run it against the existing working tree without changing dependencies.
- Execute these checks only after confirming the selected Python environment and frontend dependencies are available; record results separately from runtime verification.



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

