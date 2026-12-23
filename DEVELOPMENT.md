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

## Live reload

In `frontend/web`, run `API_ORIGIN=http://localhost:8000 npm run dev` with the API running on that
port, and set the API's `WP_PUBLIC_WEB_URL` to `http://localhost:3000`.

## Tests

[TESTING](docs/TESTING.md) has every check and its command. [TROUBLESHOOTING](docs/TROUBLESHOOTING.md) helps when something does not start.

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
| `WP_AGENT_INSTALLER` | API | Optional: a file or an `https` address with the installer of the agent, instead of the published one |
| `WP_JWT_SECRET` | all | Signs access tokens, at least 32 characters |
| `WP_ENCRYPTION_KEY`, `WP_ENCRYPTION_PREVIOUS_KEY` | API | Encrypts the keys of authenticator apps. Required when deployed. Without it, development uses `WP_JWT_SECRET` |
| `WP_SMTP_*`, `WP_EMAIL_FROM` | worker | Outgoing email |
| `WP_AI_*` | API, AI worker | Optional AI provider, see [AI](docs/AI.md) |
| `WP_BILLING_*`, `WP_TRIAL_DAYS` | API, worker | Optional payment provider, see [BILLING](docs/BILLING.md) |
| `CONTACT_EMAIL` | web | The address on the public contact page |
| `FORWARDED_ALLOW_IPS` | API | Proxies whose `X-Forwarded-For` is trusted (read by Uvicorn) |

## Common changes

**Change the schema.** Edit the models, run `uv run alembic revision --autogenerate -m "..."`, then
add the `GRANT` and, for a tenant table, the row-level security policy by hand. Two tests fail if a
migration differs from the models or a tenant table has no policy.

**Change the API.** Run `./scripts/export-openapi.sh` to update the schema and the frontend types.
CI fails if they are out of date.

**Add a permission.** Add it to `backend/app/organizations/permissions.py`, enforce it on an
endpoint, and write a migration that grants it to the built-in roles of existing organizations.
