"""Reproducible fictional loyalty histories for the isolated local test database.

Archetype labels live only in Scenario.labels; they are never input to customer_features.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from random import Random
from uuid import NAMESPACE_URL, UUID, uuid5

from app.models import (CashierAssignment, LoyaltyMember, LoyaltyProgram, LoyaltyPurchase,
                        LoyaltyRedemption, LoyaltyReward, LoyaltyStampEntry, LoyaltyVisit,
                        Merchant, MerchantBranch, User)


ARCHETYPES = ("frequent", "occasional", "deteriorating", "inactive", "new", "unactivated", "reactivated")
MERCHANTS = (
    ("cafe-aurora-lab", "Café Aurora Lab", "cafetería", 5, 4),
    ("mercado-central-lab", "Mercado Central Lab", "tienda de barrio", 10, 9),
    ("distrito-barber-lab", "Distrito Barber Lab", "barbería", 6, 24),
    ("panaderia-lab", "Panadería Lab", "panadería", 8, 6),
)
INSERT_ORDER = (User, Merchant, MerchantBranch, CashierAssignment, LoyaltyProgram,
                LoyaltyReward, LoyaltyMember, LoyaltyPurchase, LoyaltyVisit,
                LoyaltyRedemption, LoyaltyStampEntry)


@dataclass(frozen=True)
class ExpectedMember:
    merchant_id: UUID
    program_id: UUID
    visits: int
    earned: int
    spent: int
    redemptions: int
    last_visit: datetime | None


@dataclass
class Scenario:
    size: int
    seed: int
    as_of: datetime
    history_days: int
    rows: dict[type, list[dict]]
    owner_ids: dict[UUID, UUID]
    labels: dict[UUID, str]
    expected: dict[UUID, ExpectedMember]
    archetypes_users: dict[str, int]
    archetypes_memberships: dict[str, int]
    fingerprint: str


def _id(seed: int, size: int, kind: str, *parts: object) -> UUID:
    return uuid5(NAMESPACE_URL, f"vinculo-synthetic:{seed}:{size}:{kind}:" + ":".join(map(str, parts)))


def _cadenced_visits(rng: Random, joined: datetime, end: datetime, cadence_days: int) -> list[datetime]:
    dates = []
    cursor = joined + timedelta(days=max(1, cadence_days + rng.randint(-1, 1)))
    while cursor <= end:
        dates.append(cursor)
        cursor += timedelta(days=max(1, cadence_days + rng.randint(-1, 1)))
    return dates


def _visit_dates(rng: Random, archetype: str, joined: datetime,
                 as_of: datetime, base_days: int) -> list[datetime]:
    if archetype == "unactivated":
        return []
    if archetype == "new":
        return [joined + timedelta(days=1)] if rng.random() < 0.6 and joined + timedelta(days=1) <= as_of else []
    if archetype == "frequent":
        return _cadenced_visits(rng, joined, as_of, base_days)
    if archetype == "occasional":
        return _cadenced_visits(rng, joined, as_of, base_days * 2)
    if archetype == "inactive":
        return _cadenced_visits(rng, joined, as_of - timedelta(days=65), base_days)
    if archetype == "deteriorating":
        pivot = as_of - timedelta(days=90)
        early = _cadenced_visits(rng, joined, pivot, base_days)
        late = _cadenced_visits(rng, max(pivot, early[-1] if early else joined),
                                as_of, base_days * 3)
        return early + [date for date in late if not early or date > early[-1]]
    if archetype == "reactivated":
        early = _cadenced_visits(rng, joined, as_of - timedelta(days=80), base_days)
        recent = _cadenced_visits(rng, as_of - timedelta(days=16), as_of,
                                  max(2, base_days // 2))
        return early + recent
    raise ValueError("unknown archetype")


def generate_scenario(size: int, *, seed: int, as_of: datetime,
                      history_days: int = 180) -> Scenario:
    if size < 1 or not 1 <= history_days <= 180 or as_of.tzinfo is None:
        raise ValueError("size, history_days, and timezone-aware as_of are required")
    as_of = as_of.astimezone(timezone.utc)
    rng = Random(seed)
    rows: dict[type, list[dict]] = {model: [] for model in INSERT_ORDER}
    owner_ids: dict[UUID, UUID] = {}
    labels: dict[UUID, str] = {}
    expected: dict[UUID, ExpectedMember] = {}
    users_by_archetype = Counter()
    members_by_archetype = Counter()
    fingerprint = sha256()
    start = as_of - timedelta(days=history_days)
    # These records cannot authenticate; they contain no usable password hashes.
    for merchant_index, (slug, name, sector, target, _cadence) in enumerate(MERCHANTS):
        merchant_id = _id(seed, size, "merchant", merchant_index)
        owner_id = _id(seed, size, "owner", merchant_index)
        cashier_id = _id(seed, size, "cashier", merchant_index)
        program_id = _id(seed, size, "program", merchant_index)
        reward_id = _id(seed, size, "reward", merchant_index)
        owner_ids[merchant_id] = owner_id
        for user_id, role in ((owner_id, "owner"), (cashier_id, "cashier")):
            rows[User].append(dict(id=user_id, name=f"Synthetic {role} {merchant_index}",
                                   username=f"lab-{size}-{role}-{merchant_index}",
                                   password_hash="synthetic-disabled", role=role, active=True))
        rows[Merchant].append(dict(id=merchant_id, slug=slug, name=name, sector=sector,
                                   owner_user_id=owner_id, active=True, created_at=start))
        rows[MerchantBranch].append(dict(id=_id(seed, size, "branch", merchant_index),
                                         merchant_id=merchant_id, name="Sucursal principal", active=True))
        rows[CashierAssignment].append(dict(user_id=cashier_id, merchant_id=merchant_id, active=True))
        rows[LoyaltyProgram].append(dict(id=program_id, merchant_id=merchant_id,
                                         code=f"LAB-{size}-{merchant_index}", name=f"Sellos {name}",
                                         active=True, minimum_purchase=Decimal("0"),
                                         stamps_per_purchase=1, reward_stamps=target, created_at=start))
        rows[LoyaltyReward].append(dict(id=reward_id, program_id=program_id,
                                        name="Recompensa ficticia", stamps_cost=target,
                                        stock=None, active=True, created_at=start))

    archetype_order = list(ARCHETYPES[i % len(ARCHETYPES)] for i in range(size))
    rng.shuffle(archetype_order)
    event_sequence = 0
    for customer_index, archetype in enumerate(archetype_order):
        user_id = _id(seed, size, "customer", customer_index)
        rows[User].append(dict(id=user_id, name=f"Cliente sintético {customer_index:04d}",
                               username=f"lab-{size}-customer-{customer_index}",
                               password_hash="synthetic-disabled", role="customer", active=True))
        users_by_archetype[archetype] += 1
        primary = customer_index % len(MERCHANTS)
        merchants = [primary]
        for offset, chance in ((1, 0.55), (2, 0.22), (3, 0.06)):
            if rng.random() < chance:
                merchants.append((primary + offset) % len(MERCHANTS))
        for merchant_index in merchants:
            merchant_id = _id(seed, size, "merchant", merchant_index)
            program_id = _id(seed, size, "program", merchant_index)
            reward_id = _id(seed, size, "reward", merchant_index)
            cashier_id = _id(seed, size, "cashier", merchant_index)
            target = MERCHANTS[merchant_index][3]
            base_days = MERCHANTS[merchant_index][4]
            member_id = _id(seed, size, "member", customer_index, merchant_index)
            joined = (as_of - timedelta(days=rng.randint(1, min(14, history_days)))) if archetype == "new" else start
            rows[LoyaltyMember].append(dict(id=member_id, user_id=user_id, program_id=program_id,
                                            display_name=f"Cliente sintético {customer_index:04d}",
                                            active=True, created_at=joined))
            dates = [date for date in _visit_dates(rng, archetype, joined, as_of, base_days)
                     if joined <= date <= as_of]
            balance = redemptions = 0
            for moment in dates:
                event_sequence += 1
                purchase_id = _id(seed, size, "purchase", event_sequence)
                visit_id = _id(seed, size, "visit", event_sequence)
                rows[LoyaltyPurchase].append(dict(id=purchase_id, program_id=program_id,
                    reference=f"LAB-{size}-{event_sequence}", status="COMPLETED", total=Decimal("12000"),
                    cashier_id=cashier_id, member_id=member_id,
                    idempotency_key=f"lab-{seed}-{size}-purchase-{event_sequence}",
                    completed_at=moment, created_at=moment))
                rows[LoyaltyVisit].append(dict(id=visit_id, program_id=program_id, member_id=member_id,
                    purchase_id=purchase_id, cashier_id=cashier_id,
                    purchase_total=Decimal("12000"), created_at=moment))
                rows[LoyaltyStampEntry].append(dict(id=_id(seed, size, "stamp-earned", event_sequence),
                    program_id=program_id, member_id=member_id, visit_id=visit_id,
                    redemption_id=None, amount=1, reason="VISIT", created_at=moment))
                balance += 1
                if (balance >= target and moment + timedelta(minutes=1) <= as_of
                        and archetype in {"frequent", "occasional", "reactivated"} and rng.random() < 0.7):
                    redemption_id = _id(seed, size, "redemption", event_sequence)
                    redeemed_at = moment + timedelta(minutes=1)
                    rows[LoyaltyRedemption].append(dict(id=redemption_id, program_id=program_id,
                        member_id=member_id, reward_id=reward_id, cashier_id=cashier_id,
                        stamps_spent=target, idempotency_key=f"lab-{seed}-{size}-redemption-{event_sequence}",
                        status="REDEEMED", created_at=redeemed_at))
                    rows[LoyaltyStampEntry].append(dict(id=_id(seed, size, "stamp-spent", event_sequence),
                        program_id=program_id, member_id=member_id, visit_id=None,
                        redemption_id=redemption_id, amount=-target, reason="REDEMPTION", created_at=redeemed_at))
                    balance -= target
                    redemptions += 1
                fingerprint.update(f"{member_id}:{moment.isoformat()}:{balance}:{redemptions}\n".encode())
            labels[member_id] = archetype
            members_by_archetype[archetype] += 1
            expected[member_id] = ExpectedMember(merchant_id, program_id, len(dates), len(dates),
                                                  redemptions * target, redemptions,
                                                  dates[-1] if dates else None)
            fingerprint.update(f"{member_id}:{archetype}:{joined.isoformat()}:{len(dates)}\n".encode())
    return Scenario(size, seed, as_of, history_days, rows, owner_ids, labels, expected,
                    dict(users_by_archetype), dict(members_by_archetype), fingerprint.hexdigest())
