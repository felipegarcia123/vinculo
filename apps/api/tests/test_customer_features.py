"""Customer intelligence uses fictional, isolated fixture data only."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.models import (LoyaltyMember, LoyaltyProgram, LoyaltyPurchase, LoyaltyRedemption,
                        LoyaltyStampEntry, LoyaltyVisit, Merchant, User)
from app.services.customer_features import RULES_VERSION, build_customer_features
from conftest import login


AS_OF = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def add_visit(db, member, program, cashier, *, days_ago, sequence):
    moment = AS_OF - timedelta(days=days_ago)
    purchase = LoyaltyPurchase(program_id=program.id, reference=f"FEATURE-{sequence}",
                               status="COMPLETED", total=Decimal("12000"), cashier_id=cashier.id,
                               member_id=member.id, idempotency_key=f"feature-{sequence}",
                               completed_at=moment, created_at=moment)
    db.add(purchase); db.flush()
    visit = LoyaltyVisit(program_id=program.id, member_id=member.id, purchase_id=purchase.id,
                         cashier_id=cashier.id, purchase_total=Decimal("12000"), created_at=moment)
    db.add(visit); db.flush()
    db.add(LoyaltyStampEntry(program_id=program.id, member_id=member.id, visit_id=visit.id,
                             amount=1, reason="VISIT", created_at=moment))


def test_features_recurrence_stamps_redemption_and_as_of(auth_context):
    db, users, members, program, reward = auth_context
    members[0].created_at = AS_OF - timedelta(days=100)
    members[1].created_at = AS_OF - timedelta(days=2)
    for sequence, days in enumerate((21, 14, 7), 1):
        add_visit(db, members[0], program, users["cashier"], days_ago=days, sequence=sequence)
    redemption = LoyaltyRedemption(program_id=program.id, member_id=members[0].id,
                                   reward_id=reward.id, cashier_id=users["cashier"].id,
                                   stamps_spent=1, idempotency_key="feature-redemption",
                                   status="REDEEMED", created_at=AS_OF - timedelta(days=1))
    db.add(redemption); db.flush()
    db.add(LoyaltyStampEntry(program_id=program.id, member_id=members[0].id,
                             redemption_id=redemption.id, amount=-1, reason="REDEMPTION",
                             created_at=redemption.created_at))
    add_visit(db, members[0], program, users["cashier"], days_ago=-1, sequence=4)
    db.commit()

    batch = build_customer_features(db, users["owner"], as_of=AS_OF)
    by_id = {item.member_id: item for item in batch.features}
    recurring, new = by_id[members[0].id], by_id[members[1].id]
    assert (batch.merchant_id, batch.rules_version, batch.as_of) == (program.merchant_id, RULES_VERSION, AS_OF)
    assert (recurring.merchant_id, recurring.program_id, recurring.member_id) == (
        program.merchant_id, program.id, members[0].id)
    assert (recurring.evidence_status, recurring.visits_total, recurring.visits_30_days,
            recurring.visits_90_days, recurring.frequency_per_30_days) == (
                "individual_baseline", 3, 3, 3, 1.0)
    assert (recurring.recency_days, recurring.median_interval_days, recurring.membership_age_days) == (7, 7.0, 100)
    assert (recurring.visits_0_30_days, recurring.visits_30_60_days,
            recurring.visits_60_90_days) == (3, 0, 0)
    assert (recurring.longest_interval_days, recurring.last_interval_days,
            recurring.distinct_visit_days) == (7, 7, 3)
    assert (recurring.temporal_evidence_status, recurring.frequency_change_30_days,
            recurring.frequency_ratio_30_days, recurring.inactivity_ratio) == (
                "no_prior_activity", None, None, 1.0)
    assert (recurring.stamps_earned, recurring.stamps_spent, recurring.balance,
            recurring.redemption_count, recurring.stamps_to_reward, recurring.reward_progress_percent) == (
                3, 1, 2, 1, 3, 40)
    assert (recurring.reference_source, recurring.reference_days) == ("individual", 7.0)
    assert (new.evidence_status, new.visits_total, new.last_visit, new.recency_days) == ("new", 0, None, None)
    assert (new.temporal_evidence_status, new.inactivity_ratio) == ("no_visits", None)
    assert (new.reference_source, batch.merchant_median_interval_days) == ("none", None)
    assert not hasattr(recurring, "purchase_total")


def test_sparse_same_day_and_sector_reference(auth_context):
    db, users, members, program, _ = auth_context
    members[0].created_at = AS_OF - timedelta(days=40)
    members[1].created_at = AS_OF - timedelta(days=40)
    for sequence in range(3):
        add_visit(db, members[0], program, users["cashier"], days_ago=4, sequence=10 + sequence)
    db.commit()

    batch = build_customer_features(db, users["owner"], as_of=AS_OF,
                                    sector_thresholds={db.get(Merchant, program.merchant_id).sector: 21})
    sparse = next(item for item in batch.features if item.member_id == members[0].id)
    no_visits = next(item for item in batch.features if item.member_id == members[1].id)
    assert (sparse.visits_total, sparse.median_interval_days, sparse.evidence_status) == (
        3, None, "insufficient_history")
    assert (no_visits.evidence_status, no_visits.visits_total) == ("enrolled_no_visits", 0)
    assert (sparse.reference_source, sparse.reference_days) == ("sector", 21.0)
    assert (no_visits.reference_source, no_visits.reference_days) == ("sector", 21.0)
    with pytest.raises(ValueError, match="timezone-aware"):
        build_customer_features(db, users["owner"], as_of=AS_OF.replace(tzinfo=None))
    with pytest.raises(ValueError, match="positive"):
        build_customer_features(db, users["owner"], as_of=AS_OF,
                                sector_thresholds={db.get(Merchant, program.merchant_id).sector: 0})


def test_visit_windows_include_boundary_and_exclude_older_history(auth_context):
    db, users, members, program, _ = auth_context
    members[0].created_at = AS_OF - timedelta(days=120)
    for sequence, days in enumerate((91, 90, 30), 200):
        add_visit(db, members[0], program, users["cashier"], days_ago=days, sequence=sequence)
    db.commit()

    feature = next(item for item in build_customer_features(db, users["owner"], as_of=AS_OF).features
                   if item.member_id == members[0].id)
    assert (feature.visits_total, feature.visits_30_days, feature.visits_90_days,
            feature.frequency_per_30_days, feature.recency_days) == (3, 1, 2, 0.67, 30)
    assert (feature.visits_0_30_days, feature.visits_30_60_days,
            feature.visits_60_90_days) == (1, 0, 1)
    assert (feature.temporal_evidence_status, feature.frequency_change_30_days,
            feature.frequency_ratio_30_days) == ("ready", 0.5, 2.0)
    assert (feature.longest_interval_days, feature.last_interval_days,
            feature.inactivity_ratio) == (60, 60, 0.984)


def test_temporal_window_edges_and_same_day_visits(auth_context):
    db, users, members, program, _ = auth_context
    members[0].created_at = AS_OF - timedelta(days=120)
    for sequence, days in enumerate((90, 60, 30, 30, 0, -1), 300):
        add_visit(db, members[0], program, users["cashier"], days_ago=days, sequence=sequence)
    db.commit()

    feature = next(item for item in build_customer_features(db, users["owner"], as_of=AS_OF).features
                   if item.member_id == members[0].id)
    assert (feature.visits_total, feature.visits_0_30_days, feature.visits_30_60_days,
            feature.visits_60_90_days, feature.visits_90_days) == (5, 3, 1, 1, 5)
    assert (feature.distinct_visit_days, feature.median_interval_days,
            feature.longest_interval_days, feature.last_interval_days) == (4, 30.0, 30, 30)
    assert (feature.temporal_evidence_status, feature.frequency_change_30_days,
            feature.frequency_ratio_30_days, feature.inactivity_ratio) == ("ready", 2.0, 3.0, 0.0)


def test_temporal_zero_prior_short_membership_and_no_reference(auth_context):
    db, users, members, program, _ = auth_context
    members[0].created_at = AS_OF - timedelta(days=120)
    members[1].created_at = AS_OF - timedelta(days=20)
    for sequence, days in enumerate((20, 10, 0), 400):
        add_visit(db, members[0], program, users["cashier"], days_ago=days, sequence=sequence)
    for sequence, days in enumerate((12, 8, 4), 410):
        add_visit(db, members[1], program, users["cashier"], days_ago=days, sequence=sequence)
    db.commit()

    by_id = {item.member_id: item for item in build_customer_features(db, users["owner"], as_of=AS_OF).features}
    old, short = by_id[members[0].id], by_id[members[1].id]
    assert (old.temporal_evidence_status, old.frequency_change_30_days,
            old.frequency_ratio_30_days) == ("no_prior_activity", None, None)
    assert (short.temporal_evidence_status, short.frequency_change_30_days,
            short.frequency_ratio_30_days) == ("short_membership", None, None)
    assert short.inactivity_ratio == 1.0

    for member in members:
        member.created_at = AS_OF - timedelta(days=120)
    db.query(LoyaltyStampEntry).delete()
    db.query(LoyaltyVisit).delete()
    db.query(LoyaltyPurchase).delete()
    db.commit()
    add_visit(db, members[0], program, users["cashier"], days_ago=10, sequence=420)
    db.commit()
    sparse = next(item for item in build_customer_features(db, users["owner"], as_of=AS_OF).features
                  if item.member_id == members[0].id)
    assert (sparse.temporal_evidence_status, sparse.reference_source,
            sparse.inactivity_ratio, sparse.last_interval_days) == (
                "insufficient_visit_days", "none", None, None)


def test_merchant_reference_and_query_count_do_not_grow_per_member(auth_context):
    db, users, members, program, _ = auth_context
    members[0].created_at = AS_OF - timedelta(days=100)
    for sequence, days in enumerate((30, 20, 10), 20):
        add_visit(db, members[0], program, users["cashier"], days_ago=days, sequence=sequence)
    for index, cadence in enumerate((6, 8), 1):
        user = User(name=f"Synthetic {index}", username=f"synthetic-feature-{index}",
                    password_hash="unused", role="customer", active=True)
        db.add(user); db.flush()
        member = LoyaltyMember(user_id=user.id, program_id=program.id,
                               display_name=user.name, created_at=AS_OF - timedelta(days=100))
        db.add(member); db.flush()
        for sequence, days in enumerate((cadence * 3, cadence * 2, cadence), index * 10 + 100):
            add_visit(db, member, program, users["cashier"], days_ago=days, sequence=sequence)
    for index in range(20):
        user = User(name=f"Extra {index}", username=f"extra-feature-{index}",
                    password_hash="unused", role="customer", active=True)
        db.add(user); db.flush()
        db.add(LoyaltyMember(user_id=user.id, program_id=program.id,
                             display_name=user.name, created_at=AS_OF - timedelta(days=60)))
    db.commit()

    queries = []
    def count_select(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            queries.append(statement)
    event.listen(db.bind, "before_cursor_execute", count_select)
    try:
        batch = build_customer_features(db, users["owner"], as_of=AS_OF)
    finally:
        event.remove(db.bind, "before_cursor_execute", count_select)
    assert len(batch.features) == 24
    assert len(queries) <= 5
    assert (batch.merchant_reference_members, batch.merchant_median_interval_days) == (3, 8.0)
    fallback = next(item for item in batch.features if item.display_name == "Cliente dos")
    assert (fallback.reference_source, fallback.reference_days) == ("merchant", 8.0)
    assert fallback.inactivity_ratio is None


def test_features_and_analytics_remain_scoped_to_owner(auth_context, client):
    db, users, members, program, _ = auth_context
    other_owner = User(name="Owner B", username="owner-b-feature", password_hash="unused", role="owner")
    db.add(other_owner); db.flush()
    other_merchant = Merchant(slug="other-feature-shop", name="Other", sector="barbería",
                              owner_user_id=other_owner.id, active=True)
    db.add(other_merchant); db.flush()
    other_program = LoyaltyProgram(merchant_id=other_merchant.id, code="OTHER-FEATURE", name="Other",
                                   minimum_purchase=Decimal("0"), stamps_per_purchase=1, reward_stamps=6)
    db.add(other_program); db.flush()
    other_member = LoyaltyMember(user_id=users["customer"].id, program_id=other_program.id,
                                 display_name="Same global customer", created_at=AS_OF - timedelta(days=60))
    db.add(other_member); db.flush()
    add_visit(db, other_member, other_program, users["cashier"], days_ago=2, sequence=999)
    db.commit()

    first = build_customer_features(db, users["owner"], as_of=AS_OF)
    second = build_customer_features(db, other_owner, as_of=AS_OF)
    assert {item.program_id for item in first.features} == {program.id}
    assert {item.program_id for item in second.features} == {other_program.id}
    assert {item.merchant_id for item in first.features} == {program.merchant_id}
    assert second.features[0].visits_total == 1
    assert second.features[0].visits_0_30_days == 1
    assert all(item.visits_total == 0 for item in first.features)
    assert all(item.visits_0_30_days == 0 for item in first.features)

    assert login(client, "owner-test").status_code == 200
    result = client.get("/api/v1/loyalty/analytics")
    assert result.status_code == 200
    assert result.json()["merchant_id"] == str(program.merchant_id)
    assert (result.json()["members_active"], result.json()["visits_last_30_days"]) == (2, 0)
    assert {"inactive_members", "pattern_breaks", "campaign_drafts", "members_without_pattern_data"} <= result.json().keys()
