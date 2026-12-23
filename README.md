# WorkPulse AI

A multi-tenant SaaS platform for transparent, authorized workforce monitoring.

**Status: in development.** Organizations, sign-in, roles, employees, teams, schedules, invitations,
the audit log, monitoring policies, attendance, leave, activity, screenshots, the live page, analytics, reports by schedule or on request, optional AI summaries, subscription billing, notifications and an area for the staff of the platform work, with a Windows agent
that records only what a policy allows and the employee has accepted.
See [the plan](docs/IMPLEMENTATION_PLAN.md) for the status of every
feature.

## Run it

You need Docker with Compose. From the repository root:

```sh
./scripts/setup-env.sh        # Windows PowerShell: powershell -ExecutionPolicy Bypass -File scripts\setup-env.ps1
docker compose up -d --build --wait
```

| Address | What it is |
|---|---|
| http://localhost:8080 | Web application and API |
| http://localhost:8025 | Every email the application sends (Mailpit) |

Create an organization, open the email in Mailpit, follow the link, then sign in.

To monitor other computers with this copy, see [Test with another computer](docs/WINDOWS_AGENT.md#test-with-another-computer).

## Documents

| Document | Read it for |
|---|---|
| [RELEASE_REPORT](docs/RELEASE_REPORT.md) | What is proven, what is not, and what is missing for production |
| [IMPLEMENTATION_PLAN](docs/IMPLEMENTATION_PLAN.md) | Phases, feature status, risks, what is needed from you |
| [PRD](docs/PRD.md) | What the product does and must never do |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Components and the reasons behind them |
| [DATABASE](docs/DATABASE.md) | Tables, row-level security, migrations |
| [API_SPEC](docs/API_SPEC.md) | API conventions and endpoints |
| [SECURITY](docs/SECURITY.md) | Threat model and controls |
| [PRIVACY](docs/PRIVACY.md) | Data collected, limits and retention |
| [ANALYTICS](docs/ANALYTICS.md) | How every number is calculated, categories and reports |
| [AI](docs/AI.md) | AI summaries: turning them on, what is sent, how numbers are checked |
| [BILLING](docs/BILLING.md) | Plans, limits, connecting the payment provider, before you take money |
| [PLATFORM](docs/PLATFORM.md) | Staff of the platform, support access, notifications, scheduled reports |
| [BACKUP_AND_RESTORE](docs/BACKUP_AND_RESTORE.md) | Making a backup, restoring and testing it |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | Kubernetes: what you need, secrets, new versions, the way back, runbooks |
| [MONITORING](docs/MONITORING.md) | Dashboard, alerts by email, and what to do about each |
| [WINDOWS_AGENT](docs/WINDOWS_AGENT.md) | What the agent records, linking a computer, building the installer |
| [DEVELOPMENT](DEVELOPMENT.md) | Working on the code, settings |
| [TESTING](docs/TESTING.md) | Every check, what it proves, and its command |
| [TROUBLESHOOTING](docs/TROUBLESHOOTING.md) | What to do when something does not work |
| [CHANGELOG](CHANGELOG.md) | What changed |
