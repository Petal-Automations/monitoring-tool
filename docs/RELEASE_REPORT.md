# Release report

22 December 2026, agent 0.7.1. It answers section 23 and the 27 points of section 25 of the brief.

**WorkPulse AI is not ready for production.** It is ready for a trial with test data. Every workflow works in
automated tests, but these points are still unverified, and each of them is critical:

1. The agent has never run on an ordinary Windows 10 or 11 PC, and its installer is not signed.
2. Nothing has run on a real server: no cloud cluster, managed database, public certificate or mail service.
3. Backup and restore are proven only in test systems, not with your database and buckets.
4. Payments and AI summaries have never spoken to the real Razorpay and Anthropic.
5. Nobody independent has tested the security.
6. Nobody has checked the law where you want to use it.

## A serious fault that this phase found

The Windows program stopped with an error message right after its start, in every version since Phase 4. The
earlier reports said that it starts and runs on Windows. That was wrong. The test only looked for a window with the title
"WorkPulse", and the error message has the same title. The logic of the agent was tested without its windows.

It is fixed. A new test now uses the installed program as an employee does, on Windows and with the real server: it links the computer, reads
the notice, works in Notepad and Edge, takes a break and quits, and then asks the server what has arrived.
That test found two more faults, also fixed: the notice was taller than a small screen, and it said that the screen is
not recorded when a policy did take screenshots.

## The 27 acceptance points

*Proven* means that an automated test does it with the running system. *Proven in a test system* means that a
stand-in or a throwaway system took the place of something real.

| # | Point | Result | Proof |
|---|---|---|---|
| 1 | Platform administrator creates a plan | Proven | `platform.spec.ts` |
| 2 | Organization registers | Proven | `onboarding.spec.ts` |
| 3 | Owner configures the organization | Proven | `onboarding.spec.ts`, `people.spec.ts` |
| 4 | Owner invites employees | Proven | `people.spec.ts` |
| 5 | Administrator creates monitoring policies | Proven | `attendance.spec.ts` |
| 6 | Employee installs the Windows agent | Proven on Windows Server only | `windows_check.py`. Installing needs the rights of an administrator |
| 7 | Device is linked securely | Proven | `windows_check.py`, `test_devices.py` |
| 8 | Employee sees that monitoring is on | Proven | `windows_check.py` |
| 9 | Agent reports the health of the device | Proven | `devices.spec.ts` |
| 10 | Attendance events arrive | Proven | `windows_check.py`, `attendance.spec.ts` |
| 11 | Active, idle and break time are separate | Proven | `windows_check.py` for active and break, `attendance.spec.ts` for idle |
| 12 | Permitted programs | Proven | `windows_check.py` |
| 13 | Permitted websites, only the domain | Proven for Edge and Chrome in English | `windows_check.py`, `BrowserTests.cs` |
| 14 | Screenshots at the interval of the policy | Proven | `windows_check.py`, `screenshots.spec.ts` |
| 15 | Upload to private storage | Proven | `windows_check.py`, `security_check.py` |
| 16 | Unauthorized people cannot open them | Proven | `test_screenshots.py`, `security_check.py` |
| 17 | Authorized administrators can | Proven | `windows_check.py`, `screenshots.spec.ts` |
| 18 | Each look is recorded | Proven | `screenshots.spec.ts` |
| 19 | Dashboard shows the current state | Proven | `live.spec.ts`, `windows_check.py` |
| 20 | Employee portal shows personal information | Proven | `live.spec.ts`, `people.spec.ts`, `screenshots.spec.ts` |
| 21 | Reports are made and exported | Proven | `reports.spec.ts` |
| 22 | AI summaries use only authorized data | Proven in a test system | `ai.spec.ts`, `test_ai.py`, with a stand-in for Claude |
| 23 | Limits of the plan are enforced | Proven in a test system | `billing.spec.ts`, with a stand-in for Razorpay |
| 24 | Organizations are separated | Proven | `test_tenancy.py`, `security_check.py`, and rules in the database |
| 25 | Backup and restore | Proven in a test system | `backup_check.py`, `cluster_check.py` |
| 26 | Monitoring and alerts | Proven in a test system | `alert_check.py`: one email for an outage and one for its end |
| 27 | Deployment and the way back | Proven in a test system | `cluster_check.py`, with the script that the instructions name |

## Test results

| Check | Result |
|---|---|
| Backend | 483 passed. 84% of the lines ran |
| Web application | 21 unit tests and 14 browser workflows passed |
| Agent | 102 tests of its core and 20 on Windows passed, and 51 steps with the installed program |
| Attacks on the running system | Passed |
| Failures of database, Redis, storage and programs | Passed, no confirmed record was lost |
| Backup and restore | 56 tables and 537 rules equal |
| Cluster | Installation, upgrade, two broken versions and the way back passed |
| Load (Phase 12, not repeated since) | One API process serves about 1,600 computers |

**Failed tests: none.** All of these run on GitHub for each change, except the load test.

## Implemented and verified features

[IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) has the status of each feature. In short: organizations, roles, teams, invitations,
policies, attendance, leave, activity, screenshots, live page, analytics, ten reports, AI summaries, plans and payments,
notifications, the area for the staff of the platform, deletion, backup, deployment and alerts. New in this phase:

- Updates that the agent installs by itself. A false update is refused, and a broken version goes back by itself.
- API calls of each organization for each day.
- Public pages for features, how it works, security and contact.

## Known limitations

- Websites are recorded only in Edge and Chrome with an English address bar. Other browsers give no website, and never a wrong one.
- An update of the agent waits until nobody is signed in, usually until the computer starts again.
- Employees cannot install the agent without the rights of an administrator.
- Suspending an organization does not cancel its paid subscription.
- An organization cannot force its members to use the second step for sign-in. There are no passkeys.
- No import of employees from a file, no company domains, no tax invoices (GST).
- There is no live viewing of screens. Your brief asks for it only as a separate feature, off by default.

## Security findings

No finding of the automated checks is open, except one accepted hole: Pillow 13.0.0 has CVE-2026-137940 without a fixed version,
in a function that the application does not use. [SECURITY](SECURITY.md) lists the remaining risks. The most important ones:

- Whoever has the private key for updates of the agent can run programs on all its computers.
- Whoever has the password of the database owner can change the audit log.
- A person with full control of a computer can stop the agent or change what it sends.
- The builder made the security tests, so they do not replace a penetration test.

## Outstanding configuration

| Item | For |
|---|---|
| Kubernetes cluster, managed PostgreSQL and Redis, two S3 buckets, domain, mail service | Staging, then production |
| `CONTACT_EMAIL` | The public contact page |
| Code-signing certificate for Windows | Installers without a warning |
| Key pair for updates, and an address for the files | Automatic updates. See [WINDOWS_AGENT](WINDOWS_AGENT.md#updates) |
| Razorpay test keys, final prices, advice on GST | Payments |
| Key from the Claude Console | AI summaries |
| Reviewers for the GitHub environment `production` | The workflow refuses production without them |

Keys belong in `.env` or in the secrets of the cluster or GitHub, and never in a chat or in the repository.

## Deployment requirements

[DEPLOYMENT](DEPLOYMENT.md) has the sizes, the secrets and each command. Production starts only when a person starts it and a
reviewer approves. Turn on versions and replication for the bucket with screenshots, and test a restore with your own backup before
the first customer.

## Recommended next steps

1. Install agent 0.7.1 on one ordinary Windows PC with test data, and try a shutdown, sleep and a day without a network.
2. Set up staging, and repeat the backup, alert and rollback checks there.
3. Try payments with Razorpay test keys, and AI summaries with a real key.
4. Get the certificate, a legal review and a penetration test.
5. Start a pilot with one small team that agreed to it.
