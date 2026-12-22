# Development

## Tools

Docker with Compose, Python 3.13 with [uv](https://docs.astral.sh/uv/), Node.js 24, and the
.NET 10 SDK for the Windows agent.

## Layout

| Path | Contents |
|---|---|
| `backend/app/` | API and worker, one package per module |
| `backend/migrations/` | Alembic migrations |
| `frontend/web/` | Next.js application |
| `desktop-agent/` | Windows agent, see [WINDOWS_AGENT.md](docs/WINDOWS_AGENT.md) |
| `infrastructure/` | Gateway and database setup files |
| `docs/openapi.json` | API schema, generated from the code |

## Backend checks

The tests use a real PostgreSQL and Redis. They empty the database they connect to, and they stop if
its URL does not contain `test`. Start both once:

```sh
docker run -d --name wp-test-pg -p 127.0.0.1:55432:5432 \
  -e POSTGRES_PASSWORD=admin-test -e POSTGRES_DB=workpulse_test \
  -e WP_OWNER_PASSWORD=owner-test -e WP_APP_PASSWORD=app-test \
  -v "$PWD/infrastructure/postgres/init-roles.sh:/docker-entrypoint-initdb.d/init-roles.sh:ro" \
  postgres:17-alpine
docker run -d --name wp-test-redis -p 127.0.0.1:56379:6379 redis:8-alpine
docker run -d --name wp-test-s3 -p 127.0.0.1:58333:8333 \
  -e AWS_ACCESS_KEY_ID=test-access -e AWS_SECRET_ACCESS_KEY=test-secret-test-secret \
  chrislusf/seaweedfs:latest server -s3 -dir=/data -ip.bind=0.0.0.0
```

Then set the environment and run the checks:

```sh
export WP_ENVIRONMENT=test
export WP_DATABASE_URL=postgresql+psycopg://workpulse_app:app-test@127.0.0.1:55432/workpulse_test
export WP_MIGRATION_DATABASE_URL=postgresql+psycopg://workpulse_owner:owner-test@127.0.0.1:55432/workpulse_test
export WP_REDIS_URL=redis://127.0.0.1:56379/0
export WP_PUBLIC_WEB_URL=http://localhost:3000
export WP_JWT_SECRET=test-only-secret-test-only-secret-0000
export WP_S3_ENDPOINT_URL=http://127.0.0.1:58333
export WP_S3_BUCKET=workpulse-test
export WP_S3_ACCESS_KEY=test-access
export WP_S3_SECRET_KEY=test-secret-test-secret
cd backend
uv sync
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```

## Frontend checks

```sh
cd frontend/web
npm ci
npm run format:check && npm run lint && npm run typecheck && npm test
```

The end-to-end tests drive a browser against the running Compose stack. One of them also runs the
real core of the Windows agent, and is skipped without `E2E_AGENT`:

```sh
dotnet build ../../desktop-agent/tests/WorkPulse.Agent.Harness -o /tmp/agent
export E2E_AGENT=/tmp/agent/WorkPulse.Agent.Harness.dll
npx playwright install chromium
npm run e2e
```

The tests of AI summaries and of billing need stand-ins for the providers, and are skipped without them. No test uses a real
one, and the payment page of the stand-in takes test money:

```sh
docker compose -f compose.yaml -f compose.e2e.yaml up -d --wait
```

Set `E2E_BROWSER_PATH` to use an installed Chrome or Chromium instead.

For live reload, run `API_ORIGIN=http://localhost:8000 npm run dev` with the API running on that
port, and set the API's `WP_PUBLIC_WEB_URL` to `http://localhost:3000`.

## Security checks

```sh
uv run --no-project --with httpx --with pyjwt --with "schemathesis>=4.36" python scripts/security_check.py
```

It needs the running system with the stand-ins, `docker compose -f compose.yaml -f compose.e2e.yaml up -d --wait`, and attacks it for about 90 seconds: missing and forged tokens, other
organizations, private addresses, headers, huge requests, and thousands of unusual requests as a customer, as
the staff and as a computer. It adds organizations of its own, so never use a system with real data. With `--throwaway`
it also tries to change plans.

GitHub runs it for each push, together with scans of the packages, the images, the repository and the code (CodeQL).

## Failure, backup and load checks

These use the running system. The first two stop parts of it for some seconds, and none may run against a system that people use.

```sh
docker compose up -d --wait
uv run --no-project --with httpx --with pyjwt python scripts/failure_check.py  # about 80 seconds
uv run --no-project --with httpx --with pyjwt python scripts/backup_check.py   # about a minute
uv run --no-project --with httpx --with pyjwt python scripts/alert_check.py    # five minutes, needs compose.monitoring.yaml
```

The load test needs a system of its own. Its commands are at the top of `scripts/load_test.py`.

## Settings

All backend settings are in `backend/app/core/config.py` and use the `WP_` prefix. In staging and
production the application refuses to start with plain HTTP addresses, an example secret, wildcard
CORS or SMTP without TLS.

| Variable | Needed by | Purpose |
|---|---|---|
| `WP_ENVIRONMENT` | all | `development`, `test`, `staging` or `production` |
| `WP_DATABASE_URL` | API, worker, scheduler | Connection as `workpulse_app` |
| `WP_MIGRATION_DATABASE_URL` | migration job only | Connection as `workpulse_owner` |
| `WP_REDIS_URL` | all | Rate limits and job queue |
| `WP_PUBLIC_WEB_URL` | all | Origin of the web application |
| `WP_JWT_SECRET` | all | Signs access tokens, at least 32 characters |
| `WP_ENCRYPTION_KEY`, `WP_ENCRYPTION_PREVIOUS_KEY` | API | Encrypts the keys of authenticator apps. Required when deployed. Without it, development uses `WP_JWT_SECRET` |
| `WP_SMTP_*`, `WP_EMAIL_FROM` | worker | Outgoing email |
| `WP_AI_*` | API, AI worker | Optional AI provider, see [AI](docs/AI.md) |
| `WP_BILLING_*`, `WP_TRIAL_DAYS` | API, worker | Optional payment provider, see [BILLING](docs/BILLING.md) |
| `FORWARDED_ALLOW_IPS` | API | Proxies whose `X-Forwarded-For` is trusted (read by Uvicorn) |

## Common changes

**Change the schema.** Edit the models, run `uv run alembic revision --autogenerate -m "..."`, then
add the `GRANT` and, for a tenant table, the row-level security policy by hand. Two tests fail if a
migration differs from the models or a tenant table has no policy.

**Change the API.** Run `./scripts/export-openapi.sh` to update the schema and the frontend types.
CI fails if they are out of date.

**Add a permission.** Add it to `backend/app/organizations/permissions.py`, enforce it on an
endpoint, and write a migration that grants it to the built-in roles of existing organizations.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `run scripts/setup-env first` | There is no `.env`. Run the setup script. |
| `password authentication failed` after deleting `.env` | The database volume keeps the old passwords. `docker compose down -v` starts over and **deletes local data**. |
| API stops with `bypasses row-level security` | `WP_DATABASE_URL` uses the owner or a superuser. Use `workpulse_app`. |
| Sign-in answers 429 | A rate limit. Wait, or clear local limits with `docker compose exec redis redis-cli --scan --pattern 'rl:*'` and `DEL`. |
| No email arrives | Run `docker compose logs worker`, then look at http://localhost:8025. |
| A payment does not arrive | See [BILLING](docs/BILLING.md#when-something-is-wrong). |
| An AI summary stays at "Reading the numbers" | Run `docker compose logs ai-worker`. |
| A report stays at "Waiting to start" | Run `docker compose logs report-worker`. It is a separate worker for the `reports` queue. |
| Port 8080 is in use | Change `WP_PORT` in `.env`. |
