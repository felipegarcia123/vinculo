"""Run the fictional customer lab only against the existing local PostgreSQL test DB."""

import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import perf_counter
from uuid import UUID

from sqlalchemy import create_engine, event, func, insert, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.db import Base
from app.models import (LoyaltyMember, LoyaltyPurchase, LoyaltyRedemption, LoyaltyStampEntry,
                        LoyaltyVisit, User)
from app.services.customer_features import build_customer_features
from app.services.customer_intelligence import evaluate_customer_features
from app.services.synthetic_customer_lab import INSERT_ORDER, generate_scenario


def _test_url():
    raw = os.environ.get("TEST_POSTGRES_URL")
    if not raw:
        raise RuntimeError("TEST_POSTGRES_URL is required")
    try:
        url = make_url(raw)
    except Exception:
        raise RuntimeError("Invalid local test URL") from None
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port != 55492 or url.username != "vinculo_local"
            or url.database != "vinculo_test_001b"):
        raise RuntimeError("Only 127.0.0.1:55492/vinculo_test_001b is permitted")
    fallback = os.environ.get("DATABASE_URL")
    if fallback and fallback != "sqlite:///:memory:":
        raise RuntimeError("DATABASE_URL must be absent or SQLite in memory")
    return url


def _insert_rows(db: Session, model, rows: list[dict]) -> None:
    for offset in range(0, len(rows), 1000):
        db.execute(insert(model), rows[offset:offset + 1000])


def _write_csv(directory: Path, size: int, features, labels: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    feature_path = directory / f"customer_features_{size}.csv"
    label_path = directory / f"customer_archetypes_{size}.csv"
    columns = ("merchant_id", "program_id", "member_id", "as_of", "rules_version",
               "evidence_status", "membership_age_days", "recency_days", "visits_total",
               "visits_30_days", "visits_90_days", "frequency_per_30_days",
               "median_interval_days", "stamps_earned", "stamps_spent", "balance",
               "redemption_count", "reward_stamps", "stamps_to_reward", "reward_progress_percent",
               "reference_source", "reference_days", "joined_at", "last_visit",
               "visits_0_30_days", "visits_30_60_days", "visits_60_90_days",
               "frequency_change_30_days", "frequency_ratio_30_days", "inactivity_ratio",
               "longest_interval_days", "last_interval_days", "distinct_visit_days",
               "temporal_evidence_status")
    with feature_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for item in sorted(features, key=lambda feature: (str(feature.merchant_id), str(feature.member_id))):
            writer.writerow({name: getattr(item, name) for name in columns})
    with label_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(("member_id", "archetype"))
        for member_id, archetype in sorted(labels.items(), key=lambda pair: str(pair[0])):
            writer.writerow((member_id, archetype))


def _evaluate(db: Session, scenario, csv_dir: Path | None, assess_intelligence: bool = False) -> dict:
    actual_counts = {
        "users": int(db.scalar(select(func.count()).select_from(User).where(User.role == "customer"))),
        "memberships": int(db.scalar(select(func.count()).select_from(LoyaltyMember))),
        "purchases": int(db.scalar(select(func.count()).select_from(LoyaltyPurchase))),
        "visits": int(db.scalar(select(func.count()).select_from(LoyaltyVisit))),
        "stamp_entries": int(db.scalar(select(func.count()).select_from(LoyaltyStampEntry))),
        "redemptions": int(db.scalar(select(func.count()).select_from(LoyaltyRedemption))),
    }
    expected_counts = {
        "users": scenario.size,
        "memberships": len(scenario.rows[LoyaltyMember]),
        "purchases": len(scenario.rows[LoyaltyPurchase]),
        "visits": len(scenario.rows[LoyaltyVisit]),
        "stamp_entries": len(scenario.rows[LoyaltyStampEntry]),
        "redemptions": len(scenario.rows[LoyaltyRedemption]),
    }
    assert actual_counts == expected_counts
    assert actual_counts["purchases"] == actual_counts["visits"]
    assert actual_counts["stamp_entries"] == actual_counts["visits"] + actual_counts["redemptions"]
    by_merchant = {}
    all_features = []
    evidence = Counter()
    temporal_evidence = Counter()
    intelligence_cards = []
    for merchant_id, owner_id in scenario.owner_ids.items():
        owner = db.get(User, owner_id)
        statements = []
        def count_select(_connection, _cursor, sql, _parameters, _context, _executemany):
            if sql.lstrip().upper().startswith("SELECT"):
                statements.append(sql)
        event.listen(db.bind, "before_cursor_execute", count_select)
        try:
            started = perf_counter()
            batch = build_customer_features(db, owner, as_of=scenario.as_of)
            elapsed = perf_counter() - started
        finally:
            event.remove(db.bind, "before_cursor_execute", count_select)
        assert batch.merchant_id == merchant_id
        assert len(statements) <= 5
        for item in batch.features:
            truth = scenario.expected[item.member_id]
            assert item.merchant_id == truth.merchant_id == merchant_id
            assert item.program_id == truth.program_id
            assert (item.visits_total, item.stamps_earned, item.stamps_spent,
                    item.redemption_count) == (truth.visits, truth.earned, truth.spent, truth.redemptions)
            assert item.balance == truth.earned - truth.spent >= 0
            assert item.last_visit == truth.last_visit
            assert item.last_visit is None or item.last_visit <= scenario.as_of
            assert item.as_of == scenario.as_of and not hasattr(item, "archetype")
            assert item.visits_30_days == item.visits_0_30_days
            assert item.visits_90_days == (item.visits_0_30_days + item.visits_30_60_days
                                           + item.visits_60_90_days)
            assert item.last_interval_days is None or item.longest_interval_days >= item.last_interval_days
            assert item.frequency_ratio_30_days is None or item.frequency_ratio_30_days >= 0
            evidence[item.evidence_status] += 1
            temporal_evidence[item.temporal_evidence_status] += 1
        all_features.extend(batch.features)
        if assess_intelligence:
            intelligence_cards.extend(evaluate_customer_features(batch)["cards"])
        by_merchant[str(merchant_id)] = {"memberships": len(batch.features),
                                        "feature_seconds": round(elapsed, 4),
                                        "select_queries": len(statements)}
    assert len(all_features) == len(scenario.expected)
    assert {item.member_id for item in all_features} == set(scenario.labels)
    if csv_dir is not None:
        _write_csv(csv_dir, scenario.size, all_features, scenario.labels)
    intelligence = None
    if assess_intelligence:
        assert len(intelligence_cards) == len(all_features)
        by_archetype = {}
        for archetype in sorted(set(scenario.labels.values())):
            subset = [card for card in intelligence_cards
                      if scenario.labels[UUID(card["member_id"])] == archetype]
            by_archetype[archetype] = {
                "memberships": len(subset),
                "signals": dict(Counter(signal["code"] for card in subset for signal in card["signals"])),
                "opportunities": dict(Counter(opportunity["code"] for card in subset
                                              for opportunity in card["opportunities"]))}
        intelligence = {
            "rules_version": "customer-intelligence-v1",
            "cards_with_signals": sum(bool(card["signals"]) for card in intelligence_cards),
            "cards_with_opportunities": sum(bool(card["opportunities"]) for card in intelligence_cards),
            "cards_with_multiple_opportunities": sum(len(card["opportunities"]) > 1 for card in intelligence_cards),
            "lifecycle": dict(Counter(card["lifecycle"] for card in intelligence_cards)),
            "signals": dict(Counter(signal["code"] for card in intelligence_cards for signal in card["signals"])),
            "opportunities": dict(Counter(opportunity["code"] for card in intelligence_cards
                                          for opportunity in card["opportunities"])),
            "by_archetype": by_archetype,
        }
    return {**actual_counts, "archetypes_users": scenario.archetypes_users,
            "archetypes_memberships": scenario.archetypes_memberships,
            "evidence_statuses": dict(evidence),
            "temporal_evidence_statuses": dict(temporal_evidence), "by_merchant": by_merchant,
            **({"intelligence": intelligence} if assess_intelligence else {})}


def main() -> None:
    parser = argparse.ArgumentParser(description="Isolated fictional customer lab")
    parser.add_argument("--sizes", nargs="+", type=int, choices=(100, 500, 1000), default=(100, 500, 1000))
    parser.add_argument("--seed", type=int, default=4217)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--history-days", type=int, default=180)
    parser.add_argument("--csv-dir", type=Path)
    parser.add_argument("--assess-intelligence", action="store_true")
    args = parser.parse_args()
    as_of = datetime.fromisoformat(args.as_of)
    url = _test_url()
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            identity = connection.execute(text("SELECT current_database(), current_user")).one()
            if identity != ("vinculo_test_001b", "vinculo_local"):
                raise RuntimeError("Local database identity mismatch")
        if inspect(engine).get_table_names(schema="public"):
            raise RuntimeError("Test database is not empty; no existing tables will be dropped")
        for size in args.sizes:
            created = False
            try:
                started = perf_counter()
                scenario = generate_scenario(size, seed=args.seed, as_of=as_of,
                                             history_days=args.history_days)
                generated_seconds = perf_counter() - started
                repeated = generate_scenario(size, seed=args.seed, as_of=as_of,
                                             history_days=args.history_days)
                assert scenario.fingerprint == repeated.fingerprint
                assert {model: len(rows) for model, rows in scenario.rows.items()} == {
                    model: len(rows) for model, rows in repeated.rows.items()}
                del repeated
                created = True
                Base.metadata.create_all(engine)
                with Session(engine) as db:
                    started = perf_counter()
                    for model in INSERT_ORDER:
                        _insert_rows(db, model, scenario.rows[model])
                    db.commit()
                    inserted_seconds = perf_counter() - started
                    result = _evaluate(db, scenario, args.csv_dir, args.assess_intelligence)
                print(json.dumps({"size": size, "seed": args.seed, "as_of": as_of.isoformat(),
                                  "history_days": args.history_days, "generation_seconds": round(generated_seconds, 4),
                                  "insertion_seconds": round(inserted_seconds, 4),
                                  "fingerprint": scenario.fingerprint, "reproducible": True,
                                  "coherence": True, "isolation": True, **result}, ensure_ascii=False))
            finally:
                if created:
                    Base.metadata.drop_all(engine)
            if inspect(engine).get_table_names(schema="public"):
                raise RuntimeError("Test database cleanup failed")
        print("LOCAL_TEST_DB_EMPTY=PASS")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
