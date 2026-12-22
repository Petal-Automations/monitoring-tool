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
| 4. Windows agent foundation | Done, except signing and automatic updates |
| 5. Attendance and activity | Next |
| 6 to 14 | `NOT_STARTED` |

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
| Device linking, credentials, rotation, revocation | `VERIFIED` with the real agent core on Linux |
| Heartbeat, connection history, device problems | `VERIFIED` |
| Computers page, and computers on "My work" | `VERIFIED` |
| Agent core: encrypted storage, offline queue, retries | `TESTED` |
| Agent on Windows: icon, windows, Data Protection, start detection | `TESTED` on GitHub's Windows Server |
| Installer: install, start, update, remove | `TESTED` on GitHub's Windows Server |
| Agent on an employee's Windows 10 or 11 PC, with a real shutdown | `IMPLEMENTED`, needs a trial |
| Signed installer and automatic updates | `NOT_STARTED`, need a certificate |
| Public website: landing page | `VERIFIED` |
| Public website: features, pricing, security, contact | `NOT_STARTED` |
| Multi-factor authentication | `NOT_STARTED` |

## Phase 5: next

1. Monitoring policies: what is collected, for whom and during which hours, with the notice for the
   employee generated from the policy.
2. Active and idle time, without recording input. Breaks that the employee starts in the agent.
3. The program in the foreground, and website domains where a policy allows it, with exclusions
   applied on the computer.
4. Attendance and work sessions from these events, kept apart from active, idle and break time.
5. Adjustments with a reason and an audit entry, and leave records.
6. Time partitions and a load test for the event tables.

Done when a working day with breaks, idle time and a lost connection gives the right attendance, active,
idle and break durations, and nothing is collected outside the policy.

## Risks

| Risk | Response |
|---|---|
| The Windows parts have not run on an employee's PC | Their logic is in a library that is tested on Linux, and CI runs the rest on Windows Server. A trial on a real PC is still needed. |
| Unsigned installers trigger Windows warnings, and updates need signing | A code-signing certificate before the first pilot. |
| Browsers do not offer the current website to other programs reliably | Decide in Phase 5 between UI Automation and a browser extension, after a trial. |
| Activity data grows quickly | Time partitions and daily summaries, with a load test in Phase 5. |
| Monitoring law differs by country and state | Neutral defaults, notices and retention. Legal review before a pilot. |
| Screenshots can show private content | Exclusions on the computer, short retention, audited access. |

## What is needed from you

| Item | Needed for |
|---|---|
| Windows PC for trials | Now, to confirm Phase 4 |
| Code-signing certificate | Before a pilot, and for automatic updates |
| Payment gateway account with test keys | Phase 10 |
| AI provider key, and the decision on what data may be sent | Phase 9 |
| Domain, SMTP service, Kubernetes cluster, managed PostgreSQL, S3 bucket | Phase 13, or earlier for staging |

Work that does not depend on an item continues without it.
