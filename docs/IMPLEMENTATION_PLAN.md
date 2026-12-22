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
| 1. Foundation | Done, except that CI has not run |
| 2. Sign-in and multi-tenancy | Done, except MFA |
| 3. Organization and employee management | Next |
| 4 to 14 | `NOT_STARTED` |

## Feature status

| Feature | Status |
|---|---|
| Settings, logs, errors, health, metrics | `VERIFIED` |
| Docker Compose stack | `VERIFIED` on Linux |
| Setup script for Windows | `TESTED` in PowerShell on Linux |
| CI workflow | `IMPLEMENTED`, linted, needs GitHub to run |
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
| Public website: landing page | `VERIFIED` |
| Public website: features, pricing, security, contact | `NOT_STARTED` |
| Multi-factor authentication | `NOT_STARTED` |

## Phase 3: next

1. Departments, teams, locations, holidays and work schedules.
2. Employees, with profile, manager and department, separate from sign-in accounts.
3. Invitations by email, with a role that the inviter may grant.
4. Team scope for managers and supervisors, enforced in queries. Today their roles cover the whole
   organization.
5. Employee portal: own profile, schedule and monitoring status.

Done when an owner can invite an employee who then signs in and sees only their own portal, and a
team manager cannot see another team.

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
| GitHub repository access | Running CI now |
| Windows PC for trials | Phase 4 |
| Code-signing certificate | Phase 4, before a pilot |
| Payment gateway account with test keys | Phase 10 |
| AI provider key, and the decision on what data may be sent | Phase 9 |
| Domain, SMTP service, Kubernetes cluster, managed PostgreSQL, S3 bucket | Phase 13, or earlier for staging |

Work that does not depend on an item continues without it.
