from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LoyaltyMember, LoyaltyProgram, LoyaltyRedemption, LoyaltyReward, LoyaltyStampEntry, LoyaltyVisit, Merchant, User
from app.services.loyalty import balance
from app.services.merchant_context import active_program, member_for_program


def customer_accounts(db: Session, user: User) -> list[dict]:
    rows = db.execute(select(LoyaltyMember, LoyaltyProgram, Merchant).join(
        LoyaltyProgram, LoyaltyProgram.id == LoyaltyMember.program_id).join(
        Merchant, Merchant.id == LoyaltyProgram.merchant_id).where(
        LoyaltyMember.user_id == user.id, LoyaltyMember.active.is_(True),
        LoyaltyProgram.active.is_(True), Merchant.active.is_(True)
    ).order_by(Merchant.name, LoyaltyProgram.name)).all()
    return [{"member_id": str(member.id), "program_id": str(program.id),
             "program_name": program.name, "merchant_id": str(merchant.id),
             "merchant_name": merchant.name, "sector": merchant.sector,
             "balance": balance(db, member.id), "reward_stamps": program.reward_stamps}
            for member, program, merchant in rows]


def customer_account(db: Session, user: User, program_id: UUID) -> dict:
    member = member_for_program(db, user, program_id)
    program = active_program(db, program_id)
    merchant = db.get(Merchant, program.merchant_id)
    rewards = db.scalars(select(LoyaltyReward).where(
        LoyaltyReward.program_id == program.id, LoyaltyReward.active.is_(True)
    ).order_by(LoyaltyReward.stamps_cost)).all()
    visits = db.execute(select(LoyaltyVisit, LoyaltyStampEntry.amount).join(
        LoyaltyStampEntry, LoyaltyStampEntry.visit_id == LoyaltyVisit.id).where(
        LoyaltyVisit.member_id == member.id, LoyaltyVisit.program_id == program.id
    ).order_by(LoyaltyVisit.created_at.desc()).limit(30)).all()
    redemptions = db.execute(select(LoyaltyRedemption, LoyaltyReward.name).join(
        LoyaltyReward, LoyaltyReward.id == LoyaltyRedemption.reward_id).where(
        LoyaltyRedemption.member_id == member.id, LoyaltyRedemption.program_id == program.id
    ).order_by(LoyaltyRedemption.created_at.desc()).limit(30)).all()
    return {"member_id": str(member.id), "program_id": str(program.id),
            "merchant_id": str(merchant.id), "merchant_name": merchant.name,
            "display_name": member.display_name, "program": program.name,
            "balance": balance(db, member.id), "reward_stamps": program.reward_stamps,
            "rewards": [{"id": str(row.id), "name": row.name, "stamps_cost": row.stamps_cost,
                         "available": row.stock is None or row.stock > 0} for row in rewards],
            "visits": [{"id": str(visit.id), "created_at": visit.created_at,
                        "purchase_total": visit.purchase_total, "stamps": amount} for visit, amount in visits],
            "redemptions": [{"id": str(item.id), "created_at": item.created_at,
                             "reward_name": name, "stamps_spent": item.stamps_spent}
                            for item, name in redemptions]}
