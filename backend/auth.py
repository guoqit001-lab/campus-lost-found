"""Verified-email cookie sessions and CSRF checks for B-owned APIs."""
import hashlib
import hmac
import os
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import get_db
from backend.db import DeskStaff, EmailCode, LoginSession, User

router = APIRouter(prefix="/api")
COOKIE = "campus_session"


def now():
    return datetime.now(timezone.utc)


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def digest(value: str):
    pepper = os.getenv("AUTH_PEPPER")
    if not pepper and os.getenv("DEMO_MODE", "false").lower() != "true":
        raise RuntimeError("AUTH_PEPPER must be configured")
    return hmac.new((pepper or "local-demo-only").encode(), value.encode(), hashlib.sha256).hexdigest()


def actor_from_request(request: Request, db: Session, write: bool = False) -> User:
    token = request.cookies.get(COOKIE)
    session = db.get(LoginSession, digest(token)) if token else None
    if not session or aware(session.expires_at) <= now():
        raise HTTPException(401, "login required")
    user = db.get(User, session.user_id)
    if not user or not user.verified:
        raise HTTPException(401, "login required")
    request.state.login_session = session
    if write and not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), session.csrf_token):
        raise HTTPException(403, "invalid CSRF token")
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    return actor_from_request(request, db)


def csrf_user(request: Request, user: User = Depends(current_user)) -> User:
    token = request.headers.get("X-CSRF-Token", "")
    if not hmac.compare_digest(token, request.state.login_session.csrf_token):
        raise HTTPException(403, "invalid CSRF token")
    return user


def staff_at(db: Session, user_id: int, desk_id: int | None) -> bool:
    return desk_id is not None and db.get(DeskStaff, (desk_id, user_id)) is not None


class EmailRequest(BaseModel):
    email: EmailStr


class EmailVerify(EmailRequest):
    code: str


def send_code(email: str, code: str):
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        raise HTTPException(503, "email delivery is not configured")
    message = EmailMessage()
    message["To"], message["From"], message["Subject"] = email, sender, "校园失物招领登录验证码"
    message.set_content(f"验证码：{code}。10 分钟内有效；请勿转发。")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as server:
        server.starttls()
        if os.getenv("SMTP_USER"):
            server.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
        server.send_message(message)


@router.post("/auth/email/request-code")
def request_code(payload: EmailRequest, request: Request, db: Session = Depends(get_db)):
    email = str(payload.email).lower()
    allowed = os.getenv("ALLOWED_EMAIL_DOMAIN", "").strip().lower()
    if not allowed and os.getenv("DEMO_MODE", "false").lower() != "true":
        raise HTTPException(503, "ALLOWED_EMAIL_DOMAIN is not configured")
    if allowed and not email.endswith("@" + allowed):
        raise HTTPException(422, "email domain not allowed")
    existing = db.get(EmailCode, email)
    if existing and (now() - aware(existing.requested_at)).total_seconds() < 60:
        raise HTTPException(429, "please wait before requesting another code")
    code = f"{secrets.randbelow(1000000):06d}"
    demo = os.getenv("DEMO_MODE", "false").lower() == "true"
    if not demo:
        send_code(email, code)
    if existing:
        existing.code_hash, existing.expires_at, existing.requested_at, existing.attempts = digest(code), now() + timedelta(minutes=10), now(), 0
    else:
        db.add(EmailCode(email=email, code_hash=digest(code), expires_at=now() + timedelta(minutes=10), requested_at=now(), attempts=0))
    db.commit()
    result = {"message": "code sent"}
    local = request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}
    if demo and (local or os.getenv("ALLOW_REMOTE_DEMO_CODES", "false").lower() == "true"):
        result["demo_code"] = code
    return result


@router.post("/auth/email/verify")
def verify_code(payload: EmailVerify, response: Response, db: Session = Depends(get_db)):
    email = str(payload.email).lower()
    row = db.get(EmailCode, email)
    if not row or aware(row.expires_at) <= now() or row.attempts >= 5:
        raise HTTPException(401, "invalid or expired code")
    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, digest(payload.code)):
        db.commit()
        raise HTTPException(401, "invalid or expired code")
    db.delete(row)
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        user = User(email=email, verified=True)
        db.add(user)
        db.flush()
    raw = secrets.token_urlsafe(32)
    session = LoginSession(token_hash=digest(raw), user_id=user.user_id,
                           csrf_token=secrets.token_urlsafe(32), expires_at=now() + timedelta(days=7))
    db.add(session)
    db.commit()
    secure = os.getenv("COOKIE_SECURE", "true").lower() == "true"
    response.set_cookie(COOKIE, raw, httponly=True, secure=secure, samesite="lax", max_age=7 * 86400, path="/")
    return {"user_id": user.user_id}


@router.get("/me")
def me(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    desk_ids = list(db.scalars(select(DeskStaff.desk_id).where(DeskStaff.user_id == user.user_id)))
    return {"user_id": user.user_id, "roles": ["member"] + (["desk_staff"] if desk_ids else []),
            "desk_ids": desk_ids, "csrf_token": request.state.login_session.csrf_token}


@router.post("/auth/logout")
def logout(request: Request, response: Response, _user: User = Depends(csrf_user), db: Session = Depends(get_db)):
    db.delete(request.state.login_session)
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"message": "logged out"}
