# Database

PostgreSQL 17. Primary keys are UUIDs and all timestamps are stored in UTC with a time zone.

## Implemented tables

| Table | Purpose | Row-level security |
|---|---|---|
| `users` | Accounts, shared by all organizations | No, not tenant data |
| `user_sessions`, `refresh_tokens` | Signed-in sessions and their rotation chain | No, per user |
| `second_factors`, `recovery_codes` | Encrypted key of an authenticator app, and digests of recovery codes | No, per user |
| `user_tokens` | Single-use email verification and reset tokens | No, per user |
| `organizations`, `organization_settings` | Tenants and their settings | Yes |
| `roles` | Permission sets, built-in and custom | Yes |
| `organization_memberships` | Which user has which role where | Yes |
| `audit_logs` | Append-only history | Yes |
| `departments`, `locations`, `teams`, `team_leads` | Structure, and who leads which team | Yes |
| `work_schedules`, `work_schedule_days`, `holidays` | Expected working time | Yes |
| `employees` | People whose work is recorded, with or without an account | Yes |
| `employee_invitations` | Single-use invitations and the role they grant | Yes |
| `devices` | One Windows account on one computer, with its latest heartbeat | Yes |
| `device_credentials`, `device_enrollments` | Digests of device secrets and of single-use links | Yes |
| `device_events` | What the agent reported. The application cannot change or delete it. | Yes |
| `device_status_history` | When a device connected and lost its connection | Yes |
| `monitoring_policies`, `policy_assignments` | What may be recorded, and for whom | Yes |
| `activity_spans` | Active, idle and break time. Cannot be changed or deleted by the application. | Yes |
| `usage_spans` | Programs and website domains in front. Cannot be changed or deleted by the application. | Yes |
| `attendance_records` | One calculated row for each person and working day | Yes |
| `attendance_adjustments` | Corrections with a reason. The latest one counts, and all are kept. | Yes |
| `leave_records` | Days of leave, paid or unpaid, without a reason | Yes |
| `screenshots` | Time, computer, program, size and storage key of a picture, and when it is deleted | Yes |
| `screenshot_views` | Who opened which picture. The application can only add to it. | Yes |
| `daily_usage` | Time of each program and website for each person and working day, calculated from `usage_spans` | Yes |
| `usage_categories`, `category_rules` | Categories, and which programs and domains are in them | Yes |
| `report_jobs` | Requested reports, their state and storage key | Yes |
| `ai_settings` | Which AI provider an organization agreed to, and whether names of programs may be sent | Yes |
| `ai_insights` | Summaries and answers with the numbers they are based on, for 30 days | Yes |
| `ai_usage` | Tokens of each organization and month. It stays when summaries are deleted. | Yes |
| `subscription_plans`, `plan_prices` | The price list. Everyone reads it, and only staff of the platform can add to it or change it. An amount cannot be changed. | Yes, for changes |
| `provider_prices` | IDs of the prices at the payment provider | No, not tenant data |
| `subscriptions` | Trials and subscriptions, with the time they give access | Yes |
| `invoices` | Charges and their state, as the provider reports them | Yes |
| `usage_records` | Highest number of employees and storage of each day, and its API calls | Yes |
| `billing_webhook_events` | Which messages came from the provider, without their content, for 90 days | No, the tenant is not known when they arrive |
| `notifications`, `notification_settings` | Messages for one person with the state of their email, and what each person chose | Yes |
| `report_schedules` | Reports and AI summaries that are made again and again | Yes |
| `support_access` | Requests of the staff to look into an organization, and the answers | Yes. Whoever asked can also read their own |
| `platform_admins` | Who belongs to the staff of the platform. The application can only read it. | No |
| `admin_actions` | What the staff did. The application can only add to it. | Yes, only for staff |
| `job_runs` | When each regular job last started, worked and failed | No, not tenant data |

Only digests of refresh, verification, reset and invitation tokens are stored. References between
tenant tables use a composite key that includes the organization, so a role, team or schedule from
another tenant is impossible.

A schedule day whose end is at or before its start ends on the next day. Each organization has
exactly one default schedule, which applies to employees without their own.

The brief listed `employee_managers`, `employee_departments` and `employee_profiles`. `team_leads`
and columns on `employees` hold that data instead, because an employee has one department and one
profile.

## Planned tables, and differences from the brief

`organization_domains` is not built yet. `notifications` holds events and deliveries, `job_runs` replaces `background_jobs`, and there is
no `system_settings`, because the configuration stays on the server.

The brief's `feature_entitlements` are columns of the plan. `invoices` has the ID of the payment, so
`payment_transactions` is not needed, and customers exist only at the provider, so neither is `billing_customers`.

The brief listed one table for each kind of session, event and exclusion in Phase 5. Two span tables hold
all of them, and exclusions are columns of the policy. They grow with every device: at most 12
activity spans for each hour, and more usage spans. They are not partitioned by time.
A load test in Phase 12 showed no need: with 300 employees and 30 days (3.7 million rows, about 100 KB for each employee and
day), pages took 0.02 to 0.6 seconds, because each query uses an index that starts with the person or the organization. Partitions
would make deletion by age cheaper. Decide again when one database holds more than about 100 million spans.

The brief's `employee_daily_summaries` is `attendance_records`, together with `daily_usage`. Totals of teams are
calculated from them, because a correction or a move to another team would make stored ones wrong. There is no
`productivity_summaries`, because activity is not presented as productivity.

The brief also lists `device_heartbeats` and `device_policies`. A row for every heartbeat would
add over 1,000 rows for each device and day without new information, so `devices` keeps the latest one
and `device_status_history` keeps the changes. The live state is in `devices` for the same reason. Policies are assigned to employees and teams. 

Interval, deletion time and exclusions of screenshots are columns of the policy, so the brief's
`screenshot_retention_policies` and `screenshot_exclusions` are not needed. `screenshot_views` is the access
log. It outlives the picture. The pictures themselves are only in object storage, and `screenshots` has
their keys.

`organization_ids()` runs with the rights of the owner role and returns only the IDs of organizations.
Scheduled jobs need it, because row-level security hides all organizations from them otherwise.

Recorded data is deleted only by functions of the owner role: `purge_recorded_data(organization, rows)`, `erase_employee(organization,
employee)`, `delete_organization(organization, rows)` and `delete_own_account()`. Each checks itself whether the chosen time is over or whether
the person may do it, so a mistake in the application cannot delete early.

`subscription_owner()` works in the same way and returns the organization and ID of one subscription, for a webhook that knows
only the provider's ID.

`admin_organizations()`, `admin_subscriptions()` and `admin_totals()` return numbers about all organizations, and nothing unless
`is_platform_admin()` is true for the signed-in user of the transaction. `organizations_with_emails()` and `organizations_with_due_schedules()` return only IDs, for jobs.
`platform_numbers()` returns only counts, for the [monitoring](MONITORING.md).

## Roles

| Role | Used by | Rights |
|---|---|---|
| `workpulse_owner` | Migration job | Owns the schema |
| `workpulse_app` | API, worker, scheduler | Only the rights granted per table, subject to row-level security |

The application role has no `UPDATE` or `DELETE` on `audit_logs`, and no `DELETE` on
`organizations` or `users`. The functions above are the only way. Compose creates both roles with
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

A migration may not break the version before it, because pods of both run at the same time during an upgrade, and because the way back does
not change the database. Add in one version, and remove in the next.
