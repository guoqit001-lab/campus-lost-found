import argparse
import os
from datetime import datetime

from sqlalchemy import inspect, select

from backend.db import Base, Desk, DeskStaff, Report, User, make_engine, make_session_factory


def main():
    parser = argparse.ArgumentParser(description="Initialize the PostgreSQL schema or demo data")
    parser.add_argument("command", choices=["init-db", "seed-demo"])
    args = parser.parse_args()
    engine = make_engine()
    inspector = inspect(engine)
    if inspector.has_table("reports"):
        existing = {column["name"] for column in inspector.get_columns("reports")}
        required = {column.name for column in Report.__table__.columns}
        missing = sorted(required - existing)
        if missing:
            raise SystemExit("Existing reports table is from an incompatible schema; use a new empty dev database. Missing: " + ", ".join(missing))
    Base.metadata.create_all(engine)
    if args.command == "init-db":
        print("Schema initialized")
        return
    if os.getenv("DEMO_MODE", "false").lower() != "true":
        raise SystemExit("seed-demo requires DEMO_MODE=true and a separate demo database")
    session = make_session_factory(engine)
    with session.begin() as db:
        if db.scalar(select(Report.report_id).limit(1)) is not None:
            print("Demo seed skipped: reports already exist")
            return
        finder = User(email="finder@example.edu", verified=True)
        owner = User(email="owner@example.edu", verified=True)
        worker = User(email="worker@example.edu", verified=True)
        stranger = User(email="stranger@example.edu", verified=True)
        db.add_all([finder, owner, worker, stranger])
        desk = Desk(name="模拟招领处（非真实值班点）", address="模拟地址", entrance_note="仅用于课程演示",
                    opening_hours="模拟开放时间", lng=114.362, lat=30.54)
        db.add(desk)
        db.flush()
        db.add(DeskStaff(desk_id=desk.desk_id, user_id=worker.user_id))
        for name, category, stamp, lng in [
            ("黑色水杯", "bottle", "2026-12-05T14:40:00+08:00", 114.362),
            ("带盖水杯", "bottle", "2026-12-05T14:30:00+08:00", 114.366),
            ("雨伞", "umbrella", "2026-12-05T14:10:00+08:00", 114.362),
        ]:
            db.add(Report(type="found", owner_id=finder.user_id, item_name=name, category=category, occurred_at=datetime.fromisoformat(stamp),
                          location_precision="point", location_name="模拟地点", lng=lng, lat=30.54,
                          custody_status="held_by_finder", description="模拟记录"))
        for lng in (114.362, 114.366):
            db.add(Report(type="lost", owner_id=owner.user_id, item_name="黑色水杯", category="bottle",
                          occurred_at=datetime.fromisoformat("2026-12-05T14:00:00+08:00"),
                          location_precision="point", location_name="模拟地点", lng=lng, lat=30.54,
                          description="模拟记录"))
    print("Demo seed inserted (all records are simulated)")


if __name__ == "__main__":
    main()
