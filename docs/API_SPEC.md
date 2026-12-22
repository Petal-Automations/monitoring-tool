# API

Base path: `/api/v1`. The exact schema is in [openapi.json](openapi.json). A development server
also shows it at `/api/docs`; staging and production do not.

## Conventions

- **Authentication.** Send `Authorization: Bearer <access token>`. Tokens last 10 minutes.
  `POST /auth/refresh` renews them with the refresh cookie.
- **Organization.** Endpoints outside `/organizations/{id}` need the `X-Organization-ID` header.
- **Errors.** `{"error": {"code", "message", "request_id", "details"}}`. `details` lists invalid
  fields. An ID from another tenant answers 404, like one that does not exist.
- **Lists.** `page` and `page_size` (at most 100) in, `items`, `total`, `page` and `page_size` out.
- **Rate limits.** Status 429 with `Retry-After`.

## Implemented

| Endpoint | Permission |
|---|---|
| `POST /auth/register`, `/auth/verify-email`, `/auth/resend-verification` | Public |
| `POST /auth/login`, `/auth/refresh`, `/auth/forgot-password`, `/auth/reset-password` | Public |
| `POST /auth/logout`, `/auth/change-password`, `GET /auth/me` | Signed in |
| `GET /auth/sessions`, `DELETE /auth/sessions/{id}` | Signed in |
| `GET, POST /organizations` | Signed in |
| `GET /organizations/{id}`, `GET /organizations/{id}/settings` | `organization.read` |
| `PATCH /organizations/{id}`, `PATCH /organizations/{id}/settings` | `organization.update` |
| `GET /members` | `members.read` |
| `PATCH, DELETE /members/{id}` | `members.manage` |
| `GET /roles`, `GET /roles/permissions` | `roles.read` |
| `POST /roles`, `PATCH, DELETE /roles/{id}` | `roles.manage` |
| `GET /audit-logs` | `audit.read` |
| `GET /departments`, `/locations`, `/teams`, `/schedules`, `/holidays` | `organization.read` |
| `POST` on those, `PATCH` and `DELETE` on one of them (a holiday has no `PATCH`) | `structure.manage` |
| `GET /employees`, `GET /employees/{id}` | `employees.read` |
| `POST /employees`, `PATCH, DELETE /employees/{id}` | `employees.manage` and `employees.read_all` |
| `POST /employees/invitations` | `members.invite` |
| `POST /invitations/preview`, `/invitations/accept` | Public, with the emailed token |
| `GET /devices`, `GET /devices/{id}` | `devices.read` |
| `POST /devices/enrollments`, `POST /devices/{id}/revoke` | `devices.manage` |
| `POST /devices/enroll/preview`, `/devices/enroll` | Public, with the token from the link |
| `POST /devices/{id}/heartbeat`, `/events`, `/credentials` | Device credential |
| `GET /employee/dashboard`, `/employee/monitoring-status`, `/employee/devices` | Own employee record |

Without `employees.read_all`, a caller sees only employees in the teams they lead, and any other
employee answers 404. The same limit applies to their computers. `DELETE /employees/{id}` deactivates: it ends access and keeps the record.

`/health/live`, `/health/ready` and `/metrics` are outside `/api` and are not routed publicly.

## Planned, and changes from the brief

The other endpoints in the brief arrive with their phases. These differ:

- An organization's audit log is `GET /audit-logs`. `/admin/*` is reserved for platform
  administrators, so that a tenant role can never match a platform route.
- Employees have their own endpoints under `/employees`. A member is a person who can sign in,
  and an employee is a person whose work is recorded. One person can be either or both.
- An employee can use several computers, so the endpoint is `/employee/devices` and returns a list.
- `PATCH /devices/{id}/policy` arrives with monitoring policies in Phase 5.
