"""Deterministic loyalty features scoped to the authenticated owner's commerce.

Purchase totals are deliberately absent: demo purchases are not revenue.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Literal, Mapping
from uuid import UUID

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models import LoyaltyMember, LoyaltyProgram, LoyaltyRedemption, LoyaltyStampEntry, LoyaltyVisit, User
from app.services.merchant_context import owner_merchant


RULES_VERSION = "customer-features-v1"
NEW_MEMBER_DAYS = 7
MIN_VISIT_DAYS = 3
MIN_MERCHANT_BASELINES = 3
EvidenceStatus = Literal["new", "enrolled_no_visits", "insufficient_history", "individual_baseline"]
ReferenceSource = Literal["individual", "merchant", "sector", "none"]


@dataclass(frozen=True)
class CustomerFeature:
    merchant_id: UUID
    program_id: UUID
    member_id: UUID
    display_name: str
    as_of: datetime
    rules_version: str
    joined_at: datetime
    membership_age_days: int
    evidence_status: EvidenceStatus
    visits_total: int
    visits_30_days: int
    visits_90_days: int
    frequency_per_30_days: float
    last_visit: datetime | None
    recency_days: int | None
    median_interval_days: float | None
    stamps_earned: int
    stamps_spent: int
    balance: int
    redemption_count: int
    reward_stamps: int
    stamps_to_reward: int
    reward_progress_percent: int
    reference_source: ReferenceSource
    reference_days: float | None


@dataclass(frozen=True)
class CustomerFeatureBatch:
    merchant_id: UUID
    as_of: datetime
    rules_version: str
    merchant_median_interval_days: float | None
    merchant_reference_members: int
    features: tuple[CustomerFeature, ...]


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def build_customer_features(
    db: Session, owner: User, *, as_of: datetime | None = None,
    sector_thresholds: Mapping[str, int] | None = None, new_member_days: int = NEW_MEMBER_DAYS,
) -> CustomerFeatureBatch:
    """Read one commerce's active members with bounded query count, not one query per member.

    Sector thresholds are optional inputs. No default sector cadence is inferred from demo data.
    """
    merchant = owner_merchant(db, owner)
    if as_of is not None and as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    if new_member_days < 0:
        raise ValueError("new_member_days must be nonnegative")
    moment = _utc(as_of or datetime.now(timezone.utc))
    scope = (select(LoyaltyMember.id.label("member_id"), LoyaltyMember.program_id.label("program_id"))
             .join(LoyaltyProgram, LoyaltyProgram.id == LoyaltyMember.program_id)
             .where(LoyaltyProgram.merchant_id == merchant.id, LoyaltyProgram.active.is_(True),
                    LoyaltyMember.active.is_(True), LoyaltyMember.created_at <= moment).subquery())
    members = db.execute(select(LoyaltyMember, LoyaltyProgram.reward_stamps)
                         .join(scope, and_(scope.c.member_id == LoyaltyMember.id,
                                           scope.c.program_id == LoyaltyMember.program_id))
                         .join(LoyaltyProgram, LoyaltyProgram.id == LoyaltyMember.program_id)
                         .order_by(LoyaltyMember.id)).all()

    visit_rows = db.execute(select(LoyaltyVisit.member_id, LoyaltyVisit.program_id, LoyaltyVisit.created_at)
                            .join(scope, and_(scope.c.member_id == LoyaltyVisit.member_id,
                                              scope.c.program_id == LoyaltyVisit.program_id))
                            .where(LoyaltyVisit.created_at <= moment)
                            .order_by(LoyaltyVisit.member_id, LoyaltyVisit.created_at)).all()
    visits: dict[tuple[UUID, UUID], list[datetime]] = {}
    for member_id, program_id, created_at in visit_rows:
        visits.setdefault((member_id, program_id), []).append(_utc(created_at))

    stamp_rows = db.execute(select(
        LoyaltyStampEntry.member_id, LoyaltyStampEntry.program_id,
        func.coalesce(func.sum(case((LoyaltyStampEntry.amount > 0, LoyaltyStampEntry.amount), else_=0)), 0),
        func.coalesce(func.sum(case((LoyaltyStampEntry.amount < 0, -LoyaltyStampEntry.amount), else_=0)), 0),
    ).join(scope, and_(scope.c.member_id == LoyaltyStampEntry.member_id,
                       scope.c.program_id == LoyaltyStampEntry.program_id))
     .where(LoyaltyStampEntry.created_at <= moment)
     .group_by(LoyaltyStampEntry.member_id, LoyaltyStampEntry.program_id)).all()
    stamps = {(member_id, program_id): (int(earned), int(spent))
              for member_id, program_id, earned, spent in stamp_rows}

    redemption_rows = db.execute(select(LoyaltyRedemption.member_id, LoyaltyRedemption.program_id, func.count())
                                 .join(scope, and_(scope.c.member_id == LoyaltyRedemption.member_id,
                                                   scope.c.program_id == LoyaltyRedemption.program_id))
                                 .where(LoyaltyRedemption.created_at <= moment,
                                        LoyaltyRedemption.status == "REDEEMED")
                                 .group_by(LoyaltyRedemption.member_id, LoyaltyRedemption.program_id)).all()
    redemptions = {(member_id, program_id): int(count)
                   for member_id, program_id, count in redemption_rows}

    features = []
    for member, reward_stamps in members:
        key = (member.id, member.program_id)
        dates = visits.get(key, [])
        visit_days = sorted({date.date() for date in dates})
        interval = (float(median((b - a).days for a, b in zip(visit_days, visit_days[1:])))
                    if len(visit_days) >= MIN_VISIT_DAYS else None)
        age = max(0, (moment - _utc(member.created_at)).days)
        status: EvidenceStatus = ("individual_baseline" if interval is not None else
                                  "new" if age <= new_member_days else
                                  "enrolled_no_visits" if not dates else "insufficient_history")
        earned, spent = stamps.get(key, (0, 0))
        balance = earned - spent
        target = int(reward_stamps)
        features.append(CustomerFeature(
            merchant_id=merchant.id, program_id=member.program_id, member_id=member.id,
            display_name=member.display_name, as_of=moment, rules_version=RULES_VERSION,
            joined_at=_utc(member.created_at), membership_age_days=age, evidence_status=status,
            visits_total=len(dates), visits_30_days=sum(date >= moment - timedelta(days=30) for date in dates),
            visits_90_days=sum(date >= moment - timedelta(days=90) for date in dates),
            frequency_per_30_days=round(sum(date >= moment - timedelta(days=90) for date in dates) / 3, 2),
            last_visit=dates[-1] if dates else None,
            recency_days=max(0, (moment - dates[-1]).days) if dates else None,
            median_interval_days=interval, stamps_earned=earned, stamps_spent=spent, balance=balance,
            redemption_count=redemptions.get(key, 0), reward_stamps=target,
            stamps_to_reward=max(0, target - balance),
            reward_progress_percent=min(100, max(0, balance * 100 // target)),
            reference_source="none", reference_days=None,
        ))

    baselines = [item.median_interval_days for item in features if item.median_interval_days is not None]
    merchant_interval = float(median(baselines)) if len(baselines) >= MIN_MERCHANT_BASELINES else None
    sector_days = (sector_thresholds or {}).get(merchant.sector)
    if sector_days is not None and sector_days <= 0:
        raise ValueError("sector thresholds must be positive")
    scoped = tuple(replace(item, reference_source=(
        "individual" if item.median_interval_days is not None else
        "merchant" if merchant_interval is not None else
        "sector" if sector_days is not None else "none"),
        reference_days=(item.median_interval_days if item.median_interval_days is not None else
                        merchant_interval if merchant_interval is not None else
                        float(sector_days) if sector_days is not None else None)) for item in features)
    return CustomerFeatureBatch(merchant.id, moment, RULES_VERSION, merchant_interval, len(baselines), scoped)
