# Architecture

## Components

```
Browser ──► Gateway / ingress ──► Web (Next.js)
                     └── /api ──► API (FastAPI) ──► PostgreSQL
Windows agent           ────────►      │       └──► Redis ──► Worker, scheduler (Celery) ──► SMTP
                                       └── signed URLs (Phase 6) ──► Private object storage
```

The backend is a modular monolith. The API, worker, scheduler and migration job are one image with
different commands, so they scale separately and always run the same code.

| Module | Responsibility | Since |
|---|---|---|
| `core` | Settings, database, security, errors, rate limits, logging | Phase 1 |
| `health`, `worker`, `notifications` | Probes, job queue, email | Phase 1 |
| `auth` | Accounts, sessions, tokens, tenant context | Phase 2 |
| `organizations` | Organizations, settings, members, roles | Phase 2 |
| `audit` | Append-only audit log | Phase 2 |
| `structure` | Departments, teams, locations, schedules, holidays | Phase 3 |
| `employees` | Employee records, invitations, employee portal | Phase 3 |
| `devices` | Linking, device credentials, heartbeat, device events | Phase 4 |

Later phases add `attendance`, `activity`, `screenshots`, `analytics`,
`ai`, `billing`, `reports` and `admin`.

## Tenant isolation

Two independent layers protect customer data:

1. **API.** The client names an organization in the path or the `X-Organization-ID` header.
   `resolve_tenant` looks up the signed-in user's membership and answers 404 without one. Queries
   also filter by that organization.
2. **Database.** The request then sets `app.current_org_id` for its transaction. PostgreSQL row-level
   security hides every other tenant's rows, even from a query that forgot its filter. The API
   refuses to start with a role that could bypass this.

Setting the context per transaction keeps pooled connections from carrying it to the next request.

## Decisions

| Decision | Reason |
|---|---|
| One Next.js application, not three | The admin app, employee portal and super-admin area share sign-in, components and API client. They are separate route areas. The super-admin area can still get its own hostname at the ingress. |
| Refresh token in an HttpOnly cookie, access token in memory | A script injected into the page cannot read the long-lived credential. |
| Sessions checked on every request | Sign-out, removal and disabling take effect at once, for one indexed query. |
| Repeat window for refresh tokens | Reloading a page can drop the response with the new cookie. The same successor is returned for 30 seconds while it is unused. Any other reuse ends the session. |
| Commit before the response | FastAPI normally finishes dependencies after responding, which would report a failed commit as success. |
| Email tokens created by the worker | Tokens never pass through the queue, and response time does not reveal whether an account exists. |
| Tokens in the `#` part of links | Browsers do not send it to servers, so tokens stay out of access logs. |
| Rate limits fail closed | They guard credentials. Without Redis, sign-in answers 503. |
| SeaweedFS as local object storage | MinIO's open-source repository is archived. The application uses only the S3 API. |
| `user_sessions` instead of `employee_sessions` | Sessions belong to a user, who can be in several organizations. |
