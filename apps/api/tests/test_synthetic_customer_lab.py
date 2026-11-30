from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from app.models import (LoyaltyMember, LoyaltyPurchase, LoyaltyRedemption,
                        LoyaltyStampEntry, LoyaltyVisit, Merchant, User)
from app.scripts.run_synthetic_customer_lab import _test_url
from app.services.synthetic_customer_lab import ARCHETYPES, generate_scenario


AS_OF = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def test_seeded_scenario_is_reproducible_and_has_no_future_events():
    first = generate_scenario(35, seed=4217, as_of=AS_OF)
    repeated = generate_scenario(35, seed=4217, as_of=AS_OF)
    changed = generate_scenario(35, seed=4218, as_of=AS_OF)
    assert first.fingerprint == repeated.fingerprint != changed.fingerprint
    assert first.rows == repeated.rows
    assert len(first.rows[Merchant]) == 4
    assert len([row for row in first.rows[User] if row["role"] == "customer"]) == 35
    assert len(first.rows[LoyaltyMember]) > 35
    assert first.archetypes_users == {label: 5 for label in ARCHETYPES}
    assert set(first.labels.values()) == set(ARCHETYPES)
    for model in (LoyaltyPurchase, LoyaltyVisit, LoyaltyRedemption, LoyaltyStampEntry):
        assert all(row["created_at"] <= AS_OF for row in first.rows[model])
    assert all(row["created_at"] <= AS_OF for row in first.rows[LoyaltyMember])
    assert all(row["completed_at"] <= AS_OF for row in first.rows[LoyaltyPurchase])
    assert all(row["created_at"] >= AS_OF - timedelta(days=180) for row in first.rows[LoyaltyVisit])


def test_synthetic_transactions_and_labels_are_coherent_and_separate():
    scenario = generate_scenario(100, seed=4217, as_of=AS_OF)
    visits = scenario.rows[LoyaltyVisit]
    purchases = scenario.rows[LoyaltyPurchase]
    entries = scenario.rows[LoyaltyStampEntry]
    redemptions = scenario.rows[LoyaltyRedemption]
    assert len(visits) == len(purchases)
    assert len(entries) == len(visits) + len(redemptions)
    assert len({row["idempotency_key"] for row in purchases}) == len(purchases)
    assert len({row["idempotency_key"] for row in redemptions}) == len(redemptions)
    assert all(row["status"] == "COMPLETED" for row in purchases)
    assert all(row["status"] == "REDEEMED" for row in redemptions)
    assert all(item.earned - item.spent >= 0 for item in scenario.expected.values())
    assert set(scenario.labels) == set(scenario.expected)
    assert not any("archetype" in row for rows in scenario.rows.values() for row in rows)
    assert sum(scenario.archetypes_memberships.values()) == len(scenario.rows[LoyaltyMember])
    assert Counter(row["member_id"] for row in visits) == Counter({
        member_id: item.visits for member_id, item in scenario.expected.items() if item.visits})
    assert any(scenario.labels[row["id"]] == "new"
               and (AS_OF - row["created_at"]).days > 7
               and 0 < scenario.expected[row["id"]].visits < 3
               for row in scenario.rows[LoyaltyMember])


def test_history_bounds_and_test_database_guard(monkeypatch):
    with pytest.raises(ValueError):
        generate_scenario(100, seed=1, as_of=AS_OF, history_days=181)
    with pytest.raises(ValueError):
        generate_scenario(100, seed=1, as_of=AS_OF.replace(tzinfo=None))
    monkeypatch.setenv("TEST_POSTGRES_URL", "postgresql+psycopg://u:p@remote.example/vinculo_test_001b")
    with pytest.raises(RuntimeError, match="Only 127"):
        _test_url()
    monkeypatch.setenv("TEST_POSTGRES_URL", "postgresql+psycopg://vinculo_local:p@127.0.0.1:55492/vinculo_local")
    with pytest.raises(RuntimeError, match="Only 127"):
        _test_url()
    monkeypatch.setenv("TEST_POSTGRES_URL", "postgresql+psycopg://vinculo_local:p@127.0.0.1:55492/vinculo_test_001b")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@remote.example/database")
    with pytest.raises(RuntimeError, match="SQLite in memory"):
        _test_url()
