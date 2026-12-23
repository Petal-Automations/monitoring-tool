# Testing

GitHub runs everything below for each push, except the load test. Production data never belongs in a test.

| Question | Check | Where it runs |
|---|---|---|
| Does each rule of the API hold, also between organizations? | Backend checks | Real PostgreSQL, Redis and object storage |
| Do whole workflows work for a person? | Browser tests | The complete system in Docker Compose, with the real core of the agent |
| Does the agent record only what it may? | Agent tests | The core on any system, the rest on Windows |
| Does the installed agent work for an employee? | `windows_check.py` | The real program and the real server on one Windows computer |
| Do installing, updating and going back work on a computer? | `test.ps1`, `test-update.ps1` | A disposable Windows computer |
| Can somebody get in? | Security checks | The complete system |
| Is anything lost when a part fails? | Failure and backup checks | The complete system |
| Does an outage reach a person? | `alert_check.py` | The complete system with [monitoring](MONITORING.md) |
| Does the trial server set itself up? | `server_check.py` | [One machine](ONLINE_SERVER.md), over https |
| Can it be upgraded, rolled back and restored? | `cluster_check.py` | A throwaway [cluster](DEPLOYMENT.md) |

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

## Agent checks

```sh
cd desktop-agent
dotnet format WorkPulse.Agent.slnx --verify-no-changes
dotnet test tests/WorkPulse.Agent.Core.Tests    # On Windows without the path, for all tests
```

`installer\test.ps1` and `installer\test-update.ps1` install and remove programs, so run them only on a
disposable Windows computer. The same goes for `scripts/windows_check.py`: it clicks through the windows of the
installed agent, from linking to a break, and then asks the real server what has arrived. See [WINDOWS_AGENT](WINDOWS_AGENT.md#build-and-test).

## Not tested

A real payment provider, AI provider, mail service and cluster in a cloud, and the agent on an ordinary
Windows PC. The tests use stand-ins for the first two. [IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) lists the status of each feature.
