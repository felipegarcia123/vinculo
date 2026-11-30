"""Explainable, merchant-scoped customer signals; no model or monetary estimates."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy.orm import Session

from app.models import User
from app.services.customer_features import CustomerFeature, CustomerFeatureBatch, build_customer_features


@dataclass(frozen=True)
class IntelligenceRules:
    version: str = "customer-intelligence-v1"
    delay_ratio: float = 1.5
    high_inactivity_ratio: float = 3.0
    prolonged_interval_ratio: float = 2.0
    frequency_change_ratio: float = 1.5
    loyalty_visits_90_days: int = 3

    def __post_init__(self) -> None:
        if not (1 < self.delay_ratio < self.high_inactivity_ratio):
            raise ValueError("inactivity thresholds must increase above 1")
        if self.prolonged_interval_ratio <= 1 or self.frequency_change_ratio <= 1:
            raise ValueError("interval and frequency thresholds must exceed 1")
        if self.loyalty_visits_90_days < 1:
            raise ValueError("loyalty visit threshold must be positive")


def _evidence(feature: CustomerFeature, *, temporal: bool = False) -> dict[str, Any]:
    return {"lifecycle_status": feature.evidence_status,
            "temporal_status": feature.temporal_evidence_status,
            "sufficient": feature.temporal_evidence_status == "ready" if temporal else
            feature.evidence_status == "individual_baseline"}


def _signal(feature: CustomerFeature, code: str, reason: str,
            indicators: Mapping[str, float | int | str], *, temporal: bool = False) -> dict[str, Any]:
    return {"code": code, "reason": reason, "indicators": dict(indicators),
            "reference": {"source": feature.reference_source, "days": feature.reference_days},
            "evidence": _evidence(feature, temporal=temporal)}


def _opportunity(code: str, reason: str, indicators: Mapping[str, float | int]) -> dict[str, Any]:
    return {"code": code, "reason": reason, "indicators": dict(indicators), "status": "suggested"}


def explain_customer_feature(feature: CustomerFeature, rules: IntelligenceRules) -> dict[str, Any]:
    """Classify one card. Historical pauses alone never mean current deterioration."""
    lifecycle = {"new": "new", "enrolled_no_visits": "enrolled_no_visits",
                 "insufficient_history": "insufficient_history",
                 "individual_baseline": "established"}[feature.evidence_status]
    signals: list[dict[str, Any]] = []
    opportunities: list[dict[str, Any]] = []
    individual = feature.evidence_status == "individual_baseline" and feature.reference_source == "individual"
    inactivity = feature.inactivity_ratio
    reference = feature.reference_days
    frequency = feature.frequency_ratio_30_days
    frequency_ready = individual and feature.temporal_evidence_status == "ready" and frequency is not None
    frequency_drop = frequency_ready and frequency <= 1 / rules.frequency_change_ratio
    frequency_rise = frequency_ready and frequency >= rules.frequency_change_ratio
    longest_ratio = (round(feature.longest_interval_days / reference, 3)
                     if individual and reference and feature.longest_interval_days is not None else None)
    last_ratio = (round(feature.last_interval_days / reference, 3)
                  if individual and reference and feature.last_interval_days is not None else None)
    completed_slowdown = (frequency_ready and last_ratio is not None
                          and last_ratio >= rules.prolonged_interval_ratio)
    delayed = individual and inactivity is not None and rules.delay_ratio <= inactivity < rules.high_inactivity_ratio
    highly_inactive = individual and inactivity is not None and inactivity >= rules.high_inactivity_ratio

    if (frequency_ready and inactivity is not None and inactivity < rules.delay_ratio
            and not (frequency_drop or frequency_rise or completed_slowdown)):
        signals.append(_signal(feature, "usual_pace", "La visita reciente mantiene el ritmo observado.",
                               {"inactivity_ratio": inactivity, "recency_days": feature.recency_days}))
    if delayed:
        signals.append(_signal(feature, "visit_delay", "La visita actual tarda más que el intervalo habitual.",
                               {"inactivity_ratio": inactivity, "recency_days": feature.recency_days}))
    if highly_inactive:
        signals.append(_signal(feature, "high_inactivity", "La ausencia actual supera ampliamente el intervalo habitual.",
                               {"inactivity_ratio": inactivity, "recency_days": feature.recency_days}))
    if longest_ratio is not None and longest_ratio >= rules.prolonged_interval_ratio:
        signals.append(_signal(feature, "historical_long_gap",
                               "Hubo una pausa prolongada en el historial; por sí sola no indica deterioro actual.",
                               {"longest_interval_days": feature.longest_interval_days,
                                "longest_interval_ratio": longest_ratio}))
    if frequency_drop or frequency_rise or completed_slowdown:
        direction = ("decrease" if frequency_drop else "increase" if frequency_rise else
                     "longer_completed_interval")
        signals.append(_signal(feature, "possible_frequency_change",
                               "Las ventanas recientes o el último intervalo completado sugieren un cambio de ritmo.",
                               {"frequency_ratio_30_days": frequency, "direction": direction,
                                "last_interval_ratio": last_ratio,
                                "visits_0_30_days": feature.visits_0_30_days,
                                "visits_30_60_days": feature.visits_30_60_days,
                                "visits_60_90_days": feature.visits_60_90_days}, temporal=True))
    if (frequency_rise and inactivity is not None and inactivity < rules.delay_ratio
            and longest_ratio is not None and longest_ratio >= rules.prolonged_interval_ratio
            and feature.visits_30_60_days == 0 and feature.visits_0_30_days > 0):
        signals.append(_signal(feature, "possible_reactivation",
                               "Tras un periodo sin visitas, volvió con mayor frecuencia reciente.",
                               {"longest_interval_ratio": longest_ratio,
                                "visits_30_60_days": feature.visits_30_60_days,
                                "visits_0_30_days": feature.visits_0_30_days,
                                "inactivity_ratio": inactivity,
                                "frequency_ratio_30_days": frequency}, temporal=True))

    if feature.visits_total == 0:
        opportunities.append(_opportunity("first_visit_activation", "Aún no registra una primera visita.",
                                          {"membership_age_days": feature.membership_age_days}))
    if feature.reward_stamps > 0 and feature.balance >= feature.reward_stamps:
        opportunities.append(_opportunity("reward_available", "Tiene sellos suficientes para una recompensa.",
                                          {"balance": feature.balance, "reward_stamps": feature.reward_stamps}))
    elif feature.stamps_to_reward == 1:
        opportunities.append(_opportunity("one_stamp_to_reward", "Le falta un sello para la recompensa.",
                                          {"balance": feature.balance, "stamps_to_reward": 1}))
    if delayed or highly_inactive:
        opportunities.append(_opportunity("customer_recovery", "Conviene evaluar una invitación de retorno.",
                                          {"inactivity_ratio": inactivity}))
    if (feature.visits_90_days >= rules.loyalty_visits_90_days
            and any(signal["code"] == "usual_pace" for signal in signals)):
        opportunities.append(_opportunity("loyalty", "Mantiene actividad reciente con historial suficiente.",
                                          {"visits_90_days": feature.visits_90_days}))
    return {"merchant_id": str(feature.merchant_id), "program_id": str(feature.program_id),
            "member_id": str(feature.member_id), "lifecycle": lifecycle,
            "evidence": _evidence(feature), "signals": signals, "opportunities": opportunities}


def evaluate_customer_features(batch: CustomerFeatureBatch,
                               rules: IntelligenceRules | None = None) -> dict[str, Any]:
    """Produce a JSON-ready contract from one already-scoped feature batch; no SQL here."""
    active_rules = rules or IntelligenceRules()
    if any(feature.merchant_id != batch.merchant_id for feature in batch.features):
        raise ValueError("feature batch contains another merchant")
    cards = [explain_customer_feature(feature, active_rules) for feature in batch.features]
    program_counts: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "members": 0, "lifecycle": Counter(), "signals": Counter(), "opportunities": Counter()})
    merchant_counts = {"members": 0, "lifecycle": Counter(), "signals": Counter(), "opportunities": Counter()}
    for card in cards:
        for aggregate in (merchant_counts, program_counts[card["program_id"]]):
            aggregate["members"] += 1
            aggregate["lifecycle"][card["lifecycle"]] += 1
            aggregate["signals"].update(signal["code"] for signal in card["signals"])
            aggregate["opportunities"].update(opportunity["code"] for opportunity in card["opportunities"])
    return {"merchant_id": str(batch.merchant_id), "as_of": batch.as_of.isoformat(),
            "rules_version": active_rules.version, "features_version": batch.rules_version,
            "thresholds": {"delay_ratio": active_rules.delay_ratio,
                           "high_inactivity_ratio": active_rules.high_inactivity_ratio,
                           "prolonged_interval_ratio": active_rules.prolonged_interval_ratio,
                           "frequency_change_ratio": active_rules.frequency_change_ratio},
            "merchant": merchant_counts,
            "programs": [{"program_id": program_id, **counts}
                         for program_id, counts in sorted(program_counts.items())],
            "cards": cards}


def build_customer_intelligence(db: Session, owner: User, *, as_of: datetime | None = None,
                                rules: IntelligenceRules | None = None,
                                sector_thresholds: Mapping[str, int] | None = None) -> dict[str, Any]:
    return evaluate_customer_features(build_customer_features(
        db, owner, as_of=as_of, sector_thresholds=sector_thresholds), rules)
