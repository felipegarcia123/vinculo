from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.core.db import Base
from app.models import (LoyaltyMember, LoyaltyProgram, LoyaltyPurchase, LoyaltyReward,
                        LoyaltyStampEntry, LoyaltyVisit, Merchant, MerchantBranch, User)
from app.scripts.seed_multi_staging import (SHOPS, account_usernames, seed,
                                            validate_target)


def test_target_requires_exact_dedicated_neon_host_database_and_role():
    env = {
        "VINCULO_ALLOW_MULTI_STAGING_SEED": "vinc-multi-001",
        "VINCULO_MULTI_EXPECTED_HOST": "ep-fictional.neon.tech",
        "VINCULO_MULTI_SEED_DATABASE_URL":
            "postgresql+psycopg://vinculo_multi_001:fictional@ep-fictional.neon.tech:5432/"
            "vinculo_multi_001_demo?sslmode=require",
    }
    assert validate_target(env).database == "vinculo_multi_001_demo"
    with pytest.raises(ValueError):
        validate_target({**env, "VINCULO_MULTI_EXPECTED_HOST": "ep-another.neon.tech"})
    with pytest.raises(ValueError):
        validate_target({**env, "VINCULO_MULTI_SEED_DATABASE_URL":
                         env["VINCULO_MULTI_SEED_DATABASE_URL"].replace("vinculo_multi_001_demo", "neondb")})


def test_staging_seed_creates_three_isolated_programs_once():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    passwords = {username: f"fictional-unique-password-for-{username}-2026"
                 for username in account_usernames()}
    try:
        with Session(engine) as db:
            db.execute(text("CREATE TABLE alembic_version (version_num varchar(32) NOT NULL)"))
            db.execute(text("INSERT INTO alembic_version VALUES ('0002_merchants_and_program_scope')"))
            legacy = Merchant(slug="vinculo-demo", name="Demo", sector="general", active=False)
            db.add(legacy); db.flush()
            db.add(MerchantBranch(merchant_id=legacy.id, name="Sucursal principal"))
            program = LoyaltyProgram(merchant_id=legacy.id, code="DEMO_FIVE_STAMPS",
                                     name="Cartilla de barrio", minimum_purchase=Decimal("10000"),
                                     stamps_per_purchase=1, reward_stamps=5)
            db.add(program); db.flush()
            db.add(LoyaltyReward(program_id=program.id, name="Premio", stamps_cost=5, stock=10))
            db.commit()
            assert seed(db, passwords) == "created"
            assert seed(db, passwords) == "already_present"
            assert db.scalar(select(func.count()).select_from(Merchant)) == 3
            assert db.scalar(select(func.count()).select_from(User)) == 7
            assert db.scalar(select(func.count()).select_from(LoyaltyMember)) == 3
            assert db.scalar(select(func.count()).select_from(LoyaltyPurchase)) == 13
            assert db.scalar(select(func.count()).select_from(LoyaltyVisit)) == 13
            for slug, _, _, _, _, target, _, progress, _ in SHOPS:
                merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
                program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.merchant_id == merchant.id))
                member = db.scalar(select(LoyaltyMember).where(LoyaltyMember.program_id == program.id))
                earned = db.scalar(select(func.sum(LoyaltyStampEntry.amount)).where(
                    LoyaltyStampEntry.member_id == member.id))
                assert program.reward_stamps == target
                assert earned == progress
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
