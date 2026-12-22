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

Only digests of refresh, verification and reset tokens are stored. A membership references its role
with a composite key of organization and role, so a role from another tenant is impossible.

## Planned tables

| Phase | Tables |
|---|---|
| 3 | `organization_domains`, `departments`, `teams`, `locations`, `holidays`, `work_schedules`, `employees`, `employee_profiles`, `employee_departments`, `employee_managers`, `employee_invitations`, `leave_records` |
| 4 | `devices`, `device_credentials`, `device_enrollments`, `device_status_history`, `device_heartbeats`, `monitoring_policies`, `policy_assignments`, `device_policies`, `monitoring_schedules` |
| 5 | `attendance_records`, `attendance_events`, `attendance_adjustments`, `work_sessions`, `break_sessions`, `monitoring_sessions`, `activity_events`, `idle_events`, `computer_events`, `application_usage`, `website_usage`, `application_exclusions`, `website_exclusions` |
| 6 | `screenshots`, `screenshot_access_logs`, `screenshot_retention_policies`, `screenshot_exclusions` |
| 7 | `notification_events` |
| 8 | `employee_daily_summaries`, `team_daily_summaries`, `productivity_summaries`, `report_jobs` |
| 9 | `ai_insights` |
| 10 | `subscription_plans`, `subscriptions`, `feature_entitlements`, `billing_customers`, `invoices`, `payment_transactions`, `usage_records`, `billing_webhook_events` |
| 11 | `admin_actions`, `system_settings`, `background_jobs` |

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
read their own memberships, with the organization and role of each, through `app.current_user_id`.
Without a setting, no tenant row is visible. Account events, such as a failed sign-in, have no
organization and are not visible to tenants.

## Migrations

`alembic upgrade head` runs as its own job before the API starts. An advisory lock makes parallel
jobs wait. Tests check that the migrations match the models and can be reversed.
