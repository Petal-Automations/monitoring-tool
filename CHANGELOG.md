# Changelog

## Unreleased

### Added
- Backend API, background worker and scheduler, with PostgreSQL and Redis (Phase 1).
- Docker Compose stack, health checks, metrics endpoint, structured logs and CI workflow (Phase 1).
- Registration with email verification, sign-in, session list, password change and reset (Phase 2).
- Organizations, settings, members, configurable roles and an append-only audit log (Phase 2).
- Tenant isolation in the API and, separately, in PostgreSQL row-level security (Phase 2).
- Departments, teams with leads, locations, work schedules and holidays (Phase 3).
- Employees, email invitations, and an employee page with schedule and monitoring status (Phase 3).
- Windows agent with a visible icon, a notice before linking, and an installer (Phase 4).
- Linking and revoking computers, device credentials, heartbeat and connection history (Phase 4).
- Monitoring policies for everyone, teams or single employees, off by default (Phase 5).
- Active, idle and break time, programs, and website domains in Edge and Chrome (Phase 5).
- Attendance with lateness, corrections and leave, activity timeline, and the same view for employees (Phase 5).
- Screenshots, off by default: visible on the computer, with exclusions, an encrypted queue, private storage,
  access history, own view for employees, and deletion after 1 to 365 days (Phase 6).
- Live page with who is active, idle, on a break or not connected, updated within seconds (Phase 7).
- A page with everything about one employee, and live numbers on the overview (Phase 7).
- Employees see their own live state and can download what was recorded about them (Phase 7).
- Analytics: attendance, working time and overtime over a period, compared with the days before, between teams,
  departments and employees (Phase 8).
- Categories for programs and websites, which each organization decides for itself (Phase 8).
- Ten reports as CSV and PDF, made in the background and deleted after 7 days (Phase 8).
- AI summaries and questions in plain language, off by default. Each statement shows its numbers, statements with
  other numbers are left out, and employees appear at the provider only as codes (Phase 9).
- Plans with prices, limits and features, a 14-day trial, a public price list, and a subscription page (Phase 10).
- Payments through Razorpay, off until the server has its keys. A plan opens only after the provider confirms the
  payment (Phase 10).
- A report about seats and storage for each day (Phase 10).
- An area for the staff of the platform: organizations, plans and prices, individual plans, accounts, health of the system, and a
  history that nobody can change (Phase 11).
- Support access that an organization allows for a limited time, only to look, with an entry in its audit log for each look (Phase 11).
- Notifications in the application and by email, which each person can choose, with retries for emails (Phase 11).
- Reports and AI summaries for each day, week or month (Phase 11).
- An email after a password change, and when a session was ended because an old key was used again (Phase 11).
- A second step for sign-in with an authenticator app and recovery codes. The staff of the platform needs it (Phase 12).
- Retention times for activity and attendance, and deletion of former employees, organizations and accounts, each with time to
  change one's mind (Phase 12).
- Backup and restore scripts, a check that compares both sides, and a check that takes parts of the system away (Phase 12).
- A Helm chart for Kubernetes with network rules, scaling, a migration job, and a script that goes back if a version does not start (Phase 13).
- Encrypted backups of the database every night, in a bucket of their own (Phase 13).
- Numbers for Prometheus about the platform, a dashboard for Grafana, 16 alerts, and optional error tracking (Phase 13).
- Images for each commit that passed all checks, deployment to staging, and to production after an approval (Phase 13).
- Updates that the agent installs by itself, only with the maker's signature, and the way back from a broken version (Phase 14).
- API calls of each organization for each day, for the staff of the platform (Phase 14).
- Public pages for features, how it works, security and contact (Phase 14).

### Fixed
- A form that is sent before the page is ready no longer puts what was typed, such as a password, into the address.
- The Windows agent stopped with an error right after its start, in every version before 0.7.1 (Phase 14).
- The notice of the agent could be taller than a small screen, so that its buttons could not be reached (Phase 14).
- The notice said that the screen is not recorded, also when a policy takes screenshots (Phase 14).

### Changed
- New design of the whole web application: grouped navigation, an overview with charts, a phone menu, dark colors
  that follow the device or a choice (kept in the cookie `wp.theme`), and a new public site and sign-in.
- An impossible date from a computer is refused instead of causing a server error (Phase 12).
- The API answers 503 instead of 500 when the database, Redis or the storage is away, and reports try again for some minutes (Phase 12).
- Days before an employee was added or hired no longer count as absent (Phase 8).
- A computer that shuts down counts as not connected at once, and not after 3 minutes (Phase 7).
- Team managers and supervisors see only the teams they lead, and no longer the member list (Phase 3).
