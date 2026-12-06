import argparse
from datetime import datetime

from sqlalchemy import select

from backend.db import Base, Desk, Report, make_engine, make_session_factory


def main():
    parser = argparse.ArgumentParser(description="Initialize the PostgreSQL schema or demo data")
    parser.add_argument("command", choices=["init-db", "seed-demo"])
    args = parser.parse_args()
    engine = make_engine()
    Base.metadata.create_all(engine)
    if args.command == "init-db":
        print("Schema initialized")
        return
    session = make_session_factory(engine)
    with session.begin() as db:
        if db.scalar(select(Report.report_id).limit(1)) is not None:
            print("Demo seed skipped: reports already exist")
            return
        db.add(Desk(name="模拟招领处（非真实值班点）", address="模拟地址", entrance_note="仅用于课程演示",
                    opening_hours="模拟开放时间", lng=114.362, lat=30.54))
        for name, category, stamp, lng in [
            ("黑色水杯", "bottle", "2026-12-05T14:40:00+08:00", 114.362),
            ("带盖水杯", "bottle", "2026-12-05T14:30:00+08:00", 114.366),
            ("雨伞", "umbrella", "2026-12-05T14:10:00+08:00", 114.362),
        ]:
            db.add(Report(type="found", item_name=name, category=category, occurred_at=datetime.fromisoformat(stamp),
                          location_precision="point", location_name="模拟地点", lng=lng, lat=30.54,
                          custody_status="held_by_finder", description="模拟记录"))
        for lng in (114.362, 114.366):
            db.add(Report(type="lost", item_name="黑色水杯", category="bottle",
                          occurred_at=datetime.fromisoformat("2026-12-05T14:00:00+08:00"),
                          location_precision="point", location_name="模拟地点", lng=lng, lat=30.54,
                          description="模拟记录"))
    print("Demo seed inserted (all records are simulated)")


if __name__ == "__main__":
    main()
