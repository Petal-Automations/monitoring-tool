# Database

PostgreSQL 17. Primary keys are UUIDs and all timestamps are stored in UTC with a time zone.

## Implemented tables

| Table | Purpose | Row-level security |
|---|---|---|
| `users` | Accounts, shared by all organizations | No, not tenant data |
| `user_sessions`, `refresh_tokens` | Signed-in sessions and their rotation chain | No, per user |
| `user_tokens` | Single-use email verification and reset tokens | No, per user |
| `organizations`, `organization_settings` | Tenants and their settings | Yes |
| `roles` | Permission sets, built-in and custom | Yes |
| `organization_memberships` | Which user has which role where | Yes |
| `audit_logs` | Append-only history | Yes |
| `departments`, `locations`, `teams`, `team_leads` | Structure, and who leads which team | Yes |
| `work_schedules`, `work_schedule_days`, `holidays` | Expected working time | Yes |
| `employees` | People whose work is recorded, with or without an account | Yes |
| `employee_invitations` | Single-use invitations and the role they grant | Yes |

Only digests of refresh, verification, reset and invitation tokens are stored. References between
tenant tables use a composite key that includes the organization, so a role, team or schedule from
another tenant is impossible.

A schedule day whose end is at or before its start ends on the next day. Each organization has
exactly one default schedule, which applies to employees without their own.

The brief listed `employee_managers`, `employee_departments` and `employee_profiles`. `team_leads`
and columns on `employees` hold that data instead, because an employee has one department and one
profile.

## Planned tables

| Phase | Tables |
|---|---|
| 4 | `devices`, `device_credentials`, `device_enrollments`, `device_status_history`, `device_heartbeats`, `monitoring_policies`, `policy_assignments`, `device_policies`, `monitoring_schedules` |
| 5 | `leave_records`, `attendance_records`, `attendance_events`, `attendance_adjustments`, `work_sessions`, `break_sessions`, `monitoring_sessions`, `activity_events`, `idle_events`, `computer_events`, `application_usage`, `website_usage`, `application_exclusions`, `website_exclusions` |
| 6 | `screenshots`, `screenshot_access_logs`, `screenshot_retention_policies`, `screenshot_exclusions` |
| 7 | `notification_events` |
| 8 | `employee_daily_summaries`, `team_daily_summaries`, `productivity_summaries`, `report_jobs` |
| 9 | `ai_insights` |
| 10 | `subscription_plans`, `subscriptions`, `feature_entitlements`, `billing_customers`, `invoices`, `payment_transactions`, `usage_records`, `billing_webhook_events` |
| 11 | `organization_domains`, `admin_actions`, `system_settings`, `background_jobs` |

`device_heartbeats`, `activity_events` and the usage tables grow with every device, so they will be
partitioned by time. Screenshot files never enter the database, only their storage keys.

## Roles

| Role | Used by | Rights |
|---|---|---|
| `workpulse_owner` | Migration job | Owns the schema |
| `workpulse_app` | API, worker, scheduler | Only the rights granted per table, subject to row-level security |

The application role has no `UPDATE` or `DELETE` on `audit_logs`, and no `DELETE` on
`organizations` or `users`. Compose creates both roles with
`infrastructure/postgres/init-roles.sh`. For a managed database, an administrator runs the SQL in
that file once.

## Row-level security

Policies compare `organization_id` with the transaction setting `app.current_org_id`. Users can also
read their own memberships and employee records through `app.current_user_id`.
Without a setting, no tenant row is visible. Account events, such as a failed sign-in, have no
organization and are not visible to tenants.

## Migrations

`alembic upgrade head` runs as its own job before the API starts. An advisory lock makes parallel
jobs wait. Tests check that the migrations match the models and can be reversed.
