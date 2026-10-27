# OSAA – OnSite Assessment Assistant

OSAA is a thesis prototype supporting PCI DSS assessors during onsite assessments. It uses fictional data only.

## Run with Docker Compose

1. Copy `.env.example` to `.env` and replace the `JWT_SECRET`, `POSTGRES_PASSWORD`, and `OSAA_DEMO_PASSWORD` placeholders with local-only values. Keep `.env` untracked.
2. Run `docker compose up --build` from the repository root.
3. Open <http://localhost:5173>. The page reports the backend health at `/api/health`.

The backend API is available at <http://localhost:8001>; PostgreSQL data and uploaded files are stored in named volumes.
