from decimal import Decimal

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.core.db import Base
from app.main import app
from app.models import (CashierAssignment, LoyaltyMember, LoyaltyProgram, LoyaltyPurchase,
                        LoyaltyRedemption, LoyaltyReward, LoyaltyStampEntry, LoyaltyVisit,
                        Merchant, MerchantBranch, User)
from conftest import csrf_headers, login


def test_two_merchants_keep_customer_balances_qr_redemptions_and_owner_metrics_separate(auth_context):
    db, users, members, program_a, reward_a = auth_context
    merchant_a = db.get(Merchant, program_a.merchant_id)
    program_a.reward_stamps = 1
    reward_a.stamps_cost = 1
    owner_b = User(name="Propietaria B", username="owner-b-test",
                   password_hash=hash_password("fictional-password-for-local-tests-2026"),
                   role="owner", active=True)
    cashier_b = User(name="Cajero B", username="cashier-b-test",
                     password_hash=hash_password("fictional-password-for-local-tests-2026"),
                     role="cashier", active=True)
    db.add_all([owner_b, cashier_b]); db.flush()
    merchant_b = Merchant(slug="barberia-b", name="Barbería B", sector="barbería",
                          owner_user_id=owner_b.id, active=True)
    db.add(merchant_b); db.flush()
    db.add(MerchantBranch(merchant_id=merchant_b.id, name="Sucursal principal"))
    db.add(CashierAssignment(user_id=cashier_b.id, merchant_id=merchant_b.id))
    program_b = LoyaltyProgram(merchant_id=merchant_b.id, code="BARBER_B", name="Cuatro sellos B",
                               minimum_purchase=Decimal("10000"), stamps_per_purchase=1, reward_stamps=4)
    db.add(program_b); db.flush()
    reward_b = LoyaltyReward(program_id=program_b.id, name="Corte de cortesía",
                             stamps_cost=4, stock=None, active=True)
    db.add(reward_b); db.commit()

    customer = TestClient(app)
    cashier_a = TestClient(app)
    cashier_b_client = TestClient(app)
    owner_a = TestClient(app)
    owner_b_client = TestClient(app)
    assert login(customer, "customer-test").status_code == 200
    assert login(cashier_a, "cashier-test").status_code == 200
    assert login(cashier_b_client, "cashier-b-test").status_code == 200
    assert login(owner_a, "owner-test").status_code == 200
    assert login(owner_b_client, "owner-b-test").status_code == 200

    merchants = customer.get("/api/v1/merchants")
    assert merchants.status_code == 200 and {row["name"] for row in merchants.json()} == {
        merchant_a.name, merchant_b.name}
    detail_b = customer.get(f"/api/v1/merchants/{merchant_b.id}")
    assert detail_b.status_code == 200
    assert detail_b.json()["programs"][0]["id"] == str(program_b.id)
    assert detail_b.json()["programs"][0]["joined"] is False
    assert cashier_a.get("/api/v1/loyalty/demo/cashier/config").json()["merchant_id"] == str(merchant_a.id)
    assert cashier_b_client.get("/api/v1/loyalty/cashier/context").json()["merchant_id"] == str(merchant_b.id)
    assert owner_a.get("/api/v1/loyalty/owner/context").json()["merchant_id"] == str(merchant_a.id)
    join_url = f"/api/v1/merchants/{merchant_b.id}/programs/{program_b.id}/join"
    assert customer.post(join_url).status_code == 403
    joined = customer.post(join_url, headers=csrf_headers(customer))
    assert joined.status_code == 200 and joined.json()["joined"] is True
    assert customer.get(f"/api/v1/merchants/{merchant_b.id}").json()["programs"][0]["joined"] is True
    assert customer.post(join_url, headers=csrf_headers(customer)).json()["member_id"] == joined.json()["member_id"]
    accounts = customer.get("/api/v1/loyalty/accounts")
    assert accounts.status_code == 200 and {row["program_id"] for row in accounts.json()} == {
        str(program_a.id), str(program_b.id)}
    assert customer.get("/api/v1/loyalty/me").status_code == 409
    assert customer.post(
        f"/api/v1/merchants/{merchant_a.id}/programs/{program_b.id}/join",
        headers=csrf_headers(customer)).status_code == 404

    qr_a = customer.post(f"/api/v1/loyalty/accounts/{program_a.id}/qr",
                         json={"purpose": "visit"}, headers=csrf_headers(customer))
    assert qr_a.status_code == 200
    purchase_url = "/api/v1/loyalty/demo/cashier/purchase"
    body_a = {"token": qr_a.json()["token"]}
    assert cashier_b_client.post(purchase_url, json=body_a,
                                 headers=csrf_headers(cashier_b_client)).status_code == 403
    assert db.scalar(select(func.count()).select_from(LoyaltyPurchase)) == 0
    purchase_a = cashier_a.post(purchase_url, json=body_a, headers=csrf_headers(cashier_a))
    assert purchase_a.status_code == 200 and purchase_a.json()["balance"] == 1

    qr_b = customer.post(f"/api/v1/loyalty/accounts/{program_b.id}/qr",
                         json={"purpose": "visit"}, headers=csrf_headers(customer))
    assert qr_b.status_code == 200
    body_b = {"token": qr_b.json()["token"]}
    assert cashier_a.post(purchase_url, json=body_b, headers=csrf_headers(cashier_a)).status_code == 403
    purchase_b = cashier_b_client.post(purchase_url, json=body_b,
                                        headers=csrf_headers(cashier_b_client))
    assert purchase_b.status_code == 200 and purchase_b.json()["balance"] == 1
    assert cashier_a.post(purchase_url, json=body_a,
                          headers=csrf_headers(cashier_a)).json()["already_processed"] is True
    assert db.scalar(select(func.count()).select_from(LoyaltyPurchase)) == 2
    assert db.scalar(select(func.count()).select_from(LoyaltyVisit)) == 2

    account_a = customer.get(f"/api/v1/loyalty/accounts/{program_a.id}").json()
    account_b = customer.get(f"/api/v1/loyalty/accounts/{program_b.id}").json()
    assert account_a["balance"] == account_b["balance"] == 1
    assert len(account_a["visits"]) == len(account_b["visits"]) == 1
    wrong_reward = customer.post(f"/api/v1/loyalty/accounts/{program_b.id}/qr",
        json={"purpose": "redemption", "reward_id": str(reward_a.id)},
        headers=csrf_headers(customer))
    assert wrong_reward.status_code == 403

    redeem_qr = customer.post(f"/api/v1/loyalty/accounts/{program_a.id}/qr",
        json={"purpose": "redemption", "reward_id": str(reward_a.id)},
        headers=csrf_headers(customer))
    assert redeem_qr.status_code == 200
    redeem_url = "/api/v1/loyalty/qr/redemption/consume"
    redeem_body = {"token": redeem_qr.json()["token"]}
    assert cashier_b_client.post(redeem_url, json=redeem_body,
                                 headers=csrf_headers(cashier_b_client)).status_code == 403
    redeemed = cashier_a.post(redeem_url, json=redeem_body, headers=csrf_headers(cashier_a))
    assert redeemed.status_code == 200 and redeemed.json()["balance"] == 0
    assert cashier_a.post(redeem_url, json=redeem_body,
                          headers=csrf_headers(cashier_a)).json()["already_consumed"] is True
    assert customer.get(f"/api/v1/loyalty/accounts/{program_a.id}").json()["balance"] == 0
    assert customer.get(f"/api/v1/loyalty/accounts/{program_b.id}").json()["balance"] == 1
    assert db.scalar(select(func.count()).select_from(LoyaltyRedemption)) == 1
    assert db.scalar(select(func.sum(LoyaltyStampEntry.amount)).where(
        LoyaltyStampEntry.program_id == program_a.id)) == 0
    assert db.scalar(select(func.sum(LoyaltyStampEntry.amount)).where(
        LoyaltyStampEntry.program_id == program_b.id)) == 1

    metric_a = owner_a.get("/api/v1/loyalty/analytics").json()
    metric_b = owner_b_client.get("/api/v1/loyalty/analytics").json()
    assert (metric_a["visits_last_30_days"], metric_a["redemptions_last_30_days"]) == (1, 1)
    assert (metric_b["visits_last_30_days"], metric_b["redemptions_last_30_days"]) == (1, 0)
    assert owner_b_client.get(f"/api/v1/loyalty/program?program_id={program_a.id}").status_code == 403
    assert {row["program_id"] for row in owner_a.get("/api/v1/loyalty/owner/members").json()} == {
        str(program_a.id)}
    assert {row["program_id"] for row in owner_b_client.get("/api/v1/loyalty/owner/members").json()} == {
        str(program_b.id)}


def test_database_rejects_member_from_another_program():
    engine = create_engine("sqlite:///:memory:")
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            owner_a = User(name="Owner A", username="owner-a", password_hash="unused", role="owner")
            owner_b = User(name="Owner B", username="owner-b", password_hash="unused", role="owner")
            cashier = User(name="Cashier B", username="cashier-b", password_hash="unused", role="cashier")
            customer = User(name="Customer", username="customer", password_hash="unused", role="customer")
            db.add_all([owner_a, owner_b, cashier, customer]); db.flush()
            merchant_a = Merchant(slug="a", name="A", sector="cafetería", owner_user_id=owner_a.id, active=True)
            merchant_b = Merchant(slug="b", name="B", sector="barbería", owner_user_id=owner_b.id, active=True)
            db.add_all([merchant_a, merchant_b]); db.flush()
            program_a = LoyaltyProgram(merchant_id=merchant_a.id, code="A", name="A",
                                       minimum_purchase=Decimal("0"), stamps_per_purchase=1, reward_stamps=5)
            program_b = LoyaltyProgram(merchant_id=merchant_b.id, code="B", name="B",
                                       minimum_purchase=Decimal("0"), stamps_per_purchase=1, reward_stamps=4)
            db.add_all([program_a, program_b]); db.flush()
            member_a = LoyaltyMember(user_id=customer.id, program_id=program_a.id, display_name="Customer")
            db.add(member_a); db.flush()
            db.add(LoyaltyPurchase(program_id=program_b.id, reference="WRONG-PROGRAM",
                                   status="COMPLETED", total=Decimal("12000"),
                                   cashier_id=cashier.id, member_id=member_a.id,
                                   idempotency_key="wrong-program"))
            with pytest.raises(IntegrityError):
                db.commit()
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
