"""Owner, desk and claim APIs. All state changes are checked server-side."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import get_db, lost_view, owner_view, found_public, local_time
from backend.auth import csrf_user, current_user, staff_at
from backend.db import Claim, ClaimMessage, ContactShare, Deposit, Desk, DeskStaff, Notification, Report, User
from backend.schemas import LocationIn

router = APIRouter(prefix="/api")


def get_report(db: Session, report_id: int, kind=None, lock=False):
    row = db.get(Report, report_id, with_for_update=lock)
    if row is None or (kind and row.type != kind):
        raise HTTPException(404, "report not found")
    return row


def get_claim(db: Session, claim_id: int, lock=False):
    row = db.get(Claim, claim_id, with_for_update=lock)
    if not row:
        raise HTTPException(404, "claim not found")
    return row


def claim_participant(db, claim, user):
    found = get_report(db, claim.found_report_id, "found")
    return user.user_id in {claim.applicant_id, found.owner_id} or staff_at(db, user.user_id, found.desk_id)


def reviewer(db, found, user):
    if found.custody_status == "held_by_finder":
        return found.owner_id == user.user_id
    if found.custody_status == "at_desk":
        return staff_at(db, user.user_id, found.desk_id)
    return False


def notify(db, user_id, event, report_id=None, claim_id=None):
    if user_id:
        db.add(Notification(user_id=user_id, event_type=event, report_id=report_id, claim_id=claim_id))


def close_found(db, found, completed_claim):
    found.custody_status = "returned"
    found.report_status = "closed"
    completed_claim.status = "completed"
    for other in db.scalars(select(Claim).where(Claim.found_report_id == found.report_id,
                                                Claim.claim_id != completed_claim.claim_id,
                                                Claim.status.in_(["pending_review", "needs_info", "approved"]))):
        other.status = "rejected"
        other.reason = "item returned through another claim"
        notify(db, other.applicant_id, "claim_closed", found.report_id, other.claim_id)


def claim_view(db, claim, user):
    found = get_report(db, claim.found_report_id, "found")
    actions = []
    if claim.status in {"pending_review", "needs_info"}:
        if user.user_id == claim.applicant_id:
            actions = ["withdraw"] + (["submit_info"] if claim.status == "needs_info" else [])
        elif reviewer(db, found, user) and claim.status == "pending_review":
            actions = ["request_info", "approve", "reject"]
    elif claim.status == "approved":
        if user.user_id == claim.applicant_id and not claim.handed_over and not claim.received:
            actions.append("withdraw")
        if reviewer(db, found, user) and not claim.handed_over and not claim.received:
            actions.append("revoke_approval")
        if found.custody_status == "held_by_finder":
            if found.owner_id == user.user_id and not claim.handed_over:
                actions.append("confirm_handed_over")
            if claim.applicant_id == user.user_id and not claim.received:
                actions.append("confirm_received")
        elif found.custody_status == "at_desk" and staff_at(db, user.user_id, found.desk_id):
            actions.append("confirm_desk_handover")
    shares = []
    if claim.status in {"approved", "completed"} and found.custody_status in {"held_by_finder", "returned"}:
        shares = [{"kind": s.kind, "value": s.value, "user_id": s.owner_id}
                  for s in db.scalars(select(ContactShare).where(ContactShare.claim_id == claim.claim_id,
                                                                 ContactShare.revoked_at.is_(None)))]
    return {"claim_id": claim.claim_id, "found_report_id": claim.found_report_id,
            "lost_report_id": claim.lost_report_id, "status": claim.status,
            "custody_status": found.custody_status, "available_actions": actions,
            "handover": {"handed_over": claim.handed_over, "received": claim.received},
            "evidence_text": claim.evidence_text, "reason": claim.reason, "shared_contacts": shares}


class ReportPatch(BaseModel):
    description: str | None = Field(None, max_length=2000)
    location: LocationIn | None = None
    # withdrawn = 撤回公告；closed = 失主已找回 / 事项结束
    report_status: Literal["withdrawn", "closed"] | None = None


@router.get("/me/reports")
def my_reports(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Report).where(Report.owner_id == user.user_id).order_by(Report.report_id.desc())))
    selected = rows[(page - 1) * page_size:page * page_size]
    return {"items": [owner_view(r) for r in selected],
            "page": page, "page_size": page_size, "total": len(rows)}


@router.patch("/reports/{report_id}")
def patch_report(report_id: int, data: ReportPatch, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    row = get_report(db, report_id, lock=True)
    if row.owner_id != user.user_id:
        raise HTTPException(403, "not your report")
    if row.report_status != "active" or row.custody_status in {"at_desk", "returned"}:
        raise HTTPException(409, "report cannot be edited now")
    if data.report_status == "withdrawn":
        if row.custody_status == "pending_deposit" or db.scalar(select(Claim.claim_id).where(
                Claim.found_report_id == report_id, Claim.status == "approved")):
            raise HTTPException(409, "active deposit or approved claim")
        row.report_status = "withdrawn"
    if data.report_status == "closed":
        if row.type != "lost":
            raise HTTPException(422, "only lost reports can be closed by owner")
        if db.scalar(select(Claim.claim_id).where(
                Claim.lost_report_id == report_id, Claim.status.in_({"pending_review", "needs_info", "approved"}))):
            raise HTTPException(409, "pending claims on this report")
        row.report_status = "closed"
    if data.description is not None:
        row.description = data.description
    if data.location:
        loc = data.location
        if row.type == "found" and loc.location_precision == "unknown":
            raise HTTPException(422, "found location cannot be unknown")
        row.location_precision, row.location_name = loc.location_precision, loc.name
        row.lng, row.lat, row.radius_m, row.location_note = loc.lng, loc.lat, loc.radius_m, loc.location_note
    db.commit()
    return {"report_id": row.report_id, "report_status": row.report_status}


class DeskRequest(BaseModel):
    desk_id: int = Field(gt=0)


@router.post("/reports/{report_id}/deposit-request")
def request_deposit(report_id: int, data: DeskRequest, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    row = get_report(db, report_id, "found", lock=True)
    desk = db.get(Desk, data.desk_id)
    if row.owner_id != user.user_id:
        raise HTTPException(403, "not your report")
    if not desk or not desk.active:
        raise HTTPException(422, "desk not available")
    if row.custody_status != "held_by_finder" or row.report_status != "active":
        raise HTTPException(409, "cannot request deposit now")
    row.custody_status, row.desk_id = "pending_deposit", desk.desk_id
    db.add(Deposit(found_report_id=report_id, desk_id=desk.desk_id, status="pending"))
    db.commit()
    return {"report_id": report_id, "desk_id": desk.desk_id, "custody_status": row.custody_status}


@router.post("/reports/{report_id}/cancel-deposit")
def cancel_deposit(report_id: int, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    row = get_report(db, report_id, "found", lock=True)
    if row.owner_id != user.user_id:
        raise HTTPException(403, "not your report")
    if row.custody_status != "pending_deposit":
        raise HTTPException(409, "no pending deposit")
    deposit = db.scalar(select(Deposit).where(Deposit.found_report_id == report_id, Deposit.status == "pending").order_by(Deposit.deposit_id.desc()))
    if deposit:
        deposit.status = "cancelled"
    row.custody_status, row.desk_id = "held_by_finder", None
    db.commit()
    return {"report_id": report_id, "desk_id": None, "custody_status": row.custody_status}


@router.post("/reports/{report_id}/accept-deposit")
def accept_deposit(report_id: int, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    row = get_report(db, report_id, "found", lock=True)
    if not staff_at(db, user.user_id, row.desk_id):
        raise HTTPException(403, "not staff at this desk")
    if row.custody_status != "pending_deposit":
        raise HTTPException(409, "no pending deposit")
    deposit = db.scalar(select(Deposit).where(Deposit.found_report_id == report_id, Deposit.status == "pending").order_by(Deposit.deposit_id.desc()))
    if not deposit:
        raise HTTPException(409, "deposit request missing")
    deposit.status, deposit.received_at, deposit.received_by = "received", datetime.now(timezone.utc), user.user_id
    row.custody_status = "at_desk"
    notify(db, row.owner_id, "deposit_received", report_id)
    db.commit()
    return {"report_id": report_id, "desk_id": row.desk_id, "custody_status": row.custody_status}


@router.get("/desks/{desk_id}/queue")
def desk_queue(desk_id: int, stage: Literal["pending_deposit", "review", "pickup"],
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not staff_at(db, user.user_id, desk_id):
        raise HTTPException(403, "not staff at this desk")
    if stage == "pending_deposit":
        rows = db.scalars(select(Report).where(Report.desk_id == desk_id, Report.custody_status == "pending_deposit")).all()
        items = [{"report_id": r.report_id, "item_name": r.item_name, "custody_status": r.custody_status, "claim_id": None} for r in rows]
    else:
        statuses = ["pending_review", "needs_info"] if stage == "review" else ["approved"]
        pairs = db.execute(select(Report, Claim).join(Claim, Claim.found_report_id == Report.report_id).where(
            Report.desk_id == desk_id, Report.custody_status == "at_desk", Claim.status.in_(statuses))).all()
        items = [{"report_id": r.report_id, "item_name": r.item_name, "custody_status": r.custody_status, "claim_id": c.claim_id} for r, c in pairs]
    return {"items": items, "page": 1, "page_size": len(items), "total": len(items)}


class ClaimIn(BaseModel):
    evidence_text: str = Field(min_length=1, max_length=3000)
    lost_report_id: int | None = None


@router.post("/found-reports/{report_id}/claims", status_code=201)
def create_claim(report_id: int, data: ClaimIn, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    found = get_report(db, report_id, "found", lock=True)
    if found.owner_id == user.user_id:
        raise HTTPException(409, "cannot claim your own report")
    if found.report_status != "active" or found.custody_status == "returned":
        raise HTTPException(409, "item is not claimable")
    if data.lost_report_id is not None:
        lost = get_report(db, data.lost_report_id, "lost")
        if lost.owner_id != user.user_id:
            raise HTTPException(403, "not your lost report")
    claim = Claim(found_report_id=report_id, lost_report_id=data.lost_report_id,
                  applicant_id=user.user_id, evidence_text=data.evidence_text)
    db.add(claim)
    db.flush()
    notify(db, found.owner_id, "claim_created", report_id, claim.claim_id)
    db.commit()
    return claim_view(db, claim, user)


@router.get("/me/claims")
def my_claims(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    desk_ids = list(db.scalars(select(DeskStaff.desk_id).where(DeskStaff.user_id == user.user_id)))
    relevant_reports = select(Report.report_id).where(or_(Report.owner_id == user.user_id,
                                                         Report.desk_id.in_(desk_ids)))
    rows = db.scalars(select(Claim).where(or_(Claim.applicant_id == user.user_id,
                                              Claim.found_report_id.in_(relevant_reports)))
                      .order_by(Claim.claim_id.desc())).all()
    return {"items": [claim_view(db, c, user) for c in rows[(page-1)*page_size:page*page_size]],
            "page": page, "page_size": page_size, "total": len(rows)}


@router.get("/claims/{claim_id}")
def claim_detail(claim_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    claim = get_claim(db, claim_id)
    if not claim_participant(db, claim, user):
        raise HTTPException(403, "not a claim participant")
    return claim_view(db, claim, user)


class ClaimAction(BaseModel):
    action: Literal["request_info", "submit_info", "approve", "reject", "withdraw", "revoke_approval",
                    "confirm_handed_over", "confirm_received", "confirm_desk_handover"]
    reason: str | None = Field(None, max_length=1000)
    evidence_text: str | None = Field(None, max_length=3000)


@router.patch("/claims/{claim_id}")
def update_claim(claim_id: int, data: ClaimAction, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    claim = get_claim(db, claim_id, lock=True)
    found = get_report(db, claim.found_report_id, "found", lock=True)
    action = data.action
    if action in {"confirm_handed_over", "confirm_received"} and claim.status == "completed":
        if (action == "confirm_handed_over" and claim.handed_over and found.owner_id == user.user_id) or (
                action == "confirm_received" and claim.received and claim.applicant_id == user.user_id):
            return claim_view(db, claim, user)
    if action not in claim_view(db, claim, user)["available_actions"]:
        raise HTTPException(409 if claim_participant(db, claim, user) else 403, "action not available")
    if action in {"request_info", "reject", "revoke_approval"} and not data.reason:
        raise HTTPException(422, "reason required")
    if action == "request_info":
        claim.status, claim.reason = "needs_info", data.reason
    elif action == "submit_info":
        if not data.evidence_text:
            raise HTTPException(422, "evidence_text required")
        claim.evidence_text, claim.status = data.evidence_text, "pending_review"
    elif action == "approve":
        if db.scalar(select(Claim.claim_id).where(Claim.found_report_id == found.report_id,
                                                  Claim.status == "approved")) is not None:
            raise HTTPException(409, "another claim already approved")
        claim.status = "approved"
    elif action == "reject":
        claim.status, claim.reason = "rejected", data.reason
    elif action == "withdraw":
        claim.status = "withdrawn"
    elif action == "revoke_approval":
        if claim.handed_over or claim.received:
            raise HTTPException(409, "handover dispute needs manual review")
        claim.status, claim.reason = "pending_review", data.reason
    elif action == "confirm_handed_over":
        claim.handed_over = True
    elif action == "confirm_received":
        claim.received = True
    elif action == "confirm_desk_handover":
        close_found(db, found, claim)
    if claim.handed_over and claim.received and claim.status == "approved":
        close_found(db, found, claim)
    notify(db, claim.applicant_id, "claim_" + action, found.report_id, claim.claim_id)
    if found.owner_id != claim.applicant_id:
        notify(db, found.owner_id, "claim_" + action, found.report_id, claim.claim_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "another claim already approved")
    return claim_view(db, claim, user)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.get("/claims/{claim_id}/messages")
def list_messages(claim_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    claim = get_claim(db, claim_id)
    if not claim_participant(db, claim, user):
        raise HTTPException(403, "not a claim participant")
    rows = db.scalars(select(ClaimMessage).where(ClaimMessage.claim_id == claim_id).order_by(ClaimMessage.message_id)).all()
    return {"items": [{"message_id": m.message_id, "sender_id": m.sender_id, "text": m.body,
                       "created_at": local_time(m.created_at)} for m in rows], "page": 1, "page_size": len(rows), "total": len(rows)}


@router.post("/claims/{claim_id}/messages", status_code=201)
def post_message(claim_id: int, data: MessageIn, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    claim = get_claim(db, claim_id)
    if not claim_participant(db, claim, user):
        raise HTTPException(403, "not a claim participant")
    if claim.status in {"withdrawn", "rejected", "completed"}:
        raise HTTPException(409, "claim is closed")
    row = ClaimMessage(claim_id=claim_id, sender_id=user.user_id, body=data.text)
    db.add(row)
    db.flush()
    found = get_report(db, claim.found_report_id)
    for uid in {claim.applicant_id, found.owner_id} - {user.user_id}:
        notify(db, uid, "claim_message", found.report_id, claim_id)
    db.commit()
    return {"message_id": row.message_id}


class ShareIn(BaseModel):
    action: Literal["share", "revoke"]
    kind: Literal["phone", "wechat"]
    value: str | None = Field(None, max_length=200)


@router.post("/claims/{claim_id}/contact-share")
def contact_share(claim_id: int, data: ShareIn, user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    claim = get_claim(db, claim_id)
    found = get_report(db, claim.found_report_id)
    if user.user_id not in {claim.applicant_id, found.owner_id}:
        raise HTTPException(403, "not a direct handover participant")
    if claim.status != "approved" or found.custody_status != "held_by_finder":
        raise HTTPException(409, "contact sharing not available")
    rows = db.scalars(select(ContactShare).where(ContactShare.claim_id == claim_id, ContactShare.owner_id == user.user_id,
                                                  ContactShare.kind == data.kind, ContactShare.revoked_at.is_(None))).all()
    for row in rows:
        row.revoked_at = datetime.now(timezone.utc)
    if data.action == "share":
        if not data.value:
            raise HTTPException(422, "value required")
        db.add(ContactShare(claim_id=claim_id, owner_id=user.user_id, kind=data.kind, value=data.value))
    db.commit()
    return {"action": data.action, "kind": data.kind}


@router.get("/me/notifications")
def my_notifications(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.user_id).order_by(Notification.notification_id.desc())).all()
    return {"items": [{"notification_id": n.notification_id, "event_type": n.event_type,
                       "report_id": n.report_id, "claim_id": n.claim_id,
                       "created_at": local_time(n.created_at)} for n in rows[(page-1)*page_size:page*page_size]],
            "page": page, "page_size": page_size, "total": len(rows)}
