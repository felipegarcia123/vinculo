"""Grounded copilot behavior with a simulated provider and isolated commerce data."""

import json
from decimal import Decimal

import httpx
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.models import LoyaltyMember, LoyaltyProgram, Merchant, User
from app.schemas.loyalty import LoyaltyCopilotRequest
from app.services.business_copilot import answer_business_question, classify_topic
from conftest import csrf_headers, login


def test_topic_extraction_and_follow_up_do_not_need_raw_history():
    assert classify_topic("¿Qué hago con clientes inactivos?") == "recovery"
    assert classify_topic("¿Y qué recomiendas?", "rewards") == "rewards"
    assert classify_topic("Dame una lectura general") == "overview"


def test_small_commerce_is_honest_about_limited_evidence(auth_context, monkeypatch):
    db, users, _, _, _ = auth_context
    monkeypatch.setattr(settings, "loyalty_llm_enabled", False)
    reply = answer_business_question(db, users["owner"], LoyaltyCopilotRequest(
        question="¿Cómo activo a mis clientes?", draft_campaign=True))
    assert reply["mode"] == "rules" and reply["provider_status"] == "unconfigured"
    assert reply["topic"] == "activation" and reply["evidence_level"] == "limited"
    assert {item["key"]: item["value"] for item in reply["facts"]}["members"] == 2
    assert reply["recommendations"][0]["evidence"][0]["value"] == 2
    assert reply["campaign_draft"]["audience_count"] == 2
    assert reply["campaign_draft"]["status"] == "draft"


def test_provider_receives_only_bounded_aggregates_and_codes(auth_context, monkeypatch):
    db, users, members, _, _ = auth_context
    monkeypatch.setattr(settings, "loyalty_llm_enabled", True)
    monkeypatch.setattr(settings, "loyalty_llm_api_key", "fictional-provider-key")
    captured = {}

    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "interpretation": "Aún falta historial para interpretar patrones; conviene comenzar por la primera visita.",
                "priority_codes": ["first_visit_activation", "unapproved_action"]})}}]}

    def fake_post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr(httpx, "post", fake_post)
    reply = answer_business_question(db, users["owner"], LoyaltyCopilotRequest(
        question="¿Cómo activar a Ana Pérez? ana@example.com clave privada 123456", draft_campaign=True))
    assert reply["mode"] == "llm" and reply["provider_status"] == "available"
    assert [item["code"] for item in reply["recommendations"]] == ["first_visit_activation"]
    sent = json.dumps(captured["json"], ensure_ascii=False)
    assert "Ana Pérez" not in sent and "ana@example.com" not in sent and "123456" not in sent
    assert members[0].display_name not in sent and str(members[0].id) not in sent
    assert captured["json"]["max_tokens"] == 320
    assert captured["timeout"] <= 15


def test_provider_failure_and_unsupported_claim_fall_back_to_rules(auth_context, monkeypatch):
    db, users, _, _, _ = auth_context
    monkeypatch.setattr(settings, "loyalty_llm_enabled", True)
    monkeypatch.setattr(settings, "loyalty_llm_api_key", "fictional-provider-key")
    def timeout(*_args, **_kwargs):
        raise httpx.TimeoutException("simulated timeout")
    monkeypatch.setattr(httpx, "post", timeout)
    reply = answer_business_question(db, users["owner"], LoyaltyCopilotRequest(question="¿Qué oportunidades hay?"))
    assert reply["mode"] == "rules" and reply["provider_status"] == "error"
    assert reply["facts"] and "historial" in reply["interpretation"]

    class InvalidResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"choices": [{"message": {"content": '{"interpretation":"Ingresos crecerán 50%","priority_codes":[]}'}}]}
    monkeypatch.setattr(httpx, "post", lambda *_args, **_kwargs: InvalidResponse())
    assert answer_business_question(db, users["owner"], LoyaltyCopilotRequest(
        question="¿Qué oportunidades hay?"))["mode"] == "rules"


def test_copilot_is_owner_only_and_requires_csrf(auth_context, monkeypatch):
    monkeypatch.setattr(settings, "loyalty_llm_enabled", False)
    with TestClient(app) as client:
        path = "/api/v1/loyalty/intelligence/copilot"
        assert client.post(path, json={"question": "¿Qué ocurre con mis clientes?"}).status_code == 401
        assert login(client, "customer-test").status_code == 200
        assert client.post(path, json={"question": "¿Qué ocurre con mis clientes?"},
                           headers=csrf_headers(client)).status_code == 403
        assert login(client, "owner-test").status_code == 200
        assert client.post(path, json={"question": "¿Qué ocurre con mis clientes?"}).status_code == 403
        result = client.post(path, json={"question": "¿Qué ocurre con mis clientes?"},
                             headers=csrf_headers(client))
        assert result.status_code == 200
        assert result.json()["facts"]
        assert client.post(path, json={"question": "x"}, headers=csrf_headers(client)).status_code == 422


def test_copilot_uses_authenticated_owner_scope(auth_context, monkeypatch):
    db, users, _, program, _ = auth_context
    monkeypatch.setattr(settings, "loyalty_llm_enabled", False)
    other_owner = User(name="Propietario B", username="copilot-owner-b", password_hash="unused", role="owner")
    db.add(other_owner); db.flush()
    other_merchant = Merchant(slug="copilot-b", name="Comercio B", sector="barbería",
                              owner_user_id=other_owner.id, active=True)
    db.add(other_merchant); db.flush()
    other_program = LoyaltyProgram(merchant_id=other_merchant.id, code="COPILOT-B", name="B",
                                   minimum_purchase=Decimal("0"), stamps_per_purchase=1, reward_stamps=6)
    db.add(other_program); db.flush()
    db.add(LoyaltyMember(user_id=users["customer"].id, program_id=other_program.id,
                         display_name="Cliente global ficticio"))
    db.commit()
    question = LoyaltyCopilotRequest(question="¿Cuántas cartillas tengo?")
    own = answer_business_question(db, users["owner"], question)
    other = answer_business_question(db, other_owner, question)
    assert own["facts"][0]["value"] == 2
    assert other["facts"][0]["value"] == 1
    assert str(other_merchant.id) not in json.dumps(own)
    assert str(program.merchant_id) not in json.dumps(other)
