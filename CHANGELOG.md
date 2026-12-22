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

### Changed
- Team managers and supervisors see only the teams they lead, and no longer the member list (Phase 3).
