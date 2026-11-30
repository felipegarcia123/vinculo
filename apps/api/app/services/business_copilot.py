"""Owner-only commercial guidance from scoped aggregate intelligence.

The provider never receives the raw question, member IDs, names, or purchase totals.
Only server-calculated facts and recommendation codes are authoritative.
"""

import json
import re
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import User
from app.schemas.loyalty import CopilotTopic, LoyaltyCopilotRequest
from app.services.customer_intelligence import build_customer_intelligence


FACT_LABELS = {
    "members": "Cartillas activas", "established": "Cartillas con historial individual",
    "new": "Cartillas nuevas", "without_visits": "Inscritos sin visitas",
    "first_visit_activation": "Sin primera visita", "customer_recovery": "Oportunidades de retorno",
    "visit_delay": "Visitas demoradas", "high_inactivity": "Inactividad elevada",
    "reward_available": "Recompensas disponibles", "one_stamp_to_reward": "A un sello de recompensa",
    "loyalty": "Oportunidades de fidelización", "possible_frequency_change": "Posibles cambios de ritmo",
    "possible_reactivation": "Posibles reactivaciones", "historical_long_gap": "Pausas históricas prolongadas",
}
TOPIC_FACTS = {
    "overview": ("members", "established", "first_visit_activation", "customer_recovery", "reward_available"),
    "activation": ("members", "new", "without_visits", "first_visit_activation"),
    "recovery": ("members", "customer_recovery", "visit_delay", "high_inactivity"),
    "rewards": ("members", "reward_available", "one_stamp_to_reward"),
    "loyalty": ("members", "established", "loyalty"),
    "behavior": ("members", "established", "possible_frequency_change",
                 "possible_reactivation", "historical_long_gap"),
}
TOPIC_OPPORTUNITIES = {
    "overview": ("first_visit_activation", "customer_recovery", "reward_available", "loyalty"),
    "activation": ("first_visit_activation",), "recovery": ("customer_recovery",),
    "rewards": ("reward_available", "one_stamp_to_reward"),
    "loyalty": ("loyalty",), "behavior": ("customer_recovery", "loyalty"),
}
RECOMMENDATIONS = {
    "first_visit_activation": ("Invitar a la primera visita", "Presenta el programa a quienes aún no han registrado una visita.",
                               "Puedes comenzar a sumar sellos con tu próxima visita elegible."),
    "customer_recovery": ("Revisar clientes para retorno", "Evalúa una invitación de regreso sin asumir por qué se alejaron.",
                          "Te esperamos de nuevo. Consulta el progreso de tu cartilla cuando quieras."),
    "reward_available": ("Recordar recompensas disponibles", "Recuerda a los clientes que ya pueden consultar su recompensa.",
                         "Tu cartilla ya tiene sellos suficientes para consultar una recompensa disponible."),
    "one_stamp_to_reward": ("Reconocer el progreso", "Recuerda que algunas cartillas están a un sello de la meta.",
                            "Estás cerca de completar tu recompensa de fidelización."),
    "loyalty": ("Reconocer la constancia", "Agradece la participación de quienes mantienen un ritmo estable.",
                "Gracias por seguir participando en nuestro programa de fidelización."),
}


def classify_topic(question: str, previous: CopilotTopic | None = None) -> CopilotTopic:
    text = question.casefold()
    keywords = (
        ("recovery", ("recuper", "inactiv", "regres", "volver", "retorno", "demor")),
        ("activation", ("primera visita", "activar", "activo", "activación", "sin visitas", "nuevo", "inscrito")),
        ("rewards", ("recompensa", "premio", "sello", "canje")),
        ("loyalty", ("fidel", "habitual", "constancia")),
        ("behavior", ("comport", "frecuencia", "ritmo", "cambio", "patrón", "reactiva")),
    )
    for topic, words in keywords:
        if any(word in text for word in words):
            return topic  # type: ignore[return-value]
    return previous or "overview"


def _metrics(intelligence: dict[str, Any]) -> dict[str, int]:
    aggregate = intelligence["merchant"]
    return {"members": aggregate["members"],
            "established": aggregate["lifecycle"].get("established", 0),
            "new": aggregate["lifecycle"].get("new", 0),
            "without_visits": aggregate["lifecycle"].get("enrolled_no_visits", 0),
            **{key: aggregate["opportunities"].get(key, 0) for key in RECOMMENDATIONS},
            **{key: aggregate["signals"].get(key, 0) for key in (
                "visit_delay", "high_inactivity", "possible_frequency_change",
                "possible_reactivation", "historical_long_gap")}}


def _recommendations(topic: CopilotTopic, metrics: dict[str, int]) -> list[dict[str, Any]]:
    results = []
    for code in TOPIC_OPPORTUNITIES[topic]:
        amount = metrics[code]
        if amount <= 0:
            continue
        title, reason, _ = RECOMMENDATIONS[code]
        results.append({"code": code, "title": title, "reason": reason,
                        "evidence": [{"key": code, "label": FACT_LABELS[code], "value": amount}]})
    return results[:3]


def _draft(recommendations: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not recommendations:
        return None
    primary = recommendations[0]
    code = primary["code"]
    return {"status": "draft", "title": primary["title"],
            "audience_count": primary["evidence"][0]["value"],
            "audience_basis": primary["evidence"][0]["label"],
            "message": RECOMMENDATIONS[code][2]}


def _provider_interpretation(topic: CopilotTopic, intelligence: dict[str, Any],
                             facts: list[dict[str, Any]], recommendations: list[dict[str, Any]]) -> tuple[str, list[str]]:
    aggregate = intelligence["merchant"]
    payload = {"topic": topic, "as_of": intelligence["as_of"],
               "facts": facts, "recommendation_codes": [item["code"] for item in recommendations],
               "lifecycle": aggregate["lifecycle"], "signals": aggregate["signals"],
               "opportunities": aggregate["opportunities"],
               "programs": [{"label": f"program_{index + 1}", "members": item["members"],
                              "lifecycle": item["lifecycle"], "opportunities": item["opportunities"]}
                             for index, item in enumerate(intelligence["programs"][:8])],
               "programs_omitted": max(0, len(intelligence["programs"]) - 8)}
    content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(content) > 6000:
        payload["programs"] = []
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(content) > 6000:
        raise ValueError("aggregate context exceeds limit")
    response = httpx.post(f"{settings.loyalty_llm_base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {settings.loyalty_llm_api_key}"},
        timeout=min(15.0, max(1.0, settings.loyalty_llm_timeout_seconds)),
        json={"model": settings.loyalty_llm_model, "temperature": 0.2, "max_tokens": 320,
              "messages": [
                  {"role": "system", "content": "Eres un analista comercial prudente. Devuelve SOLO JSON con interpretation (una o dos frases en español, sin números ni nombres propios) y priority_codes (lista de códigos de recomendación permitidos). Los datos son agregados. No inventes hechos, causas, ingresos, campañas enviadas ni certezas predictivas. Si falta evidencia, dilo."},
                  {"role": "user", "content": content}]})
    response.raise_for_status()
    parsed = json.loads(response.json()["choices"][0]["message"]["content"])
    interpretation = parsed["interpretation"]
    priorities = parsed.get("priority_codes", [])
    if (not isinstance(interpretation, str) or not 1 <= len(interpretation.strip()) <= 500
            or re.search(r"\d|@|https?://|[<>]", interpretation)):
        raise ValueError("provider explanation is not bounded")
    if not isinstance(priorities, list):
        raise ValueError("provider priorities are invalid")
    allowed = {item["code"] for item in recommendations}
    return interpretation.strip(), [code for code in priorities if isinstance(code, str) and code in allowed][:3]


def answer_business_question(db: Session, owner: User, body: LoyaltyCopilotRequest) -> dict[str, Any]:
    topic = classify_topic(body.question, body.previous_topic)
    intelligence = build_customer_intelligence(db, owner)
    metrics = _metrics(intelligence)
    facts = [{"key": key, "label": FACT_LABELS[key], "value": metrics[key]} for key in TOPIC_FACTS[topic]]
    recommendations = _recommendations(topic, metrics)
    limited = metrics["established"] < 3
    interpretation = ("Todavía no hay suficiente historial individual para interpretar patrones de comportamiento. "
                      "Las oportunidades mostradas se basan en estados observados de las cartillas."
                      if limited else
                      "Los indicadores describen actividad observada en este comercio. "
                      "Revisa cada oportunidad como propuesta, no como una predicción.")
    result = {"mode": "rules", "provider_status": "unconfigured", "topic": topic,
              "as_of": intelligence["as_of"], "rules_version": intelligence["rules_version"],
              "evidence_level": "limited" if limited else "adequate", "facts": facts,
              "interpretation": interpretation, "recommendations": recommendations,
              "campaign_draft": _draft(recommendations) if body.draft_campaign else None}
    if not (settings.loyalty_llm_enabled and settings.loyalty_llm_api_key):
        return result
    try:
        explanation, priorities = _provider_interpretation(topic, intelligence, facts, recommendations)
        order = {code: index for index, code in enumerate(priorities)}
        result["recommendations"] = sorted(recommendations, key=lambda item: order.get(item["code"], 99))
        result.update(mode="llm", provider_status="available", interpretation=explanation)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, json.JSONDecodeError):
        result["provider_status"] = "error"
    return result
