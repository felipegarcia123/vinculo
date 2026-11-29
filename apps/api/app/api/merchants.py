"""Customer discovery and controlled self-enrollment in active loyalty programs."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import get_current_user, require_role
from app.core.db import get_db
from app.models import LoyaltyMember, LoyaltyProgram, Merchant, User
from app.services.merchant_context import merchant_programs, primary_branch

router = APIRouter(prefix="/merchants", tags=["merchants"],
                   dependencies=[Depends(require_role("customer"))])


def _merchant_view(db: Session, merchant: Merchant, user: User) -> dict:
    programs = merchant_programs(db, merchant.id)
    joined = set(db.scalars(select(LoyaltyMember.program_id).where(
        LoyaltyMember.user_id == user.id, LoyaltyMember.active.is_(True),
        LoyaltyMember.program_id.in_([program.id for program in programs]))).all())
    branch = primary_branch(db, merchant.id)
    return {"id": str(merchant.id), "slug": merchant.slug, "name": merchant.name,
            "sector": merchant.sector, "branch_name": branch.name if branch else None,
            "programs": [{"id": str(program.id), "name": program.name,
                          "reward_stamps": program.reward_stamps,
                          "stamps_per_purchase": program.stamps_per_purchase,
                          "joined": program.id in joined} for program in programs]}


@router.get("")
def list_merchants(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Merchant).where(
        Merchant.active.is_(True)).order_by(Merchant.name)).all()
    return [_merchant_view(db, row, user) for row in rows]


@router.get("/{merchant_id}")
def merchant_detail(merchant_id: UUID, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    merchant = db.scalar(select(Merchant).where(
        Merchant.id == merchant_id, Merchant.active.is_(True)))
    if merchant is None:
        raise HTTPException(404, "Comercio no disponible")
    return _merchant_view(db, merchant, user)


@router.post("/{merchant_id}/programs/{program_id}/join")
def join_program(merchant_id: UUID, program_id: UUID, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    merchant = db.scalar(select(Merchant).where(
        Merchant.id == merchant_id, Merchant.active.is_(True)))
    program = db.scalar(select(LoyaltyProgram).where(
        LoyaltyProgram.id == program_id, LoyaltyProgram.merchant_id == merchant_id,
        LoyaltyProgram.active.is_(True)))
    if merchant is None or program is None:
        raise HTTPException(404, "Programa no disponible en este comercio")
    member = db.scalar(select(LoyaltyMember).where(
        LoyaltyMember.user_id == user.id, LoyaltyMember.program_id == program_id))
    if member:
        if not member.active:
            member.active = True
            db.commit()
        return {"member_id": str(member.id), "program_id": str(program_id),
                "merchant_id": str(merchant_id), "joined": True}
    member = LoyaltyMember(user_id=user.id, program_id=program_id, display_name=user.name)
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        member = db.scalar(select(LoyaltyMember).where(
            LoyaltyMember.user_id == user.id, LoyaltyMember.program_id == program_id))
        if member is None:
            raise HTTPException(409, "No se pudo completar la inscripción")
    return {"member_id": str(member.id), "program_id": str(program_id),
            "merchant_id": str(merchant_id), "joined": True}
