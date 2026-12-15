# Demonstration deployment

This procedure creates a separate demonstration instance from
`docker-compose.deploy.yml`. It does not use the local Compose file,
the local `.env`, the local database volume, or development seed data.

## Prerequisites and files

On the Ubuntu VPS, install Docker Engine and the Docker Compose plugin.
Copy the repository deployment files, including `docker-compose.deploy.yml`,
`.env.deploy.example`, `backend/Dockerfile`, `backend/app/`, `backend/alembic/`,
and `backend/data/`.

Create the deployment environment file without printing it:

```bash
cp .env.deploy.example .env.deploy
chmod 600 .env.deploy
```

Set the required deployment values in `.env.deploy`:

- `OSAA_DEPLOY_POSTGRES_DB`, `OSAA_DEPLOY_POSTGRES_USER`, and
  `OSAA_DEPLOY_POSTGRES_PASSWORD` identify the isolated PostgreSQL service.
- `OSAA_DEPLOY_DATABASE_URL` is the application URL for that service. It uses
  the Compose host `db`, PostgreSQL port `5432`, database `osaa_demo`, and
  user `osaa_demo_user`. Percent-encode reserved characters in the URL
  password, while keeping the PostgreSQL password value itself unencoded.
- `OSAA_DEPLOY_JWT_SECRET` must be a new deployment-only secret.
- `OSAA_DEPLOY_CORS_ORIGINS` is a comma-separated list of trusted browser
  origins, for example the final HTTPS origin without a trailing path.
- Keep `OSAA_DEPLOY_AI_PROVIDER=mock` for the initial verification.

Compose is always invoked with the deployment environment explicitly:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml config
```

Review the generated service names and networks without copying its output
into tickets or logs. Empty required values are rejected by Compose.

## Build and initialize

Build the deployment images:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml build
```

Start only PostgreSQL and wait for its health check:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml up -d db
docker compose --env-file .env.deploy -f docker-compose.deploy.yml ps db
```

Run migrations as the one-shot service. Do not start the backend until this
command exits successfully:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml up migrate
```

Initialize the complete PCI DSS catalogue using the deployment-guarded
importer. It updates existing requirement identifiers, creates only missing
criteria, never deletes criteria, and prints only counts:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml run --rm --no-deps backend python -m app.scripts.import_deployment_catalogue
```

Repeat the command only when a catalogue refresh is intended. A repeat with
unchanged resources reports unchanged records. Confirm in the criteria UI
that the expected requirements display their testing procedures before
creating an engagement.

Create the first administrator interactively after catalogue initialization:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml run --rm --no-deps backend python -m app.scripts.create_deployment_admin
```

The command prompts for the e-mail, name, password, and hidden password
confirmation. It refuses non-production or non-deployment targets and does
not overwrite an existing user or administrator.

## Start and verify the instance

Start the application services:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml up -d backend frontend
docker compose --env-file .env.deploy -f docker-compose.deploy.yml ps
```

Put the separately managed HTTPS reverse proxy in front of loopback port
`8080`. Do not publish PostgreSQL or the backend port. Verify, through the
HTTPS origin, administrator login, engagement creation, criteria procedures,
workpaper loading, evidence upload, and report download. Refresh a direct
client-side route to confirm the frontend fallback works.

Verify upload persistence by checking the application after a backend restart:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml restart backend
docker compose --env-file .env.deploy -f docker-compose.deploy.yml ps
```

Use an encrypted, access-controlled backup process for the deployment
PostgreSQL volume and uploads volume. Store backups outside the VPS and test
restoration in a separate disposable environment; never use a reset or volume
removal command as a backup procedure.

## Safe restart

For a normal application restart, rebuild only when an image changed and then
restart the application services. Keep the migration service completed and
run it explicitly for a new migration before restarting the backend:

```bash
docker compose --env-file .env.deploy -f docker-compose.deploy.yml restart backend frontend
```

Do not run development Compose commands against this deployment instance and
do not enable automatic demo seeding.
