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
| 2. Sign-in and multi-tenancy | Done |
| 3. Organization and employee management | Done, except items listed below |
| 4. Windows agent foundation | Done, except signing |
| 5. Attendance and activity | Done, except items listed below |
| 6. Screenshots | Done, except a trial on an ordinary PC |
| 7. Live dashboard | Done |
| 8. Analytics and reports | Done |
| 9. AI summaries | Done, except a trial with a real provider |
| 10. Billing and subscriptions | Done, except a trial with a real provider |
| 11. Platform administration and notifications | Done, except items listed below |
| 12. Tests for security, load and quality | Done |
| 13. Deployment and monitoring | Done in a test cluster. Nothing runs in a real one yet |
| 14. Final acceptance | Done. Not ready for production, see [RELEASE_REPORT](RELEASE_REPORT.md) |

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
| Platform area: organizations, plans and prices, accounts, history, health | `VERIFIED` |
| Suspend an organization, end a trial, disable an account | `TESTED` |
| Support access: request, answer, time limit, only looking, audit entries | `VERIFIED` |
| Notifications in the application, settings for each person | `VERIFIED` |
| Notifications by email, with retries and a state for each | `VERIFIED` with a local mail server |
| Notices about computers, attendance, subscription | `TESTED` |
| Reports by schedule | `VERIFIED`: creating and deleting. The runs are `TESTED` |
| AI summaries by schedule | `TESTED` with a stand-in for the provider |
| Changing the configuration of the server in the browser | `NOT_STARTED` on purpose. The health page shows what is set |
| Plans, trial, limits for seats, features, storage and AI | `VERIFIED` |
| Subscribe, upgrade, downgrade, cancel, invoices | `VERIFIED` with a stand-in for the provider: subscribe, cancel, invoices. The others `TESTED` |
| Webhooks: signature, repetition, lost messages | `TESTED` |
| Payments with a real Razorpay account | `IMPLEMENTED`, needs keys |
| Individual plans, such as Enterprise | `VERIFIED` |
| Tax invoices | `NOT_STARTED` |
| Subscription report | `TESTED` |
| Load test for activity data | `VERIFIED`. Time partitions are not needed yet, see [DATABASE.md](DATABASE.md) |
| Device linking, credentials, rotation, revocation | `VERIFIED` with the real agent core on Linux |
| Heartbeat, connection history, device problems | `VERIFIED` |
| Computers page, and computers on "My work" | `VERIFIED` |
| Agent core: encrypted storage, offline queue, retries | `TESTED` |
| Agent on Windows: icon, windows, Data Protection, start detection | `VERIFIED` on GitHub's Windows Server, with the real server |
| Installer: install, start, update, remove | `VERIFIED` on GitHub's Windows Server |
| Agent on an employee's Windows 10 or 11 PC, with a real shutdown | `IMPLEMENTED`, needs a trial |
| Automatic updates with a signature, and the way back | `VERIFIED` on GitHub's Windows Server |
| Installer signed for Windows | `NOT_STARTED`, needs a certificate |
| Public website: landing page, features, how it works, security, pricing, contact | `VERIFIED` |
| API calls of each organization, for the staff of the platform | `TESTED` |
| Second step for sign-in, required for the staff of the platform | `VERIFIED` |
| Retention times, and deletion of employees, organizations and accounts | `VERIFIED` |
| Backup, restore, and a comparison of both | `VERIFIED` with Docker Compose |
| Behaviour when the database, Redis, storage or a program fails | `VERIFIED` with Docker Compose |
| Helm chart: install, upgrade, way back, network rules | `VERIFIED` in a test cluster (k3s) |
| Encrypted backup by schedule, and its restore | `VERIFIED` in a test cluster |
| Metrics, dashboard, 16 alerts, alerts by email | `VERIFIED` with Docker Compose. The 5 rules for Kubernetes are `TESTED` |
| Error tracking | `TESTED` with a stand-in |
| Publishing of images, staging and production through GitHub | `IMPLEMENTED`. The last two wait for a cluster |
| An organization requires the second step from its members | `NOT_STARTED` |

## Phase 12: done

| Test | Command | Result on 2026-12-22 |
|---|---|---|
| Attacks and unusual requests | `scripts/security_check.py` | All passed, over 6,000 unusual requests for each kind of caller |
| Load | `scripts/load_test.py` | One API process serves about 1,600 computers on 4 shared cores. Pages at most 1.05 seconds with 3.7 million rows |
| Failures | `scripts/failure_check.py` | Every confirmed record was there once. It found that reports failed for good when the storage was away for a moment, and that the gateway waited over 20 seconds for a missing API. Both are fixed |
| Backup and restore | `scripts/backup_check.py` | All tables, rules, rights and files were equal |

GitHub repeats all of them for each push, except the load test. [TESTING](TESTING.md) has the full commands.

## Phase 13: done

| Test | Command | Result on 2026-12-22 |
|---|---|---|
| The whole life in a cluster | `scripts/cluster_check.py` | Installed in 16 seconds. No request failed during an upgrade, two broken versions and the way back, and every record of a computer was there once. The encrypted backup came back with all tables and rules |
| Every alert | `promtool test rules` | All 16 fire when they should, and none in a healthy system |
| A real outage | `scripts/alert_check.py` | One email when the API stopped, and one when it was back |

GitHub repeats all of them for each push. No cluster of a cloud provider, managed database or public certificate has been tried.

## Phase 14: done

[RELEASE_REPORT](RELEASE_REPORT.md) has the results, the 27 points of the brief and what is missing for production.

## Risks

| Risk | Response |
|---|---|
| The Windows parts have not run on an employee's PC | Their logic is in a library that is tested on Linux, and CI runs the rest on Windows Server. A trial on a real PC is still needed. |
| Unsigned installers trigger Windows warnings | A code-signing certificate before the first pilot. |
| A browser update can hide the address bar from the agent | The tests run on the browser versions that GitHub installs. The agent then records no website, and never a wrong one. |
| Activity data grows quickly | Attendance is stored for each day already, old data is deleted, and a load test measured the rest. Time partitions can follow. |
| Monitoring law differs by country and state | Neutral defaults, notices and retention. Legal review before a pilot. |
| Screenshots can show private content | Exclusions on the computer, none while a browser could be private, short retention, access history. A program that is not on the exclusion list can still show something private. |

## What is needed from you

| Item | Needed for |
|---|---|
| Windows PC for trials | Now, to confirm Phases 4 to 6 |
| Code-signing certificate | Before a pilot |
| Razorpay account with test keys, final prices, and advice on GST | Now, to try Phase 10 with a real provider |
| Key from the Claude Console, and the decision on what data may be sent | Now, to try Phase 9 with a real provider |
| Domain, SMTP service, Kubernetes cluster, managed PostgreSQL and Redis, two S3 buckets | Now, for staging. [DEPLOYMENT](DEPLOYMENT.md) lists the requirements |

Work that does not depend on an item continues without it.
