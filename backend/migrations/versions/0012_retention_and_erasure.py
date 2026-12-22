"""retention and erasure

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0012"
down_revision: str | None = "0011"

USER = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp"

# The application's role cannot delete recorded data. These functions do it, and only when the time
# that the organization chose is over.
FUNCTIONS = {
    "purge_recorded_data(uuid, int)": f"""
CREATE FUNCTION purge_recorded_data(org uuid, most int) RETURNS bigint {DEFINER} AS $$
DECLARE
    chosen organization_settings;
    before date;
    deleted bigint := 0;
    n bigint;
BEGIN
    SELECT * INTO chosen FROM organization_settings WHERE organization_id = org;
    IF chosen.delete_from > now() THEN
        RETURN 0;
    END IF;
    IF chosen.activity_keep_days IS NOT NULL THEN
        before := (now() AT TIME ZONE 'UTC')::date - chosen.activity_keep_days;
        DELETE FROM usage_spans WHERE (device_id, id) IN (SELECT device_id, id FROM usage_spans
            WHERE organization_id = org AND started_at < before LIMIT most);
        GET DIAGNOSTICS n = ROW_COUNT; deleted := deleted + n;
        DELETE FROM activity_spans WHERE (device_id, id) IN (SELECT device_id, id
            FROM activity_spans WHERE organization_id = org AND started_at < before LIMIT most);
        GET DIAGNOSTICS n = ROW_COUNT; deleted := deleted + n;
        DELETE FROM daily_usage WHERE organization_id = org AND day < before;
        DELETE FROM device_events WHERE organization_id = org AND occurred_at < before;
        DELETE FROM device_status_history WHERE organization_id = org AND at < before;
    END IF;
    IF chosen.attendance_keep_days IS NOT NULL THEN
        before := (now() AT TIME ZONE 'UTC')::date - chosen.attendance_keep_days;
        DELETE FROM attendance_records WHERE organization_id = org AND day < before;
        DELETE FROM attendance_adjustments WHERE organization_id = org AND day < before;
        DELETE FROM leave_records WHERE organization_id = org AND last_day < before;
    END IF;
    RETURN deleted;
END $$
""",
    "erase_employee(uuid, uuid)": f"""
CREATE FUNCTION erase_employee(org uuid, person uuid) RETURNS void {DEFINER} AS $$
BEGIN
    PERFORM 1 FROM employees WHERE organization_id = org AND id = person
        AND status = 'inactive' AND erase_at <= now();
    IF NOT FOUND THEN
        RAISE EXCEPTION 'the time to erase this employee has not come';
    END IF;
    DELETE FROM usage_spans WHERE employee_id = person;
    DELETE FROM activity_spans WHERE employee_id = person;
    DELETE FROM attendance_records WHERE employee_id = person;
    DELETE FROM attendance_adjustments WHERE employee_id = person;
    DELETE FROM leave_records WHERE employee_id = person;
    DELETE FROM devices WHERE employee_id = person;
    DELETE FROM employees WHERE id = person;
END $$
""",
    # True while there is more to delete.
    "delete_organization(uuid, int)": f"""
CREATE FUNCTION delete_organization(org uuid, most int) RETURNS boolean {DEFINER} AS $$
DECLARE
    big text;
    n bigint;
BEGIN
    PERFORM 1 FROM organizations WHERE id = org AND delete_at <= now();
    IF NOT FOUND THEN
        RAISE EXCEPTION 'the time to delete this organization has not come';
    END IF;
    FOREACH big IN ARRAY ARRAY['usage_spans', 'activity_spans', 'audit_logs'] LOOP
        EXECUTE format(
            'DELETE FROM %1$I WHERE ctid = ANY (ARRAY('
            'SELECT ctid FROM %1$I WHERE organization_id = $1 LIMIT $2))', big) USING org, most;
        GET DIAGNOSTICS n = ROW_COUNT;
        IF n = most THEN
            RETURN true;
        END IF;
    END LOOP;
    DELETE FROM attendance_records WHERE organization_id = org;
    DELETE FROM attendance_adjustments WHERE organization_id = org;
    DELETE FROM leave_records WHERE organization_id = org;
    DELETE FROM screenshots WHERE organization_id = org;
    DELETE FROM devices WHERE organization_id = org;
    DELETE FROM employees WHERE organization_id = org;
    DELETE FROM organization_memberships WHERE organization_id = org;
    INSERT INTO admin_actions (id, action, target_type, target_id, details)
        VALUES (gen_random_uuid(), 'organization_deleted', 'organization', org::text, '{{}}');
    DELETE FROM organizations WHERE id = org;
    RETURN false;
END $$
""",
    # False if an organization would be left without an owner. Its row is locked first, as
    # for every change of an owner.
    "delete_own_account()": f"""
CREATE FUNCTION delete_own_account() RETURNS boolean {DEFINER} AS $$
DECLARE
    me uuid := {USER};
BEGIN
    PERFORM 1 FROM organizations o JOIN organization_memberships m ON m.organization_id = o.id
        WHERE m.user_id = me ORDER BY o.id FOR UPDATE OF o;
    PERFORM 1 FROM organization_memberships m JOIN roles r ON r.id = m.role_id
        WHERE m.user_id = me AND r.key = 'owner' AND NOT EXISTS (
            SELECT 1 FROM organization_memberships other
            WHERE other.role_id = m.role_id AND other.user_id <> me);
    IF FOUND THEN
        RETURN false;
    END IF;
    DELETE FROM users WHERE id = me;
    RETURN true;
END $$
""",
}


def upgrade() -> None:
    op.add_column("organizations", sa.Column("delete_at", sa.DateTime(timezone=True)))
    op.add_column("employees", sa.Column("erase_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        op.f("ck_employees_erase_inactive"), "employees", "erase_at IS NULL OR status = 'inactive'"
    )
    # Existing organizations keep everything until they decide.
    op.add_column("organization_settings", sa.Column("activity_keep_days", sa.Integer()))
    op.add_column("organization_settings", sa.Column("attendance_keep_days", sa.Integer()))
    op.add_column("organization_settings", sa.Column("delete_from", sa.DateTime(timezone=True)))
    for name, rule in (
        ("activity_keep_days", "activity_keep_days BETWEEN 30 AND 3650"),
        ("attendance_keep_days", "attendance_keep_days BETWEEN 30 AND 3650"),
        (
            "attendance_after_activity",
            "attendance_keep_days IS NULL OR (activity_keep_days IS NOT NULL "
            "AND attendance_keep_days >= activity_keep_days)",
        ),
    ):
        op.create_check_constraint(
            op.f(f"ck_organization_settings_{name}"), "organization_settings", rule
        )
    for table in ("activity_spans", "usage_spans"):
        op.drop_index(op.f(f"ix_{table}_organization_id"), table)
        op.create_index(
            op.f(f"ix_{table}_organization_id_started_at"), table, ["organization_id", "started_at"]
        )
    app_role = get_settings().db_app_role
    for name, create in FUNCTIONS.items():
        op.execute(create)
        op.execute(f"REVOKE ALL ON FUNCTION {name} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {name} TO {app_role}")


def downgrade() -> None:
    for name in FUNCTIONS:
        op.execute(f"DROP FUNCTION {name}")
    for table in ("activity_spans", "usage_spans"):
        op.drop_index(op.f(f"ix_{table}_organization_id_started_at"), table)
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
    for name in ("attendance_after_activity", "attendance_keep_days", "activity_keep_days"):
        op.drop_constraint(op.f(f"ck_organization_settings_{name}"), "organization_settings")
    for column in ("delete_from", "attendance_keep_days", "activity_keep_days"):
        op.drop_column("organization_settings", column)
    op.drop_constraint(op.f("ck_employees_erase_inactive"), "employees")
    op.drop_column("employees", "erase_at")
    op.drop_column("organizations", "delete_at")
