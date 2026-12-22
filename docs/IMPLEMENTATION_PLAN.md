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
| 5. Attendance and activity | Done, except items listed below |
| 6. Screenshots | Done, except a trial on an ordinary PC |
| 7. Live dashboard | Done |
| 8. Analytics and reports | Done |
| 9. AI summaries | Done, except a trial with a real provider |
| 10. Billing and subscriptions | Done, except a trial with a real provider |
| 11. Platform administration and notifications | Next |
| 12 to 14 | `NOT_STARTED` |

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
| Monitoring policies: default, team, employee | `VERIFIED` |
| Notice made from the policy, accepted again after changes | `VERIFIED` |
| Active, idle and break time, limited to working hours | `VERIFIED` with the real agent core on Linux |
| Idle time, program in front and its name, on Windows | `TESTED` on GitHub's Windows Server |
| Website domains in Edge and Chrome, not in private windows | `TESTED` with both browsers on GitHub's Windows Server |
| Website domains in other browsers, or not in English | `NOT_STARTED` |
| Attendance, lateness, corrections | `VERIFIED` |
| Leave records | `TESTED` |
| Screenshot policy: interval, deletion time, exclusions | `VERIFIED` |
| Upload with short-lived signed addresses, checks of the image, private storage | `VERIFIED` with the real agent core on Linux |
| Capture, visible windows, private windows, red dot on the icon | `TESTED` on GitHub's Windows Server, except the red dot, which nobody has seen yet |
| Gallery by hour and as a grid, access history, deletion | `VERIFIED` |
| Employees see their own pictures and who opened them | `VERIFIED` |
| Deletion when the time is over, from storage and database | `TESTED` |
| Attendance, Activity and Monitoring pages, own day on "My work" | `VERIFIED` |
| Live page: states, filters, news within seconds, lost connection | `VERIFIED` with the real agent core on Linux |
| Employee details: profile, live state, attendance, usage, pictures, computers, changes | `VERIFIED` |
| Overview with live numbers, average times and computers with problems | `VERIFIED` |
| Live page only for one's own teams | `TESTED` |
| Employees see their live state and download their own data | `VERIFIED` |
| Analytics: attendance, working time, overtime, comparison of periods and groups | `VERIFIED` |
| Categories for programs and websites, with rules for domains | `VERIFIED` |
| Reports as CSV and PDF, in the background, with links that expire | `VERIFIED` |
| Reports only about one's own teams, also after a change of teams | `TESTED` |
| Deletion of report files after 7 days | `TESTED` |
| AI: consent, codes instead of names, limits, own teams only, deletion | `TESTED` |
| AI: summaries and questions with checked numbers, and their page | `VERIFIED` with a stand-in for the provider |
| AI: quality of the texts with a real provider | `IMPLEMENTED`, needs a key |
| Reports by schedule and email, notifications | `NOT_STARTED`, planned for Phase 11 |
| Plans, trial, limits for seats, features, storage and AI | `VERIFIED` |
| Subscribe, upgrade, downgrade, cancel, invoices | `VERIFIED` with a stand-in for the provider: subscribe, cancel, invoices. The others `TESTED` |
| Webhooks: signature, repetition, lost messages | `TESTED` |
| Payments with a real Razorpay account | `IMPLEMENTED`, needs keys |
| Tax invoices, individual Enterprise plans | `NOT_STARTED` |
| Subscription report | `TESTED` |
| Time partitions and load test for activity data | `NOT_STARTED`, moved to Phase 12 |
| Device linking, credentials, rotation, revocation | `VERIFIED` with the real agent core on Linux |
| Heartbeat, connection history, device problems | `VERIFIED` |
| Computers page, and computers on "My work" | `VERIFIED` |
| Agent core: encrypted storage, offline queue, retries | `TESTED` |
| Agent on Windows: icon, windows, Data Protection, start detection | `TESTED` on GitHub's Windows Server |
| Installer: install, start, update, remove | `TESTED` on GitHub's Windows Server |
| Agent on an employee's Windows 10 or 11 PC, with a real shutdown | `IMPLEMENTED`, needs a trial |
| Signed installer and automatic updates | `NOT_STARTED`, need a certificate |
| Public website: landing page, pricing | `VERIFIED` |
| Public website: features, security, contact | `NOT_STARTED` |
| Multi-factor authentication | `NOT_STARTED` |

## Phase 11: next

1. A separate area for the platform's own staff: organizations, subscriptions, plans and prices, usage, and the health of the system.
2. Individual plans, such as Enterprise, for single organizations.
3. Support access to an organization only for a limited time, with a reason, and visible in that organization's audit log.
4. Notifications in the application and by email, with settings for each person.
5. Reports and AI summaries by schedule.

Done when no role inside an organization can reach the platform area, support access ends by itself, and every action there
is recorded.

## Risks

| Risk | Response |
|---|---|
| The Windows parts have not run on an employee's PC | Their logic is in a library that is tested on Linux, and CI runs the rest on Windows Server. A trial on a real PC is still needed. |
| Unsigned installers trigger Windows warnings, and updates need signing | A code-signing certificate before the first pilot. |
| A browser update can hide the address bar from the agent | The tests run on the browser versions that GitHub installs. The agent then records no website, and never a wrong one. |
| Activity data grows quickly | Attendance is stored for each day already. Time partitions and a load test in Phase 12. |
| Monitoring law differs by country and state | Neutral defaults, notices and retention. Legal review before a pilot. |
| Screenshots can show private content | Exclusions on the computer, none while a browser could be private, short retention, access history. A program that is not on the exclusion list can still show something private. |

## What is needed from you

| Item | Needed for |
|---|---|
| Windows PC for trials | Now, to confirm Phases 4 to 6 |
| Code-signing certificate | Before a pilot, and for automatic updates |
| Razorpay account with test keys, final prices, and advice on GST | Now, to try Phase 10 with a real provider |
| Key from the Claude Console, and the decision on what data may be sent | Now, to try Phase 9 with a real provider |
| Domain, SMTP service, Kubernetes cluster, managed PostgreSQL, S3 bucket | Phase 13, or earlier for staging |

Work that does not depend on an item continues without it.
