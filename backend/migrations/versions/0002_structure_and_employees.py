"""structure and employees

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0002"
down_revision: str | None = "0001"

TABLES = {
    "departments": "SELECT, INSERT, UPDATE, DELETE",
    "locations": "SELECT, INSERT, UPDATE, DELETE",
    "teams": "SELECT, INSERT, UPDATE, DELETE",
    "team_leads": "SELECT, INSERT, DELETE",
    "work_schedules": "SELECT, INSERT, UPDATE, DELETE",
    "work_schedule_days": "SELECT, INSERT, UPDATE, DELETE",
    "holidays": "SELECT, INSERT, UPDATE, DELETE",
    "employees": "SELECT, INSERT, UPDATE",
    "employee_invitations": "SELECT, INSERT, UPDATE",
}

ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
USER = "(SELECT NULLIF(current_setting('app.current_user_id', true), '')::uuid)"

EVERYTHING = [
    "employees.manage",
    "employees.read",
    "employees.read_all",
    "members.invite",
    "structure.manage",
]
ADDED = {
    "owner": EVERYTHING,
    "admin": EVERYTHING,
    "hr_manager": EVERYTHING,
    "team_manager": ["employees.read"],
    "supervisor": ["employees.read"],
}


def _change_roles(sql: str) -> None:
    for key, permissions in ADDED.items():
        op.get_bind().execute(sa.text(sql), {"key": key, "permissions": permissions})


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_departments_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_departments")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_departments_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_departments_organization_id_name")
        ),
    )
    op.create_table(
        "locations",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_locations_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_locations")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_locations_organization_id_id")),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_locations_organization_id_name")
        ),
    )
    op.create_table(
        "work_schedules",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("grace_minutes", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "grace_minutes BETWEEN 0 AND 120", name=op.f("ck_work_schedules_grace_minutes")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_work_schedules_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_work_schedules")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_work_schedules_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_work_schedules_organization_id_name")
        ),
    )
    op.create_index(
        "uq_work_schedules_one_default",
        "work_schedules",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.create_table(
        "holidays",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            name=op.f("fk_holidays_organization_id_location_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_holidays_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_holidays")),
        sa.UniqueConstraint(
            "organization_id",
            "day",
            "location_id",
            name=op.f("uq_holidays_organization_id_day_location_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "teams",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name=op.f("fk_teams_organization_id_department_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_teams_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_teams")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_teams_organization_id_id")),
        sa.UniqueConstraint("organization_id", "name", name=op.f("uq_teams_organization_id_name")),
    )
    op.create_index(op.f("ix_teams_department_id"), "teams", ["department_id"], unique=False)
    op.create_table(
        "work_schedule_days",
        sa.Column("schedule_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "break_minutes BETWEEN 0 AND 240", name=op.f("ck_work_schedule_days_break_minutes")
        ),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=op.f("ck_work_schedule_days_weekday")),
        sa.ForeignKeyConstraint(
            ["organization_id", "schedule_id"],
            ["work_schedules.organization_id", "work_schedules.id"],
            name=op.f("fk_work_schedule_days_organization_id_schedule_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_work_schedule_days_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("schedule_id", "weekday", name=op.f("pk_work_schedule_days")),
    )
    op.create_table(
        "employees",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("work_email", sa.String(length=254), nullable=False),
        sa.Column("employee_code", sa.String(length=40), nullable=True),
        sa.Column("job_title", sa.String(length=80), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("schedule_id", sa.Uuid(), nullable=True),
        sa.Column("hired_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('active', 'inactive')", name=op.f("ck_employees_status")),
        sa.CheckConstraint(
            "work_email = lower(work_email)", name=op.f("ck_employees_work_email_lowercase")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
            name=op.f("fk_employees_organization_id_department_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            name=op.f("fk_employees_organization_id_location_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "schedule_id"],
            ["work_schedules.organization_id", "work_schedules.id"],
            name=op.f("fk_employees_organization_id_schedule_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "team_id"],
            ["teams.organization_id", "teams.id"],
            name=op.f("fk_employees_organization_id_team_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_employees_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_employees_user_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employees")),
        sa.UniqueConstraint(
            "organization_id",
            "employee_code",
            name=op.f("uq_employees_organization_id_employee_code"),
        ),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_employees_organization_id_id")),
        sa.UniqueConstraint(
            "organization_id", "user_id", name=op.f("uq_employees_organization_id_user_id")
        ),
        sa.UniqueConstraint(
            "organization_id", "work_email", name=op.f("uq_employees_organization_id_work_email")
        ),
    )
    op.create_index(
        op.f("ix_employees_department_id"), "employees", ["department_id"], unique=False
    )
    op.create_index(
        op.f("ix_employees_organization_id_status_full_name"),
        "employees",
        ["organization_id", "status", "full_name"],
        unique=False,
    )
    op.create_index(op.f("ix_employees_team_id"), "employees", ["team_id"], unique=False)
    op.create_index(op.f("ix_employees_user_id"), "employees", ["user_id"], unique=False)
    op.create_table(
        "employee_invitations",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            name=op.f("fk_employee_invitations_invited_by"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_employee_invitations_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["roles.organization_id", "roles.id"],
            name=op.f("fk_employee_invitations_organization_id_role_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_employee_invitations_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employee_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_employee_invitations_token_hash")),
    )
    op.create_index(
        op.f("ix_employee_invitations_organization_id"),
        "employee_invitations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "uq_employee_invitations_one_open",
        "employee_invitations",
        ["employee_id"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_table(
        "team_leads",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_team_leads_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "team_id"],
            ["teams.organization_id", "teams.id"],
            name=op.f("fk_team_leads_organization_id_team_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_team_leads_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("team_id", "employee_id", name=op.f("pk_team_leads")),
    )
    op.create_index(op.f("ix_team_leads_employee_id"), "team_leads", ["employee_id"], unique=False)

    app_role = get_settings().db_app_role
    for table, privileges in TABLES.items():
        op.execute(f"GRANT {privileges} ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    op.execute(f"CREATE POLICY self_read ON employees FOR SELECT USING (user_id = {USER})")

    # Existing organizations get the same starting point as new ones.
    op.execute(
        "INSERT INTO work_schedules (id, organization_id, name, is_default, grace_minutes) "
        "SELECT gen_random_uuid(), id, 'Standard week', true, 10 FROM organizations"
    )
    op.execute(
        "INSERT INTO work_schedule_days "
        "(schedule_id, weekday, organization_id, start_time, end_time, break_minutes) "
        "SELECT s.id, d, s.organization_id, '09:00', '18:00', 60 "
        "FROM work_schedules s, generate_series(0, 4) d"
    )
    # Managers and supervisors now see their own teams, not every member. An organization that
    # changed one of these roles keeps its own choice.
    op.execute(
        "UPDATE roles SET permissions = array_remove(permissions, 'members.read') "
        "WHERE is_system AND key IN ('team_manager', 'supervisor') "
        "AND permissions = ARRAY['members.read', 'organization.read']::varchar[]"
    )
    _change_roles(
        "UPDATE roles SET permissions = permissions || CAST(:permissions AS varchar[]) "
        "WHERE is_system AND key = :key"
    )


def downgrade() -> None:
    _change_roles(
        "UPDATE roles SET permissions = ARRAY(SELECT p FROM unnest(permissions) p "
        "WHERE p <> ALL(CAST(:permissions AS varchar[]))) WHERE is_system AND key = :key"
    )
    op.drop_index(op.f("ix_team_leads_employee_id"), table_name="team_leads")
    op.drop_table("team_leads")
    op.drop_index(
        "uq_employee_invitations_one_open",
        table_name="employee_invitations",
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_employee_invitations_organization_id"), table_name="employee_invitations"
    )
    op.drop_table("employee_invitations")
    op.drop_index(op.f("ix_employees_user_id"), table_name="employees")
    op.drop_index(op.f("ix_employees_team_id"), table_name="employees")
    op.drop_index(op.f("ix_employees_organization_id_status_full_name"), table_name="employees")
    op.drop_index(op.f("ix_employees_department_id"), table_name="employees")
    op.drop_table("employees")
    op.drop_table("work_schedule_days")
    op.drop_index(op.f("ix_teams_department_id"), table_name="teams")
    op.drop_table("teams")
    op.drop_table("holidays")
    op.drop_index(
        "uq_work_schedules_one_default",
        table_name="work_schedules",
        postgresql_where=sa.text("is_default"),
    )
    op.drop_table("work_schedules")
    op.drop_table("locations")
    op.drop_table("departments")
