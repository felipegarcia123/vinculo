"""Add merchant ownership and program-scoped loyalty records without replacing 0001."""

from alembic import op
import sqlalchemy as sa
import uuid

revision = "0002_merchants_and_program_scope"
down_revision = "0001_vinculo_baseline"
branch_labels = None
depends_on = None

LEGACY_MERCHANT_ID = uuid.UUID("00020000-0000-0000-0000-000000000001")
LEGACY_BRANCH_ID = uuid.UUID("00020000-0000-0000-0000-000000000002")
LEGACY_PROGRAM_ID = uuid.UUID("00010000-0000-0000-0000-000000000001")


def _uuid_column(name: str):
    return sa.Column(name, sa.Uuid(as_uuid=True), nullable=False)


def upgrade():
    connection = op.get_bind()
    op.create_table("merchants",
        _uuid_column("id"),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("sector", sa.String(80), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("NOT active OR owner_user_id IS NOT NULL", name="ck_merchants_active_owner"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_merchants_slug"),
        sa.UniqueConstraint("owner_user_id", name="uq_merchants_owner"))
    op.create_table("merchant_branches",
        _uuid_column("id"),
        sa.Column("merchant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("merchants.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("merchant_id", name="uq_merchant_branches_merchant"))
    op.create_table("cashier_assignments",
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("merchant_id", sa.Uuid(as_uuid=True), sa.ForeignKey("merchants.id"), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("user_id"))
    op.create_index("ix_cashier_assignments_merchant_id", "cashier_assignments", ["merchant_id"])

    owner_id = connection.execute(sa.text(
        "SELECT id FROM users WHERE role = 'owner' AND active = true ORDER BY username LIMIT 1")).scalar_one_or_none()
    merchants = sa.table("merchants",
        sa.column("id", sa.Uuid(as_uuid=True)), sa.column("slug", sa.String),
        sa.column("name", sa.String), sa.column("sector", sa.String),
        sa.column("owner_user_id", sa.Uuid(as_uuid=True)), sa.column("active", sa.Boolean))
    connection.execute(merchants.insert().values(
        id=LEGACY_MERCHANT_ID, slug="vinculo-demo", name="Comercio de demostración",
        sector="general", owner_user_id=owner_id, active=owner_id is not None))
    branches = sa.table("merchant_branches",
        sa.column("id", sa.Uuid(as_uuid=True)), sa.column("merchant_id", sa.Uuid(as_uuid=True)),
        sa.column("name", sa.String), sa.column("active", sa.Boolean))
    connection.execute(branches.insert().values(
        id=LEGACY_BRANCH_ID, merchant_id=LEGACY_MERCHANT_ID, name="Sucursal principal", active=True))
    assignments = sa.table("cashier_assignments",
        sa.column("user_id", sa.Uuid(as_uuid=True)), sa.column("merchant_id", sa.Uuid(as_uuid=True)),
        sa.column("active", sa.Boolean))
    cashier_ids = connection.execute(sa.text(
        "SELECT id FROM users WHERE role = 'cashier' AND active = true")).scalars().all()
    for cashier_id in cashier_ids:
        connection.execute(assignments.insert().values(
            user_id=cashier_id, merchant_id=LEGACY_MERCHANT_ID, active=True))

    for table in ("loyalty_programs", "loyalty_members", "loyalty_purchases",
                  "loyalty_redemptions", "loyalty_stamp_entries"):
        column = "merchant_id" if table == "loyalty_programs" else "program_id"
        op.add_column(table, sa.Column(column, sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("auth_sessions", sa.Column("program_id", sa.Uuid(as_uuid=True), nullable=True))

    programs = sa.table("loyalty_programs", sa.column("merchant_id", sa.Uuid(as_uuid=True)))
    connection.execute(programs.update().values(merchant_id=LEGACY_MERCHANT_ID))
    for table in ("loyalty_members", "loyalty_purchases", "loyalty_redemptions", "loyalty_stamp_entries"):
        target = sa.table(table, sa.column("program_id", sa.Uuid(as_uuid=True)))
        connection.execute(target.update().values(program_id=LEGACY_PROGRAM_ID))
    sessions = sa.table("auth_sessions",
        sa.column("program_id", sa.Uuid(as_uuid=True)), sa.column("csrf_hash", sa.String))
    connection.execute(sessions.update().where(sa.or_(
        sessions.c.csrf_hash.like("QR:%"), sessions.c.csrf_hash.like("USED:QR:%")
    )).values(program_id=LEGACY_PROGRAM_ID))

    for table in ("loyalty_programs", "loyalty_members", "loyalty_purchases",
                  "loyalty_redemptions", "loyalty_stamp_entries"):
        column = "merchant_id" if table == "loyalty_programs" else "program_id"
        op.alter_column(table, column, existing_type=sa.Uuid(as_uuid=True), nullable=False)

    op.create_foreign_key("fk_loyalty_programs_merchant", "loyalty_programs", "merchants",
                          ["merchant_id"], ["id"])
    op.create_index("ix_loyalty_programs_merchant_id", "loyalty_programs", ["merchant_id"])
    op.create_unique_constraint("uq_loyalty_programs_merchant", "loyalty_programs", ["merchant_id"])
    op.create_unique_constraint("uq_loyalty_programs_id_merchant", "loyalty_programs", ["id", "merchant_id"])
    op.create_foreign_key("fk_auth_sessions_program", "auth_sessions", "loyalty_programs",
                          ["program_id"], ["id"])
    op.drop_constraint("uq_loyalty_members_user", "loyalty_members", type_="unique")
    op.create_foreign_key("fk_loyalty_members_program", "loyalty_members", "loyalty_programs",
                          ["program_id"], ["id"])
    op.create_index("ix_loyalty_members_program_id", "loyalty_members", ["program_id"])
    op.create_unique_constraint("uq_loyalty_members_user_program", "loyalty_members", ["user_id", "program_id"])
    op.create_unique_constraint("uq_loyalty_members_id_program", "loyalty_members", ["id", "program_id"])
    for table in ("loyalty_purchases", "loyalty_redemptions", "loyalty_stamp_entries"):
        op.create_foreign_key(f"fk_{table}_program", table, "loyalty_programs", ["program_id"], ["id"])
        op.create_index(f"ix_{table}_program_id", table, ["program_id"])
    op.create_unique_constraint("uq_loyalty_purchases_id_program", "loyalty_purchases", ["id", "program_id"])
    op.create_unique_constraint("uq_loyalty_visits_id_program", "loyalty_visits", ["id", "program_id"])
    op.create_unique_constraint("uq_loyalty_rewards_id_program", "loyalty_rewards", ["id", "program_id"])
    op.create_unique_constraint("uq_loyalty_redemptions_id_program", "loyalty_redemptions", ["id", "program_id"])

    for table in ("loyalty_purchases", "loyalty_visits", "loyalty_redemptions", "loyalty_stamp_entries"):
        op.create_foreign_key(f"fk_{table}_member_program", table, "loyalty_members",
                              ["member_id", "program_id"], ["id", "program_id"])
    op.create_foreign_key("fk_loyalty_visits_purchase_program", "loyalty_visits", "loyalty_purchases",
                          ["purchase_id", "program_id"], ["id", "program_id"])
    op.create_foreign_key("fk_loyalty_redemptions_reward_program", "loyalty_redemptions", "loyalty_rewards",
                          ["reward_id", "program_id"], ["id", "program_id"])
    op.create_foreign_key("fk_loyalty_stamp_entries_visit_program", "loyalty_stamp_entries", "loyalty_visits",
                          ["visit_id", "program_id"], ["id", "program_id"])
    op.create_foreign_key("fk_loyalty_stamp_entries_redemption_program", "loyalty_stamp_entries",
                          "loyalty_redemptions", ["redemption_id", "program_id"], ["id", "program_id"])


def downgrade():
    raise RuntimeError("Multi-commerce records require an explicit data-preserving rollback plan")
