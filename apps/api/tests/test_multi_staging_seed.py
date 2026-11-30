from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import Base
from app.models import (CashierAssignment, LoyaltyMember, LoyaltyProgram, LoyaltyPurchase,
                        LoyaltyRedemption, LoyaltyReward, LoyaltyStampEntry, LoyaltyVisit,
                        Merchant, MerchantBranch, User)
from app.scripts.seed_multi_staging import (BRANCH_ID, DATABASE, HOST, MANUAL_CONFIRMATION,
                                            PROJECT_ID, SHOPS,
                                            _legacy_snapshot, account_usernames, seed,
                                            sanitized_failure, validate_target)
from app.services.loyalty import award_completed_purchase, redeem_reward


def test_target_requires_exact_existing_neon_project_branch_host_database_and_role():
    env = {
        "VINCULO_ALLOW_MULTI_EXISTING_SEED": "vinc-multi-001",
        "VINCULO_MULTI_EXPECTED_PROJECT_ID": PROJECT_ID,
        "VINCULO_MULTI_EXPECTED_BRANCH_ID": BRANCH_ID,
        "VINCULO_MULTI_EXPECTED_HOST": HOST,
        "VINCULO_MULTI_MANUAL_CONFIRMATION": MANUAL_CONFIRMATION,
        "VINCULO_MULTI_SEED_DATABASE_URL":
            f"postgresql+psycopg://vinculo_demo_owner:fictional@{HOST}:5432/{DATABASE}?sslmode=require",
    }
    assert validate_target(env).database == DATABASE
    for key, value in (
        ("VINCULO_MULTI_EXPECTED_PROJECT_ID", "other-project"),
        ("VINCULO_MULTI_EXPECTED_BRANCH_ID", "br-other"),
        ("VINCULO_MULTI_EXPECTED_HOST", "ep-other.neon.tech"),
        ("VINCULO_MULTI_MANUAL_CONFIRMATION", "unconfirmed"),
        ("VINCULO_MULTI_SEED_DATABASE_URL", env["VINCULO_MULTI_SEED_DATABASE_URL"].replace(
            DATABASE, "other_database")),
    ):
        with pytest.raises(ValueError):
            validate_target({**env, key: value})


def test_seed_failure_report_excludes_sql_parameters_and_passwords():
    class DatabaseError(Exception):
        sqlstate = "23505"
        diag = type("Diag", (), {"constraint_name": "uq_loyalty_purchases_idempotency"})()

    error = IntegrityError("secret SQL", {"password": "secret value"}, DatabaseError("secret value"))
    report = sanitized_failure(error)
    assert "type=IntegrityError" in report
    assert "sqlstate=23505" in report
    assert "reason=UNIQUE_CONSTRAINT" in report
    assert "secret" not in report
    assert "PASSWORD_POLICY" in sanitized_failure(ValueError(
        "Six distinct new account passwords of at least 24 characters are required"))


def _existing_demo(db: Session) -> tuple[Merchant, LoyaltyProgram, User]:
    db.execute(text("CREATE TABLE alembic_version (version_num varchar(50) NOT NULL)"))
    db.execute(text("INSERT INTO alembic_version VALUES ('0002_merchants_and_program_scope')"))
    owner = User(username="vinculo-owner", name="Legacy Owner", password_hash="fictional",
                 role="owner", active=True)
    cashier = User(username="vinculo-cashier", name="Legacy Cashier", password_hash="fictional",
                   role="cashier", active=True)
    customer = User(username="vinculo-customer", name="Legacy Customer", password_hash="fictional",
                    role="customer", active=True)
    db.add_all([owner, cashier, customer]); db.flush()
    merchant = Merchant(slug="vinculo-demo", name="Original demo", sector="general",
                        owner_user_id=owner.id, active=True)
    db.add(merchant); db.flush()
    db.add(MerchantBranch(merchant_id=merchant.id, name="Sucursal principal"))
    db.add(CashierAssignment(user_id=cashier.id, merchant_id=merchant.id))
    program = LoyaltyProgram(merchant_id=merchant.id, code="DEMO_FIVE_STAMPS",
                             name="Original program", minimum_purchase=Decimal("10000"),
                             stamps_per_purchase=1, reward_stamps=5, active=True)
    db.add(program); db.flush()
    reward = LoyaltyReward(program_id=program.id, name="Original reward", stamps_cost=5,
                           stock=10, active=True)
    member = LoyaltyMember(user_id=customer.id, program_id=program.id,
                           display_name="Original member", active=True)
    db.add_all([reward, member]); db.flush()
    for index in range(5):
        purchase = LoyaltyPurchase(program_id=program.id, reference=f"LEGACY-{index}",
                                   status="COMPLETED", total=Decimal("12000"),
                                   cashier_id=cashier.id, member_id=member.id,
                                   idempotency_key=f"legacy-{index}")
        db.add(purchase); db.flush()
        award_completed_purchase(db, purchase, cashier)
    db.commit()
    redeem_reward(db, member.id, reward.id, cashier, "legacy-redemption")
    return merchant, program, customer


def test_seed_adds_merchants_once_without_changing_existing_history():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    passwords = {username: f"fictional-unique-password-for-{username}-2026"
                 for username in account_usernames()}
    try:
        with Session(engine) as db:
            merchant, program, customer = _existing_demo(db)
            original = _legacy_snapshot(db, merchant, program)
            assert seed(db, passwords) == "created"
            assert _legacy_snapshot(db, merchant, program) == original
            assert seed(db, passwords) == "already_present"
            assert _legacy_snapshot(db, merchant, program) == original
            assert db.scalar(select(func.count()).select_from(Merchant)) == 4
            assert db.scalar(select(func.count()).select_from(User)) == 9
            assert db.scalar(select(func.count()).select_from(LoyaltyMember)) == 4
            assert db.scalar(select(func.count()).select_from(LoyaltyPurchase)) == 18
            assert db.scalar(select(func.count()).select_from(LoyaltyVisit)) == 18
            assert db.scalar(select(func.count()).select_from(LoyaltyRedemption)) == 1
            for slug, _, _, _, _, target, _, progress, _ in SHOPS:
                added_merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
                added_program = db.scalar(select(LoyaltyProgram).where(
                    LoyaltyProgram.merchant_id == added_merchant.id))
                member = db.scalar(select(LoyaltyMember).where(
                    LoyaltyMember.program_id == added_program.id,
                    LoyaltyMember.user_id == customer.id))
                earned = db.scalar(select(func.sum(LoyaltyStampEntry.amount)).where(
                    LoyaltyStampEntry.member_id == member.id))
                assert added_program.reward_stamps == target
                assert earned == progress
            aurora = db.scalar(select(LoyaltyProgram).where(
                LoyaltyProgram.code == "AURORA_FIVE_STAMPS"))
            aurora_member = db.scalar(select(LoyaltyMember).where(
                LoyaltyMember.program_id == aurora.id))
            cashier = db.scalar(select(User).where(User.username == "aurora.cashier"))
            later_purchase = LoyaltyPurchase(program_id=aurora.id, reference="LATER-AURORA",
                                             status="COMPLETED", total=Decimal("12000"),
                                             cashier_id=cashier.id, member_id=aurora_member.id,
                                             idempotency_key="later-aurora")
            db.add(later_purchase); db.flush()
            award_completed_purchase(db, later_purchase, cashier)
            db.commit()
            assert seed(db, passwords) == "already_present"
            assert db.scalar(select(func.count()).select_from(LoyaltyPurchase)) == 19
            assert _legacy_snapshot(db, merchant, program) == original
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_partial_seed_is_rejected_without_adding_accounts():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            _existing_demo(db)
            db.add(User(username="aurora.owner", name="Partial", password_hash="fictional",
                        role="owner", active=True))
            db.commit()
            with pytest.raises(ValueError, match="Partial"):
                seed(db, {username: f"fictional-{username}-password-long-enough"
                          for username in account_usernames()})
            assert db.scalar(select(func.count()).select_from(Merchant)) == 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
