"""Add fictional merchants to the existing Vínculo demo without changing its data.

Requires a separately confirmed backup, the 0002 migration and an interactive
operator. Never creates a database, runs migrations or changes legacy accounts.
"""

import getpass
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from decimal import Decimal
from typing import Mapping

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.auth import hash_password
from app.models import (CashierAssignment, LoyaltyMember, LoyaltyProgram, LoyaltyPurchase,
                        LoyaltyRedemption, LoyaltyReward, LoyaltyStampEntry, LoyaltyVisit,
                        Merchant, MerchantBranch, User)
from app.scripts.seed_remote_demo import SeedTarget
from app.services.loyalty import award_completed_purchase

REVISION = "0002_merchants_and_program_scope"
PROJECT_ID = "green-credit-84686249"
BRANCH_ID = "br-young-sea-begys0tt"
HOST = "ep-billowing-sound-becjeed5.c-9.us-east-2.aws.neon.tech"
DATABASE = "vinculo_demo"
ROLE = "vinculo_demo_owner"
LEGACY_CUSTOMER = "vinculo-customer"
MANUAL_CONFIRMATION = f"NEON_CONSOLE:{PROJECT_ID}:{BRANCH_ID}:{HOST}:{DATABASE}"

# Mercado's reward is a label; no monetary discount or payment is applied.
SHOPS = (
    ("cafe-aurora", "Café Aurora", "cafetería", "Aurora: cinco sellos",
     "AURORA_FIVE_STAMPS", 5, "Café de cortesía", 2, "aurora"),
    ("mercado-central", "Mercado Central", "tienda de barrio", "Mercado: diez sellos",
     "MERCADO_TEN_STAMPS", 10, "Descuento ficticio de fidelización", 6, "central"),
    ("distrito-barber", "Distrito Barber", "barbería", "Distrito: seis sellos",
     "DISTRITO_SIX_STAMPS", 6, "Servicio de cortesía", 5, "distrito"),
)


def account_usernames() -> tuple[str, ...]:
    return tuple(f"{row[8]}.{role}" for row in SHOPS for role in ("owner", "cashier"))


def validate_target(env: Mapping[str, str]) -> SeedTarget:
    if env.get("VINCULO_ALLOW_MULTI_EXISTING_SEED") != "vinc-multi-001":
        raise ValueError("Explicit existing-database seed permission is required")
    if (env.get("VINCULO_MULTI_EXPECTED_PROJECT_ID") != PROJECT_ID
            or env.get("VINCULO_MULTI_EXPECTED_BRANCH_ID") != BRANCH_ID
            or env.get("VINCULO_MULTI_EXPECTED_HOST", "").lower().rstrip(".") != HOST):
        raise ValueError("The confirmed Neon project, branch or host does not match Vínculo")
    if env.get("VINCULO_MULTI_MANUAL_CONFIRMATION") != MANUAL_CONFIRMATION:
        raise ValueError("Explicit Neon Console confirmation is required")
    try:
        url = make_url(env.get("VINCULO_MULTI_SEED_DATABASE_URL", ""))
    except Exception:
        raise ValueError("Seed connection URL is invalid") from None
    host = (url.host or "").lower().rstrip(".")
    if (url.drivername not in {"postgresql", "postgresql+psycopg"}
            or host != HOST or "-pooler." in host or url.port not in (None, 5432)
            or url.database != DATABASE or url.username != ROLE or not url.password
            or url.query.get("sslmode", "").lower() not in {"require", "verify-full"}):
        raise ValueError("Seed URL does not match the approved direct Vínculo target")
    return SeedTarget(url=url, host=host, database=DATABASE,
                      project_id=PROJECT_ID, branch_id=BRANCH_ID)


def _legacy(db: Session) -> tuple[Merchant, LoyaltyProgram, User]:
    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    if revision != REVISION:
        raise ValueError("Expected the existing Vínculo database at migration 0002")
    if db.bind.dialect.name == "postgresql" and db.execute(text("SELECT current_database()")).scalar_one() != DATABASE:
        raise ValueError("Connected database differs from the approved Vínculo database")
    merchant = db.scalar(select(Merchant).where(Merchant.slug == "vinculo-demo"))
    program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.code == "DEMO_FIVE_STAMPS"))
    customer = db.scalar(select(User).where(User.username == LEGACY_CUSTOMER))
    if (merchant is None or not merchant.active or merchant.owner_user_id is None
            or program is None or program.merchant_id != merchant.id or not program.active
            or customer is None or customer.role != "customer" or not customer.active
            or db.scalar(select(User.role).where(User.id == merchant.owner_user_id)) != "owner"
            or db.scalar(select(LoyaltyMember.id).where(
                LoyaltyMember.user_id == customer.id, LoyaltyMember.program_id == program.id)) is None):
        raise ValueError("The existing commerce, program or customer does not match the approved demo")
    return merchant, program, customer


def _legacy_snapshot(db: Session, merchant: Merchant, program: LoyaltyProgram) -> tuple:
    """Compare the original commerce and ledger before and after our insertions."""
    tables = (
        (LoyaltyMember, LoyaltyMember.program_id),
        (LoyaltyPurchase, LoyaltyPurchase.program_id),
        (LoyaltyVisit, LoyaltyVisit.program_id),
        (LoyaltyRedemption, LoyaltyRedemption.program_id),
        (LoyaltyStampEntry, LoyaltyStampEntry.program_id),
        (LoyaltyReward, LoyaltyReward.program_id),
    )
    rows = tuple(tuple(sorted((tuple(row) for row in db.execute(
        select(*model.__table__.columns).where(scope == program.id)).all()), key=str))
        for model, scope in tables)
    owner = tuple(db.execute(select(*User.__table__.columns).where(
        User.id == merchant.owner_user_id)).one())
    cashier_ids = db.scalars(select(CashierAssignment.user_id).where(
        CashierAssignment.merchant_id == merchant.id)).all()
    cashiers = tuple(sorted((tuple(row) for row in db.execute(
        select(*User.__table__.columns).where(User.id.in_(cashier_ids))).all()), key=str))
    assignments = tuple(sorted((tuple(row) for row in db.execute(
        select(*CashierAssignment.__table__.columns).where(
            CashierAssignment.merchant_id == merchant.id)).all()), key=str))
    branches = tuple(sorted((tuple(row) for row in db.execute(
        select(*MerchantBranch.__table__.columns).where(
            MerchantBranch.merchant_id == merchant.id)).all()), key=str))
    customer_ids = db.scalars(select(LoyaltyMember.user_id).where(
        LoyaltyMember.program_id == program.id)).all()
    customers = tuple(sorted((tuple(row) for row in db.execute(
        select(*User.__table__.columns).where(User.id.in_(customer_ids))).all()), key=str))
    return (merchant.id, merchant.slug, merchant.name, merchant.sector,
            merchant.owner_user_id, merchant.active, program.id, program.code,
            program.name, program.reward_stamps, owner, cashiers, customers,
            assignments, branches, rows)


def _seeded(db: Session, customer: User) -> bool:
    slugs = {row[0] for row in db.execute(select(Merchant.slug)).all()}
    usernames = {row[0] for row in db.execute(select(User.username)).all()}
    target_slugs = {row[0] for row in SHOPS}
    target_users = set(account_usernames())
    if not (slugs & target_slugs) and not (usernames & target_users):
        return False
    if not target_slugs.issubset(slugs) or not target_users.issubset(usernames):
        raise ValueError("Partial multi-commerce seed detected; no changes were made")
    for slug, _, _, _, code, threshold, _, progress, prefix in SHOPS:
        merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
        program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.code == code))
        owner = db.scalar(select(User).where(User.username == f"{prefix}.owner"))
        cashier = db.scalar(select(User).where(User.username == f"{prefix}.cashier"))
        if (merchant is None or program is None or program.merchant_id != merchant.id or not program.active
                or program.reward_stamps != threshold or not merchant.active or owner is None
                or owner.role != "owner" or merchant.owner_user_id != owner.id
                or cashier is None or cashier.role != "cashier" or not cashier.active):
            raise ValueError("Incomplete multi-commerce assignment detected; no changes were made")
        member = db.scalar(select(LoyaltyMember).where(
            LoyaltyMember.user_id == customer.id, LoyaltyMember.program_id == program.id))
        assignment = db.get(CashierAssignment, cashier.id)
        branch = db.scalar(select(MerchantBranch).where(MerchantBranch.merchant_id == merchant.id))
        reward = db.scalar(select(LoyaltyReward).where(LoyaltyReward.program_id == program.id))
        visits = db.scalar(select(func.count()).select_from(LoyaltyVisit).where(
            LoyaltyVisit.program_id == program.id, LoyaltyVisit.member_id == member.id)) if member else 0
        earned = db.scalar(select(func.coalesce(func.sum(LoyaltyStampEntry.amount), 0)).where(
            LoyaltyStampEntry.program_id == program.id, LoyaltyStampEntry.member_id == member.id,
            LoyaltyStampEntry.amount > 0)) if member else 0
        if (member is None or not member.active or branch is None or reward is None
                or assignment is None or assignment.merchant_id != merchant.id or not assignment.active
                or visits < progress or earned < progress):
            raise ValueError("Incomplete multi-commerce data detected; no changes were made")
    return True


def seed(db: Session, passwords: Mapping[str, str]) -> str:
    """Insert only the three additional commerces, or return without changes."""
    legacy_merchant, legacy_program, customer = _legacy(db)
    if _seeded(db, customer):
        return "already_present"
    if (set(passwords) != set(account_usernames()) or any(len(value) < 24 for value in passwords.values())
            or len(set(passwords.values())) != len(passwords)):
        raise ValueError("Six distinct new account passwords of at least 24 characters are required")
    before = _legacy_snapshot(db, legacy_merchant, legacy_program)
    users = {}
    for username in account_usernames():
        role = username.split(".")[-1]
        user = User(username=username, name=f"Demo {username}",
                    password_hash=hash_password(passwords[username]), role=role, active=True)
        db.add(user)
        users[username] = user
    db.flush()
    for slug, name, sector, program_name, code, threshold, reward_name, progress, prefix in SHOPS:
        owner, cashier = users[f"{prefix}.owner"], users[f"{prefix}.cashier"]
        merchant = Merchant(slug=slug, name=name, sector=sector,
                            owner_user_id=owner.id, active=True)
        db.add(merchant); db.flush()
        db.add(MerchantBranch(merchant_id=merchant.id, name="Sucursal principal"))
        db.add(CashierAssignment(user_id=cashier.id, merchant_id=merchant.id))
        program = LoyaltyProgram(merchant_id=merchant.id, code=code, name=program_name,
                                 minimum_purchase=Decimal("10000"), stamps_per_purchase=1,
                                 reward_stamps=threshold, active=True)
        db.add(program); db.flush()
        db.add(LoyaltyReward(program_id=program.id, name=reward_name,
                             stamps_cost=threshold, stock=None, active=True))
        member = LoyaltyMember(user_id=customer.id, program_id=program.id,
                               display_name="Cliente ficticio Vínculo", active=True)
        db.add(member); db.flush()
        for visit_index in range(progress):
            purchase = LoyaltyPurchase(
                program_id=program.id, reference=f"MULTI-{prefix.upper()}-{visit_index + 1:02d}",
                status="COMPLETED", total=Decimal("12000"), cashier_id=cashier.id,
                member_id=member.id, idempotency_key=f"multi-seed-{slug}-{visit_index + 1}",
                completed_at=datetime.now(timezone.utc))
            db.add(purchase); db.flush()
            award_completed_purchase(db, purchase, cashier)
    if _legacy_snapshot(db, legacy_merchant, legacy_program) != before:
        db.rollback()
        raise ValueError("Existing commerce or history changed; seed rolled back")
    db.commit()
    return "created"


def main() -> None:
    env = dict(os.environ)
    target = validate_target(env)
    if not sys.stdin.isatty():
        raise ValueError("Run from a private interactive terminal")
    engine = create_engine(target.url, poolclass=NullPool, pool_pre_ping=True)
    try:
        with Session(engine) as db:
            _, _, customer = _legacy(db)
            if _seeded(db, customer):
                print("Additional commerce data already present; no changes made")
                return
            passwords = {}
            try:
                for username in account_usernames():
                    first = getpass.getpass(f"New password for {username}: ")
                    second = getpass.getpass(f"Confirm password for {username}: ")
                    if first != second:
                        raise ValueError("Password confirmation did not match")
                    passwords[username] = first
                result = seed(db, passwords)
                print(f"Additional fictional commerces {result}; existing data preserved")
            finally:
                passwords.clear()
    finally:
        engine.dispose()


def sanitized_failure(exc: Exception) -> str:
    """Report a seed failure without SQL parameters, connection URLs or passwords."""
    original = getattr(exc, "orig", exc)
    state = getattr(original, "sqlstate", None)
    state = state if isinstance(state, str) and re.fullmatch(r"[A-Z0-9]{5}", state) else "-"
    constraint = getattr(getattr(original, "diag", None), "constraint_name", None)
    constraint = (constraint if isinstance(constraint, str)
                  and re.fullmatch(r"[a-z][a-z0-9_]{0,127}", constraint) else "-")
    frames = traceback.extract_tb(exc.__traceback__)
    app_frames = [frame for frame in frames if frame.filename.endswith(
        ("seed_multi_staging.py", "services/loyalty.py", "services\\loyalty.py"))]
    stage = f"{app_frames[-1].name}:{app_frames[-1].lineno}" if app_frames else "unknown"
    if isinstance(exc, ValueError) and str(exc) == "Password confirmation did not match":
        reason = "PASSWORD_CONFIRMATION"
    elif isinstance(exc, ValueError) and str(exc).startswith("Six distinct new account passwords"):
        reason = "PASSWORD_POLICY"
    elif state == "23505":
        reason = "UNIQUE_CONSTRAINT"
    elif state == "23503":
        reason = "FOREIGN_KEY"
    elif state == "23514":
        reason = "CHECK_CONSTRAINT"
    elif state == "22001":
        reason = "VALUE_TOO_LONG"
    else:
        reason = "OTHER"
    return (f"seed_error stage={stage} type={type(exc).__name__} "
            f"sqlstate={state} constraint={constraint} reason={reason}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(sanitized_failure(exc), file=sys.stderr)
        raise SystemExit(1) from None
