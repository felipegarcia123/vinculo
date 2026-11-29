"""One-shot fictional data for a separately approved VINC-MULTI-001 Neon branch.

No migration or database creation occurs here. Credentials are entered privately by
the operator; the connection target must match the dedicated branch and database.
"""

import getpass
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.auth import hash_password
from app.models import (CashierAssignment, LoyaltyMember, LoyaltyProgram, LoyaltyPurchase,
                        LoyaltyRedemption, LoyaltyReward, LoyaltyVisit, Merchant,
                        MerchantBranch, User)
from app.services.loyalty import award_completed_purchase

REVISION = "0002_merchants_and_program_scope"
DATABASE = "vinculo_multi_001_demo"
ROLE = "vinculo_multi_001"
CUSTOMER_USERNAME = "multi.customer"

# The Mercado reward is only a label. No discount or payment is calculated.
SHOPS = (
    ("cafe-aurora", "Café Aurora", "cafetería", "Aurora: cinco sellos",
     "DEMO_FIVE_STAMPS", 5, "Café de cortesía", 2, "aurora"),
    ("mercado-central", "Mercado Central", "tienda de barrio", "Mercado: diez sellos",
     "MERCADO_TEN_STAMPS", 10, "Descuento ficticio de fidelización", 6, "central"),
    ("distrito-barber", "Distrito Barber", "barbería", "Distrito: seis sellos",
     "DISTRITO_SIX_STAMPS", 6, "Servicio de cortesía", 5, "distrito"),
)


def account_usernames() -> tuple[str, ...]:
    return tuple(f"{row[8]}.{role}" for row in SHOPS for role in ("owner", "cashier")) + (CUSTOMER_USERNAME,)


def validate_target(env: dict[str, str]):
    if env.get("VINCULO_ALLOW_MULTI_STAGING_SEED") != "vinc-multi-001":
        raise ValueError("Explicit one-shot staging seed permission is required")
    expected_host = env.get("VINCULO_MULTI_EXPECTED_HOST", "").strip().lower()
    if not expected_host.endswith(".neon.tech") or not expected_host.startswith("ep-"):
        raise ValueError("A specific Neon endpoint host is required")
    raw_url = env.get("VINCULO_MULTI_SEED_DATABASE_URL", "")
    url = make_url(raw_url)
    if (url.get_backend_name() != "postgresql" or url.host != expected_host
            or url.database != DATABASE or url.username != ROLE
            or url.port not in (None, 5432) or url.query.get("sslmode") != "require"
            or not url.password):
        raise ValueError("The seed URL does not match the approved isolated staging target")
    return url


def _seeded(db: Session) -> bool:
    slugs = {row[0] for row in db.execute(select(Merchant.slug)).all()}
    usernames = {row[0] for row in db.execute(select(User.username)).all()}
    if not (slugs & {row[0] for row in SHOPS}) and not (usernames & set(account_usernames())):
        return False
    if not {row[0] for row in SHOPS}.issubset(slugs) or not set(account_usernames()).issubset(usernames):
        raise ValueError("Partial multi-commerce seed detected; no changes were made")
    customer = db.scalar(select(User).where(User.username == CUSTOMER_USERNAME))
    for slug, _, _, _, code, threshold, _, progress, prefix in SHOPS:
        merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
        program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.code == code))
        if (merchant is None or program is None or program.merchant_id != merchant.id
                or not merchant.active or not program.active or program.reward_stamps != threshold):
            raise ValueError("Incomplete multi-commerce program detected; no changes were made")
        owner = db.scalar(select(User).where(User.username == f"{prefix}.owner"))
        cashier = db.scalar(select(User).where(User.username == f"{prefix}.cashier"))
        member = db.scalar(select(LoyaltyMember).where(
            LoyaltyMember.user_id == customer.id, LoyaltyMember.program_id == program.id))
        reward = db.scalar(select(LoyaltyReward).where(LoyaltyReward.program_id == program.id))
        assignment = db.get(CashierAssignment, cashier.id) if cashier else None
        branch = db.scalar(select(MerchantBranch).where(MerchantBranch.merchant_id == merchant.id))
        visits = db.scalar(select(func.count()).select_from(LoyaltyVisit).where(
            LoyaltyVisit.program_id == program.id, LoyaltyVisit.member_id == member.id)) if member else 0
        if (owner is None or owner.role != "owner" or merchant.owner_user_id != owner.id
                or cashier is None or cashier.role != "cashier" or assignment is None
                or assignment.merchant_id != merchant.id or branch is None or reward is None
                or member is None or not member.active or visits < progress):
            raise ValueError("Incomplete multi-commerce data detected; no changes were made")
    return True


def seed(db: Session, passwords: dict[str, str]) -> str:
    """Create the entire demo atomically, or return without writes after a complete prior run."""
    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    if revision != REVISION:
        raise ValueError("The isolated database must already have revision 0002")
    if _seeded(db):
        return "already_present"
    if set(passwords) != set(account_usernames()) or any(len(value) < 24 for value in passwords.values()) \
            or len(set(passwords.values())) != len(passwords):
        raise ValueError("Seven distinct new account passwords of at least 24 characters are required")
    if (db.scalar(select(func.count()).select_from(User)) != 0
            or db.scalar(select(func.count()).select_from(Merchant)) != 1
            or db.scalar(select(func.count()).select_from(LoyaltyProgram)) != 1
            or db.scalar(select(func.count()).select_from(LoyaltyReward)) != 1
            or db.scalar(select(func.count()).select_from(LoyaltyMember)) != 0
            or db.scalar(select(func.count()).select_from(LoyaltyPurchase)) != 0
            or db.scalar(select(func.count()).select_from(LoyaltyRedemption)) != 0):
        raise ValueError("Database is not a fresh isolated Vínculo baseline; refusing to seed")
    legacy = db.scalar(select(Merchant).where(Merchant.slug == "vinculo-demo").with_for_update())
    program_a = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.code == "DEMO_FIVE_STAMPS"))
    if legacy is None or legacy.owner_user_id is not None or program_a is None \
            or program_a.merchant_id != legacy.id:
        raise ValueError("The baseline merchant or program does not match; refusing to seed")

    users = {}
    for username in account_usernames():
        role = "customer" if username == CUSTOMER_USERNAME else username.split(".")[-1]
        users[username] = User(username=username, name=f"Demo {username}",
                               password_hash=hash_password(passwords[username]), role=role, active=True)
        db.add(users[username])
    db.flush()

    for index, (slug, name, sector, program_name, code, threshold, reward_name, progress, prefix) in enumerate(SHOPS):
        owner, cashier = users[f"{prefix}.owner"], users[f"{prefix}.cashier"]
        if index == 0:
            merchant = legacy
            merchant.slug, merchant.name, merchant.sector = slug, name, sector
            merchant.owner_user_id, merchant.active = owner.id, True
            program = program_a
            program.name, program.reward_stamps = program_name, threshold
            reward = db.scalar(select(LoyaltyReward).where(LoyaltyReward.program_id == program.id))
            reward.name, reward.stamps_cost = reward_name, threshold
        else:
            merchant = Merchant(slug=slug, name=name, sector=sector,
                                owner_user_id=owner.id, active=True)
            db.add(merchant); db.flush()
            db.add(MerchantBranch(merchant_id=merchant.id, name="Sucursal principal"))
            program = LoyaltyProgram(merchant_id=merchant.id, code=code, name=program_name,
                                     minimum_purchase=Decimal("10000"), stamps_per_purchase=1,
                                     reward_stamps=threshold, active=True)
            db.add(program); db.flush()
            db.add(LoyaltyReward(program_id=program.id, name=reward_name,
                                 stamps_cost=threshold, stock=None, active=True))
        db.add(CashierAssignment(user_id=cashier.id, merchant_id=merchant.id))
        member = LoyaltyMember(user_id=users[CUSTOMER_USERNAME].id, program_id=program.id,
                               display_name="Cliente ficticio", active=True)
        db.add(member); db.flush()
        for visit_index in range(progress):
            purchase = LoyaltyPurchase(program_id=program.id, reference=f"MULTI-{prefix.upper()}-{visit_index + 1:02d}",
                                       status="COMPLETED", total=Decimal("12000"),
                                       cashier_id=cashier.id, member_id=member.id,
                                       idempotency_key=f"multi-seed-{slug}-{visit_index + 1}",
                                       completed_at=datetime.now(timezone.utc))
            db.add(purchase); db.flush()
            award_completed_purchase(db, purchase, cashier)
    db.commit()
    return "created"


def main() -> None:
    url = validate_target(dict(os.environ))
    engine = create_engine(url, poolclass=NullPool)
    try:
        with Session(engine) as db:
            if _seeded(db):
                print("Multi-commerce demo data already present; no changes made")
                return
            if not sys.stdin.isatty():
                raise ValueError("Run from an interactive private terminal to enter new passwords")
            passwords = {username: getpass.getpass(f"New password for {username}: ")
                         for username in account_usernames()}
            try:
                result = seed(db, passwords)
                print(f"Multi-commerce demo seed {result}; no password was printed")
            finally:
                passwords.clear()
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Multi-commerce staging seed stopped; target or data check failed", file=sys.stderr)
        raise SystemExit(1) from None
