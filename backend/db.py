import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, create_engine, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class Base(DeclarativeBase):
    pass


class Report(Base):
    __tablename__ = "reports"

    report_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"))
    type: Mapped[str] = mapped_column(String(8), nullable=False)
    item_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photo_key: Mapped[str | None] = mapped_column(String(128))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    noticed_missing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location_precision: Mapped[str] = mapped_column(String(8), nullable=False)
    location_name: Mapped[str | None] = mapped_column(String(120))
    lng: Mapped[float | None] = mapped_column(Float)
    lat: Mapped[float | None] = mapped_column(Float)
    radius_m: Mapped[float | None] = mapped_column(Float)
    location_note: Mapped[str | None] = mapped_column(Text)
    custody_status: Mapped[str | None] = mapped_column(String(24))
    report_status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    desk_id: Mapped[int | None] = mapped_column(ForeignKey("desks.desk_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Index("ix_reports_search", Report.type, Report.report_status, Report.category, Report.occurred_at)


class Desk(Base):
    __tablename__ = "desks"

    desk_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(String(240), nullable=False)
    entrance_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    opening_hours: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeskStaff(Base):
    __tablename__ = "desk_staff"
    desk_id: Mapped[int] = mapped_column(ForeignKey("desks.desk_id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), primary_key=True)


class EmailCode(Base):
    __tablename__ = "email_codes"
    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    found_report_id: Mapped[int] = mapped_column(ForeignKey("reports.report_id"), nullable=False)
    lost_report_id: Mapped[int | None] = mapped_column(ForeignKey("reports.report_id"))
    applicant_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending_review", nullable=False)
    handed_over: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    received: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Index("ux_claims_one_approved", Claim.found_report_id, unique=True,
      postgresql_where=text("status = 'approved'"), sqlite_where=text("status = 'approved'"))


class Deposit(Base):
    __tablename__ = "deposits"
    deposit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    found_report_id: Mapped[int] = mapped_column(ForeignKey("reports.report_id"), nullable=False)
    desk_id: Mapped[int] = mapped_column(ForeignKey("desks.desk_id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"))


class ClaimMessage(Base):
    __tablename__ = "claim_messages"
    message_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.claim_id"), nullable=False)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContactShare(Base):
    __tablename__ = "contact_shares"
    share_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.claim_id"), nullable=False)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    __tablename__ = "notifications"
    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("reports.report_id"))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.claim_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def make_engine(url: str | None = None):
    url = url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required (PostgreSQL connection URL)")
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
