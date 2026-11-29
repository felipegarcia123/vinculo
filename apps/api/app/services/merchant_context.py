"""Resolve commerce boundaries from persisted relationships, never from client claims alone."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CashierAssignment, LoyaltyMember, LoyaltyProgram, Merchant, MerchantBranch, User


def owner_merchant(db: Session, user: User) -> Merchant:
    if user.role != "owner":
        raise HTTPException(403, "Se requiere el rol owner")
    merchant = db.scalar(select(Merchant).where(
        Merchant.owner_user_id == user.id, Merchant.active.is_(True)))
    if merchant is None:
        raise HTTPException(403, "No tienes un comercio asignado")
    return merchant


def cashier_merchant(db: Session, user: User) -> Merchant:
    if user.role != "cashier":
        raise HTTPException(403, "Se requiere el rol cashier")
    merchant = db.scalar(select(Merchant).join(
        CashierAssignment, CashierAssignment.merchant_id == Merchant.id).where(
        CashierAssignment.user_id == user.id, CashierAssignment.active.is_(True),
        Merchant.active.is_(True)))
    if merchant is None:
        raise HTTPException(403, "No tienes un comercio asignado")
    return merchant


def active_program(db: Session, program_id: UUID) -> LoyaltyProgram:
    program = db.scalar(select(LoyaltyProgram).join(
        Merchant, Merchant.id == LoyaltyProgram.merchant_id).where(
        LoyaltyProgram.id == program_id, LoyaltyProgram.active.is_(True),
        Merchant.active.is_(True)))
    if program is None:
        raise HTTPException(404, "Programa de fidelización no disponible")
    return program


def merchant_programs(db: Session, merchant_id: UUID) -> list[LoyaltyProgram]:
    return list(db.scalars(select(LoyaltyProgram).where(
        LoyaltyProgram.merchant_id == merchant_id, LoyaltyProgram.active.is_(True)
    ).order_by(LoyaltyProgram.created_at, LoyaltyProgram.code)).all())


def single_program(db: Session, merchant_id: UUID) -> LoyaltyProgram:
    programs = merchant_programs(db, merchant_id)
    if not programs:
        raise HTTPException(404, "Programa de fidelización no disponible")
    if len(programs) > 1:
        raise HTTPException(409, "Selecciona un programa de fidelización")
    return programs[0]


def member_for_program(db: Session, user: User, program_id: UUID) -> LoyaltyMember:
    if user.role != "customer":
        raise HTTPException(403, "Se requiere una cuenta de cliente")
    active_program(db, program_id)
    member = db.scalar(select(LoyaltyMember).where(
        LoyaltyMember.user_id == user.id, LoyaltyMember.program_id == program_id,
        LoyaltyMember.active.is_(True)))
    if member is None:
        raise HTTPException(404, "No estás inscrito en este programa")
    return member


def primary_branch(db: Session, merchant_id: UUID) -> MerchantBranch | None:
    return db.scalar(select(MerchantBranch).where(
        MerchantBranch.merchant_id == merchant_id, MerchantBranch.active.is_(True)))
