"""Vínculo identity and loyalty ledger; deliberately independent of Comprefácil POS models."""
from datetime import datetime
from decimal import Decimal
import uuid

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer,
                        Numeric, String, UniqueConstraint, Uuid, func, text)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('owner', 'cashier', 'customer')", name="ck_users_role"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class Merchant(Base):
    __tablename__ = "merchants"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_merchants_slug"),
        UniqueConstraint("owner_user_id", name="uq_merchants_owner"),
        CheckConstraint("NOT active OR owner_user_id IS NOT NULL", name="ck_merchants_active_owner"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sector: Mapped[str] = mapped_column(String(80), nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MerchantBranch(Base):
    __tablename__ = "merchant_branches"
    __table_args__ = (UniqueConstraint("merchant_id", name="uq_merchant_branches_merchant"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Sucursal principal")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class CashierAssignment(Base):
    __tablename__ = "cashier_assignments"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    merchant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    csrf_hash: Mapped[str] = mapped_column(String(96), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginAttemptEvent(Base):
    __tablename__ = "login_attempt_events"
    __table_args__ = (
        CheckConstraint("bucket_kind IN ('ip', 'username')", name="ck_login_attempt_events_bucket_kind"),
        Index("ix_login_attempt_events_bucket_created", "bucket_hash", "created_at"),
        Index("ix_login_attempt_events_created_at", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    bucket_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    bucket_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LoyaltyProgram(Base):
    __tablename__ = "loyalty_programs"
    __table_args__ = (
        UniqueConstraint("merchant_id", name="uq_loyalty_programs_merchant"),
        UniqueConstraint("id", "merchant_id", name="uq_loyalty_programs_id_merchant"),
        CheckConstraint("minimum_purchase >= 0", name="ck_loyalty_program_minimum_purchase"),
        CheckConstraint("stamps_per_purchase > 0", name="ck_loyalty_program_stamps_per_purchase"),
        CheckConstraint("reward_stamps > 0", name="ck_loyalty_program_reward_stamps"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchants.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    minimum_purchase: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("10000"))
    stamps_per_purchase: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reward_stamps: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyMember(Base):
    __tablename__ = "loyalty_members"
    __table_args__ = (
        UniqueConstraint("user_id", "program_id", name="uq_loyalty_members_user_program"),
        UniqueConstraint("id", "program_id", name="uq_loyalty_members_id_program"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyPurchase(Base):
    """Fictional receipt record used by the Vínculo demo; it never moves money or inventory."""
    __tablename__ = "loyalty_purchases"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_loyalty_purchases_idempotency"),
        UniqueConstraint("id", "program_id", name="uq_loyalty_purchases_id_program"),
        ForeignKeyConstraint(["member_id", "program_id"], ["loyalty_members.id", "loyalty_members.program_id"],
                             name="fk_loyalty_purchases_member_program"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cashier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loyalty_members.id"), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyVisit(Base):
    __tablename__ = "loyalty_visits"
    __table_args__ = (
        UniqueConstraint("purchase_id", name="uq_loyalty_visits_purchase"),
        UniqueConstraint("id", "program_id", name="uq_loyalty_visits_id_program"),
        ForeignKeyConstraint(["member_id", "program_id"], ["loyalty_members.id", "loyalty_members.program_id"],
                             name="fk_loyalty_visits_member_program"),
        ForeignKeyConstraint(["purchase_id", "program_id"], ["loyalty_purchases.id", "loyalty_purchases.program_id"],
                             name="fk_loyalty_visits_purchase_program"),
        CheckConstraint("purchase_total >= 0", name="ck_loyalty_visits_purchase_total"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_members.id"), nullable=False, index=True)
    purchase_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_purchases.id"), nullable=False)
    cashier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    purchase_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LoyaltyReward(Base):
    __tablename__ = "loyalty_rewards"
    __table_args__ = (UniqueConstraint("id", "program_id", name="uq_loyalty_rewards_id_program"),
                      CheckConstraint("stamps_cost > 0", name="ck_loyalty_rewards_stamps_cost"),
                      CheckConstraint("stock IS NULL OR stock >= 0", name="ck_loyalty_rewards_stock"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    stamps_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyRedemption(Base):
    __tablename__ = "loyalty_redemptions"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_loyalty_redemptions_idempotency"),
        UniqueConstraint("id", "program_id", name="uq_loyalty_redemptions_id_program"),
        ForeignKeyConstraint(["member_id", "program_id"], ["loyalty_members.id", "loyalty_members.program_id"],
                             name="fk_loyalty_redemptions_member_program"),
        ForeignKeyConstraint(["reward_id", "program_id"], ["loyalty_rewards.id", "loyalty_rewards.program_id"],
                             name="fk_loyalty_redemptions_reward_program"),
        CheckConstraint("stamps_spent > 0", name="ck_loyalty_redemptions_stamps_spent"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False, index=True)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_members.id"), nullable=False, index=True)
    reward_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_rewards.id"), nullable=False)
    cashier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    stamps_spent: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="REDEEMED", server_default="REDEEMED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyStampEntry(Base):
    __tablename__ = "loyalty_stamp_entries"
    __table_args__ = (
        UniqueConstraint("visit_id", name="uq_loyalty_stamp_entries_visit"),
        UniqueConstraint("redemption_id", name="uq_loyalty_stamp_entries_redemption"),
        ForeignKeyConstraint(["member_id", "program_id"], ["loyalty_members.id", "loyalty_members.program_id"],
                             name="fk_loyalty_stamp_entries_member_program"),
        ForeignKeyConstraint(["visit_id", "program_id"], ["loyalty_visits.id", "loyalty_visits.program_id"],
                             name="fk_loyalty_stamp_entries_visit_program"),
        ForeignKeyConstraint(["redemption_id", "program_id"], ["loyalty_redemptions.id", "loyalty_redemptions.program_id"],
                             name="fk_loyalty_stamp_entries_redemption_program"),
        CheckConstraint("(visit_id IS NOT NULL) <> (redemption_id IS NOT NULL)", name="ck_loyalty_stamp_entries_source"),
        CheckConstraint("amount != 0", name="ck_loyalty_stamp_entries_nonzero"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_programs.id"), nullable=False, index=True)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loyalty_members.id"), nullable=False, index=True)
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loyalty_visits.id"), nullable=True)
    redemption_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loyalty_redemptions.id"), nullable=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
