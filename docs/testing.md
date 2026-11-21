# Testing Guide

## Purpose
Run the automated backend test suite against a throwaway PostgreSQL 16
database, so the live demo database is never touched.

Proven result: 62 passed, exit code 0 (16 Nov 2026).

## Rules
- TEST_DATABASE_URL must NEVER point at the live database (the compose
  `db` service) or use the password from `.env`.
- Tests use a separate container, `pci-dss-audit-test-db`, with the
  password `testpass`. It is deleted after every run.
- test-data is mounted read-only at `/test-data`.

## Run the tests (PowerShell, from C:\PCI_DSS_AUDIT)

```powershell
docker compose build backend
docker rm -f pci-dss-audit-test-db 2>$null
docker run -d --name pci-dss-audit-test-db -e POSTGRES_PASSWORD=testpass -e POSTGRES_DB=osaa postgres:16
Start-Sleep -Seconds 8
docker run --rm --network container:pci-dss-audit-test-db -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 -e TEST_DATABASE_URL=postgresql+psycopg://postgres:testpass@localhost:5432/osaa -v "C:\PCI_DSS_AUDIT\backend:/app" -v "C:\PCI_DSS_AUDIT\test-data:/test-data:ro" -w /app pci_dss_audit-backend python -m pytest -q -rs -p no:cacheprovider; $code=$LASTEXITCODE
docker rm -f pci-dss-audit-test-db | Out-Null
"Exit code: $code"
```

## Reading the result
- Success: `N passed`, 0 failed, 0 errors, and `Exit code: 0`.
- Failure: copy the last 30 lines for review. Do not commit.
- A connection error on the first test means the database was not ready:
  increase Start-Sleep to 15 and run again.

## Clean up leftovers
docker rm -f pci-dss-audit-test-db

## Before every merge
1. Tests pass (above).
2. Back up the live database:
   docker exec pci_dss_audit-db-1 pg_dump -U osaa -d osaa -f /tmp/backup.sql
   docker cp pci_dss_audit-db-1:/tmp/backup.sql backups\backup_before_pack_X.sql
3. Apply migrations manually: docker compose exec backend alembic upgrade head
