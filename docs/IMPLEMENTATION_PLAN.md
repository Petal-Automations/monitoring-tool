# Implementation plan

Status values: `NOT_STARTED`, `IN_PROGRESS`, `IMPLEMENTED` (code exists), `TESTED` (automated tests
pass), `VERIFIED` (also inspected in the running Compose stack).

## Phase 0: findings

The project started with no existing code, so there was nothing to reuse or preserve. The brief's
technology stack is used as written, with the deviations listed in
[ARCHITECTURE.md](ARCHITECTURE.md).

## Phases

| Phase | Status |
|---|---|
| 0. Inspection and planning | Done |
| 1. Foundation | Done |
| 2. Sign-in and multi-tenancy | Done, except MFA |
| 3. Organization and employee management | Done, except items listed below |
| 4. Windows agent foundation | Next |
| 5 to 14 | `NOT_STARTED` |

## Feature status

| Feature | Status |
|---|---|
| Settings, logs, errors, health, metrics | `VERIFIED` |
| Docker Compose stack | `VERIFIED` on Linux |
| Setup script for Windows | `TESTED` in PowerShell on Linux |
| CI workflow | `VERIFIED` on GitHub |
| Registration, email verification, sign-in, sign-out | `VERIFIED` |
| Refresh rotation and reuse detection | `VERIFIED` |
| Password reset | `VERIFIED` |
| Password change, session list | `TESTED` |
| Organizations and settings | `VERIFIED` |
| Members: list, change role, remove | `TESTED` |
| Configurable roles | `VERIFIED` |
| Audit log | `VERIFIED` |
| Tenant isolation in API and database | `TESTED` |
| Purge of expired sessions and tokens | `TESTED` |
| Departments, teams, team leads, locations | `VERIFIED` |
| Work schedules, including night shifts, and holidays | `VERIFIED` |
| Employees: create, change, deactivate | `VERIFIED` |
| Employees: activate again | `TESTED` in the API |
| Invitations by email | `VERIFIED` |
| Team scope for managers and supervisors | `VERIFIED` |
| Employee portal: record, schedule, holidays, monitoring status | `VERIFIED` |
| Bulk import of employees | `NOT_STARTED` |
| Company domains | `NOT_STARTED` |
| Leave records | `NOT_STARTED`, planned with attendance in Phase 5 |
| Public website: landing page | `VERIFIED` |
| Public website: features, pricing, security, contact | `NOT_STARTED` |
| Multi-factor authentication | `NOT_STARTED` |

## Phase 4: next

1. Windows agent in C#: a visible tray application, with its logic in a platform-neutral library.
2. Enrollment with a one-time code created by an administrator, and a separate credential per device.
3. Heartbeats, device status, and revoking a device.
4. Monitoring policies and the notice that an employee sees before anything is collected.
5. An encrypted offline queue with retries.

Done when an enrolled agent shows its state to the employee, reports to the server, and stops working
as soon as an administrator revokes it. No activity is collected before Phase 5.

## Risks

| Risk | Response |
|---|---|
| The agent cannot be run or tested on Linux | Keep its logic in a platform-neutral library with tests. Test Windows calls on a GitHub Windows runner and on a real PC. |
| Unsigned installers trigger Windows warnings, and updates need signing | A code-signing certificate before the first pilot. |
| Browsers do not offer the current website to other programs reliably | Decide in Phase 5 between UI Automation and a browser extension, after a trial. |
| Activity data grows quickly | Time partitions and daily summaries, with a load test in Phase 5. |
| Monitoring law differs by country and state | Neutral defaults, notices and retention. Legal review before a pilot. |
| Screenshots can show private content | Exclusions on the computer, short retention, audited access. |

## What is needed from you

| Item | Needed for |
|---|---|
| Windows PC for trials | Phase 4 |
| Code-signing certificate | Phase 4, before a pilot |
| Payment gateway account with test keys | Phase 10 |
| AI provider key, and the decision on what data may be sent | Phase 9 |
| Domain, SMTP service, Kubernetes cluster, managed PostgreSQL, S3 bucket | Phase 13, or earlier for staging |

Work that does not depend on an item continues without it.
