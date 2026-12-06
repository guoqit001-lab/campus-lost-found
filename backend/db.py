import os
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Report(Base):
    __tablename__ = "reports"

    report_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(8), nullable=False)
    item_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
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


def make_engine(url: str | None = None):
    url = url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required (PostgreSQL connection URL)")
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
