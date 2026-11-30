"""Deterministic rules and authenticated commerce boundaries for the intelligence contract."""

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import event

from app.models import LoyaltyMember, LoyaltyProgram, Merchant, User
from app.services.customer_features import CustomerFeature, CustomerFeatureBatch
from app.services.customer_intelligence import (IntelligenceRules, build_customer_intelligence,
                                                evaluate_customer_features, explain_customer_feature)
from conftest import login


AS_OF = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def feature(**changes):
    values = dict(merchant_id=uuid4(), program_id=uuid4(), member_id=uuid4(), display_name="Ficticio",
                  as_of=AS_OF, rules_version="customer-features-v2", joined_at=AS_OF,
                  membership_age_days=120, evidence_status="individual_baseline",
                  visits_total=12, visits_30_days=4, visits_90_days=12,
                  visits_0_30_days=4, visits_30_60_days=4, visits_60_90_days=4,
                  frequency_per_30_days=4.0, frequency_change_30_days=0.0,
                  frequency_ratio_30_days=1.0, last_visit=AS_OF, recency_days=4,
                  median_interval_days=8.0, longest_interval_days=10, last_interval_days=8,
                  distinct_visit_days=12, temporal_evidence_status="ready", stamps_earned=12,
                  stamps_spent=10, balance=2, redemption_count=2, reward_stamps=5,
                  stamps_to_reward=3, reward_progress_percent=40, reference_source="individual",
                  reference_days=8.0, inactivity_ratio=0.5)
    values.update(changes)
    return CustomerFeature(**values)


def codes(rows):
    return {row["code"] for row in rows}


def test_lifecycle_and_missing_evidence_are_not_called_normal():
    rules = IntelligenceRules()
    new = explain_customer_feature(feature(evidence_status="new", membership_age_days=2,
        visits_total=0, visits_30_days=0, visits_90_days=0, balance=0,
        temporal_evidence_status="no_visits", reference_source="none", reference_days=None,
        inactivity_ratio=None, recency_days=None, last_interval_days=None, longest_interval_days=None), rules)
    assert new["lifecycle"] == "new"
    assert new["signals"] == []
    assert codes(new["opportunities"]) == {"first_visit_activation"}
    enrolled = explain_customer_feature(feature(evidence_status="enrolled_no_visits", visits_total=0,
        temporal_evidence_status="no_visits", reference_source="none", reference_days=None,
        inactivity_ratio=None), rules)
    assert enrolled["lifecycle"] == "enrolled_no_visits"
    sparse = explain_customer_feature(feature(evidence_status="insufficient_history",
        temporal_evidence_status="insufficient_visit_days", reference_source="merchant",
        reference_days=8.0, inactivity_ratio=4.0), rules)
    assert sparse["lifecycle"] == "insufficient_history"
    assert sparse["signals"] == []
    assert "customer_recovery" not in codes(sparse["opportunities"])
    no_prior = explain_customer_feature(feature(temporal_evidence_status="no_prior_activity",
        frequency_ratio_30_days=None), rules)
    assert "usual_pace" not in codes(no_prior["signals"])
    assert "loyalty" not in codes(no_prior["opportunities"])


def test_inactivity_boundaries_and_historical_gap_do_not_imply_current_deterioration():
    rules = IntelligenceRules()
    historical = explain_customer_feature(feature(longest_interval_days=24,
        last_interval_days=8, inactivity_ratio=0.5), rules)
    assert {"usual_pace", "historical_long_gap"} <= codes(historical["signals"])
    assert "customer_recovery" not in codes(historical["opportunities"])
    last_gap = explain_customer_feature(feature(longest_interval_days=24,
        last_interval_days=24, frequency_ratio_30_days=1.0, inactivity_ratio=0.5), rules)
    assert "possible_frequency_change" in codes(last_gap["signals"])
    assert "usual_pace" not in codes(last_gap["signals"])
    assert "customer_recovery" not in codes(last_gap["opportunities"])
    delayed = explain_customer_feature(feature(inactivity_ratio=1.5), rules)
    assert "visit_delay" in codes(delayed["signals"])
    assert "customer_recovery" in codes(delayed["opportunities"])
    high = explain_customer_feature(feature(inactivity_ratio=3.0), rules)
    assert "high_inactivity" in codes(high["signals"])
    assert "visit_delay" not in codes(high["signals"])
    assert next(s for s in high["signals"] if s["code"] == "high_inactivity")["reference"] == {
        "source": "individual", "days": 8.0}


def test_reactivation_requires_recent_acceleration_and_temporal_evidence():
    rules = IntelligenceRules()
    candidate = feature(longest_interval_days=32, last_interval_days=24,
                        visits_30_60_days=0, visits_60_90_days=4,
                        frequency_ratio_30_days=2.0, inactivity_ratio=0.5)
    active = explain_customer_feature(candidate, rules)
    assert {"historical_long_gap", "possible_frequency_change", "possible_reactivation"} <= codes(active["signals"])
    assert next(s for s in active["signals"] if s["code"] == "possible_reactivation")["evidence"]["sufficient"]
    assert "possible_reactivation" not in codes(explain_customer_feature(
        replace(candidate, frequency_ratio_30_days=1.0), rules)["signals"])
    assert "possible_reactivation" not in codes(explain_customer_feature(
        replace(candidate, temporal_evidence_status="short_membership"), rules)["signals"])
    assert "possible_reactivation" not in codes(explain_customer_feature(
        replace(candidate, inactivity_ratio=1.5), rules)["signals"])
    assert "possible_reactivation" not in codes(explain_customer_feature(
        replace(candidate, visits_30_60_days=2), rules)["signals"])


def test_opportunities_coexist_and_aggregate_by_program():
    rules = IntelligenceRules()
    first = feature(balance=5, stamps_to_reward=0)
    second = replace(feature(merchant_id=first.merchant_id, program_id=first.program_id),
                     balance=4, stamps_to_reward=1, member_id=uuid4())
    other = feature(merchant_id=first.merchant_id, program_id=uuid4(),
                    evidence_status="insufficient_history", visits_total=0,
                    temporal_evidence_status="no_visits", reference_source="none",
                    reference_days=None, inactivity_ratio=None)
    result = evaluate_customer_features(CustomerFeatureBatch(first.merchant_id, AS_OF,
        "customer-features-v2", 8.0, 2, (first, second, other)), rules)
    assert result["merchant"]["members"] == 3
    assert result["merchant"]["opportunities"] == {
        "reward_available": 1, "one_stamp_to_reward": 1, "loyalty": 2, "first_visit_activation": 1}
    assert len(result["programs"]) == 2
    assert sum(p["members"] for p in result["programs"]) == 3
    assert result["rules_version"] == rules.version
    assert result["features_version"] == "customer-features-v2"
    assert all("display_name" not in card for card in result["cards"])
    with pytest.raises(ValueError, match="another merchant"):
        evaluate_customer_features(CustomerFeatureBatch(first.merchant_id, AS_OF,
            "customer-features-v2", 8.0, 2, (first, feature())), rules)


def test_rule_configuration_rejects_invalid_thresholds():
    experimental = IntelligenceRules(version="customer-intelligence-experiment", delay_ratio=2.0,
                                     high_inactivity_ratio=4.0)
    result = explain_customer_feature(feature(inactivity_ratio=1.5), experimental)
    assert "visit_delay" not in codes(result["signals"])
    assert "usual_pace" in codes(result["signals"])
    with pytest.raises(ValueError):
        IntelligenceRules(delay_ratio=3, high_inactivity_ratio=1.5)
    with pytest.raises(ValueError):
        IntelligenceRules(prolonged_interval_ratio=1)


def test_intelligence_endpoint_and_queries_stay_with_authenticated_owner(auth_context, client):
    db, users, members, program, _ = auth_context
    second_owner = User(name="Dueño B", username="owner-intel-b", password_hash="unused", role="owner")
    db.add(second_owner); db.flush()
    second_merchant = Merchant(slug="intel-b", name="Comercio B", sector="barbería",
                               owner_user_id=second_owner.id, active=True)
    db.add(second_merchant); db.flush()
    second_program = LoyaltyProgram(merchant_id=second_merchant.id, code="INTEL-B", name="B",
                                    minimum_purchase=Decimal("0"), stamps_per_purchase=1, reward_stamps=6)
    db.add(second_program); db.flush()
    db.add(LoyaltyMember(user_id=users["customer"].id, program_id=second_program.id,
                         display_name="Cliente compartido"))
    db.commit()

    statements = []
    def count_select(_connection, _cursor, sql, _parameters, _context, _executemany):
        if sql.lstrip().upper().startswith("SELECT"):
            statements.append(sql)
    event.listen(db.bind, "before_cursor_execute", count_select)
    try:
        owned = build_customer_intelligence(db, users["owner"], as_of=AS_OF)
    finally:
        event.remove(db.bind, "before_cursor_execute", count_select)
    other = build_customer_intelligence(db, second_owner, as_of=AS_OF)
    assert len(statements) <= 5
    assert {card["program_id"] for card in owned["cards"]} == {str(program.id)}
    assert {card["program_id"] for card in other["cards"]} == {str(second_program.id)}
    assert len(owned["cards"]) == 2 and len(other["cards"]) == 1
    assert client.get("/api/v1/loyalty/intelligence").status_code == 401
    assert login(client, "owner-test").status_code == 200
    response = client.get("/api/v1/loyalty/intelligence")
    assert response.status_code == 200
    assert response.json()["merchant_id"] == str(program.merchant_id)
    assert {card["program_id"] for card in response.json()["cards"]} == {str(program.id)}
    assert login(client, "customer-test").status_code == 200
    assert client.get("/api/v1/loyalty/intelligence").status_code == 403
