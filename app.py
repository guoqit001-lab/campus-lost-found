"""B-module first integration slice: PostgreSQL reports, public search, matching and map config.

This is not the authenticated real-world pilot. Do not expose write APIs publicly until
accounts, permissions, CSRF protection and rate limits are implemented.
"""
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, FileResponse
import httpx
from fastapi.staticfiles import StaticFiles
import io
import uuid
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db import Base, Desk, Report, make_engine, make_session_factory
from backend.matching import edge_distance_m
from backend.schemas import ReportIn

app = FastAPI(title="校园失物招领 B 模块", version="0.1.0")
_engine = None
_sessions = None


def get_db():
    global _engine, _sessions
    if _sessions is None:
        _engine = make_engine()
        _sessions = make_session_factory(_engine)
    with _sessions() as db:
        yield db


def report_reader(request: Request, db: Session = Depends(get_db)):
    if (os.getenv("DEMO_MODE", "false").lower() == "true" and not request.cookies.get("campus_session")
            and request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}):
        return None
    from backend.auth import actor_from_request
    return actor_from_request(request, db)


def report_writer(request: Request, db: Session = Depends(get_db)):
    if (os.getenv("DEMO_MODE", "false").lower() == "true" and not request.cookies.get("campus_session")
            and request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}):
        return None
    from backend.auth import actor_from_request
    return actor_from_request(request, db, write=True)


def init_db():
    global _engine, _sessions
    if _engine is None:
        _engine = make_engine()
        _sessions = make_session_factory(_engine)
    Base.metadata.create_all(_engine)


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException):
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "conflict", 422: "validation_error"}.get(exc.status_code, "error")
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": str(exc.detail)}})


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": str(exc.errors()[0]["msg"])}})


def local_time(value):
    if value is None:
        return None
    if value.tzinfo is None:
        # SQLite 不保存时区，写入的就是北京时间墙上时间
        value = value.replace(tzinfo=timezone(timedelta(hours=8)))
    return value.astimezone(timezone(timedelta(hours=8))).isoformat()


PHOTO_DIR = Path(os.getenv("PHOTO_DIR", str(Path(__file__).resolve().parent / "data" / "photos")))
PHOTO_DIR.mkdir(parents=True, exist_ok=True)
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 30_000_000


def store_photo(data: bytes) -> str:
    """校验并重新编码照片：剥掉 EXIF、缩到 1600 以内、统一存 JPEG。返回存储键。"""
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "photo too large")
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ("JPEG", "PNG", "WEBP"):
                raise HTTPException(415, "unsupported photo format")
            if img.width * img.height > MAX_PHOTO_PIXELS:
                raise HTTPException(413, "photo too large")
            img.load()
            img = img.convert("RGB")
            img.thumbnail((1600, 1600))
            key = uuid.uuid4().hex + ".jpg"
            img.save(PHOTO_DIR / key, "JPEG", quality=85)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(415, "unsupported photo format")
    return key


def remove_photo_file(key):
    if not key:
        return
    try:
        (PHOTO_DIR / key).unlink(missing_ok=True)
    except Exception:
        pass


def public_location(report: Report):
    if report.location_precision == "unknown":
        return None
    if report.location_precision == "text":
        return {"label": "文字地点（详情不公开）", "lng": None, "lat": None, "radius_m": None}
    # For public browse, reduce precision to approximately a block, never emit private notes.
    return {"label": "位置约略", "lng": round(report.lng, 3), "lat": round(report.lat, 3), "radius_m": max(report.radius_m or 0, 100)}


def desk_public(desk: Desk | None):
    if desk is None or not desk.active:
        return None
    return {"desk_id": desk.desk_id, "name": desk.name, "address": desk.address,
            "entrance_note": desk.entrance_note, "opening_hours": desk.opening_hours,
            "lng": desk.lng, "lat": desk.lat}


def found_public(report: Report, desk=None, distance=None):
    return {"report_id": report.report_id, "item_name": report.item_name,
            "category": report.category, "description": report.description,
            "occurred_at": local_time(report.occurred_at), "custody_status": report.custody_status,
            "public_location": public_location(report),
            "photo_url": ("/api/found-reports/%d/photo" % report.report_id) if report.photo_key else None,
            "pickup_desk": desk_public(desk) if report.custody_status == "at_desk" else None,
            # 已申请交存但工作人员还没接收：给认领人一个预期地点，标注“尚未接收”
            "deposit_desk": desk_public(desk) if report.custody_status == "pending_deposit" else None,
            "distance_m": round(distance) if distance is not None else None}


def lost_view(report: Report):
    return {"report_id": report.report_id, "type": report.type, "item_name": report.item_name,
            "category": report.category, "description": report.description,
            "occurred_at": local_time(report.occurred_at), "last_seen_at": local_time(report.last_seen_at),
            "noticed_missing_at": local_time(report.noticed_missing_at),
            "report_status": report.report_status,
            "custody_status": report.custody_status,
            "location": {"name": report.location_name, "location_precision": report.location_precision,
                         "lng": report.lng, "lat": report.lat, "radius_m": report.radius_m,
                         "location_note": report.location_note}}


def owner_view(report: Report, desk=None):
    """「我的登记」用：两种类型统一结构，带完整地点与两个状态，不做公开投影。"""
    return {"report_id": report.report_id, "type": report.type,
            "item_name": report.item_name, "category": report.category,
            "description": report.description,
            "occurred_at": local_time(report.occurred_at),
            "last_seen_at": local_time(report.last_seen_at),
            "noticed_missing_at": local_time(report.noticed_missing_at),
            "report_status": report.report_status,
            "custody_status": report.custody_status,
            "desk": desk_public(desk),
            "photo_url": ("/api/reports/%d/photo" % report.report_id) if report.photo_key else None,
            "location": {"name": report.location_name, "location_precision": report.location_precision,
                         "lng": report.lng, "lat": report.lat,
                         "radius_m": report.radius_m, "location_note": report.location_note}}


def search_found(db: Session, *, category=None, q=None, found_after=None, found_before=None,
                 lng=None, lat=None, radius_m=None, desk_id=None, page=1, page_size=20):
    stmt = select(Report).where(Report.type == "found", Report.report_status == "active",
                                Report.custody_status != "returned")
    if category:
        stmt = stmt.where(Report.category == category)
    if q:
        token = f"%{q.replace('%', r'\%').replace('_', r'\_')}%"
        stmt = stmt.where((Report.item_name.ilike(token, escape="\\")) | (Report.description.ilike(token, escape="\\")))
    if found_after:
        stmt = stmt.where(Report.occurred_at >= found_after)
    if found_before:
        stmt = stmt.where(Report.occurred_at <= found_before)
    if desk_id is not None:
        stmt = stmt.where(Report.custody_status == "at_desk", Report.desk_id == desk_id)
    rows = db.scalars(stmt).all()
    candidates = []
    for report in rows:
        location = public_location(report)
        distance = None
        if lng is not None:
            if not location or location["lng"] is None:
                continue
            distance = edge_distance_m(lng, lat, location["lng"], location["lat"], location["radius_m"])
            if distance > radius_m:
                continue
        candidates.append((report, distance))
    if lng is not None:
        candidates.sort(key=lambda row: (row[1], -row[0].occurred_at.timestamp(), row[0].report_id))
    else:
        candidates.sort(key=lambda row: (-row[0].occurred_at.timestamp(), row[0].report_id))
    total = len(candidates)
    selected = candidates[(page - 1) * page_size:page * page_size]
    desk_ids = {row.desk_id for row, _ in selected if row.desk_id is not None}
    desks = {d.desk_id: d for d in db.scalars(select(Desk).where(Desk.desk_id.in_(desk_ids))).all()} if desk_ids else {}
    items = [found_public(row, desks.get(row.desk_id), distance) for row, distance in selected]
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@app.post("/api/reports", status_code=201)
def create_report(data: ReportIn, db: Session = Depends(get_db), actor=Depends(report_writer)):
    location = data.location
    row = Report(owner_id=actor.user_id if actor else None, type=data.type, item_name=data.item_name, category=data.category,
                 description=data.description, occurred_at=data.occurred_at,
                 last_seen_at=data.last_seen_at, noticed_missing_at=data.noticed_missing_at,
                 location_precision=location.location_precision, location_name=location.name,
                 lng=location.lng, lat=location.lat, radius_m=location.radius_m,
                 location_note=location.location_note,
                 custody_status="held_by_finder" if data.type == "found" else None)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"report_id": row.report_id}


@app.get("/api/found-reports")
def list_found(category: str | None = None, q: str | None = None,
               found_after: datetime | None = None, found_before: datetime | None = None,
               lng: float | None = Query(None, ge=-180, le=180), lat: float | None = Query(None, ge=-90, le=90),
               radius_m: float | None = Query(None, gt=0, le=5000), desk_id: int | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               db: Session = Depends(get_db)):
    if not category and not q:
        raise HTTPException(422, "category or q is required")
    if any(x is not None for x in (lng, lat, radius_m)) and not all(x is not None for x in (lng, lat, radius_m)):
        raise HTTPException(422, "lng, lat and radius_m must be provided together")
    for value in (found_after, found_before):
        if value and value.utcoffset() is None:
            raise HTTPException(422, "times must include a timezone offset")
    if found_after and found_before and found_after > found_before:
        raise HTTPException(422, "found_after must precede found_before")
    return search_found(db, category=category, q=q, found_after=found_after, found_before=found_before,
                        lng=lng, lat=lat, radius_m=radius_m, desk_id=desk_id, page=page, page_size=page_size)


@app.get("/api/found-reports/{report_id}")
def found_detail(report_id: int, db: Session = Depends(get_db)):
    row = db.get(Report, report_id)
    if row is None or row.type != "found" or row.report_status != "active" or row.custody_status == "returned":
        raise HTTPException(404, "found report not found")
    desk = db.get(Desk, row.desk_id) if row.desk_id else None
    return found_public(row, desk)


@app.get("/api/found-reports/{report_id}/photo")
def found_photo(report_id: int, db: Session = Depends(get_db)):
    row = db.get(Report, report_id)
    if row is None or row.type != "found" or row.report_status != "active" \
            or row.custody_status == "returned" or not row.photo_key:
        raise HTTPException(404, "photo not found")
    return FileResponse(PHOTO_DIR / row.photo_key)


@app.get("/api/reports/{lost_id}/matches")
def matches(lost_id: int, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
            db: Session = Depends(get_db), actor=Depends(report_reader)):
    lost = db.get(Report, lost_id)
    if lost is None or lost.type != "lost":
        raise HTTPException(404, "lost report not found")
    if actor is not None and lost.owner_id != actor.user_id:
        raise HTTPException(403, "not your lost report")
    loc = public_location(lost)
    # A time of merely noticing the loss is not a reliable earliest-found bound.
    after = lost.last_seen_at or lost.occurred_at
    filters = {"category": lost.category, "found_after": local_time(after),
               "lng": loc["lng"] if loc and loc["lng"] is not None else None,
               "lat": loc["lat"] if loc and loc["lat"] is not None else None,
               "radius_m": 300 if loc and loc["lng"] is not None else None}
    result = search_found(db, category=filters["category"], found_after=after,
                          lng=filters["lng"], lat=filters["lat"], radius_m=filters["radius_m"],
                          page=page, page_size=page_size)
    return {"lost": lost_view(lost), **result, "applied_filters": filters}


@app.get("/api/desks")
def list_desks(db: Session = Depends(get_db)):
    items = [desk_public(d) for d in db.scalars(select(Desk).where(Desk.active == True).order_by(Desk.desk_id)).all()]
    return {"items": items, "page": 1, "page_size": len(items), "total": len(items)}


@app.get("/api/map-config")
def map_config():
    return {"key": os.getenv("AMAP_WEB_KEY", ""), "service_host": "/_AMapService"}


@app.get("/_AMapService/{path:path}")
async def amap_proxy(path: str, request: Request):
    """Fixed-host read-only proxy for AMap JS API; security code never reaches the browser."""
    secret = os.getenv("AMAP_SECURITY_JS_CODE")
    if not secret:
        raise HTTPException(503, "AMap security code is not configured")
    if path.startswith("/") or ".." in path.split("/") or not path:
        raise HTTPException(404, "invalid AMap path")
    host = "https://webapi.amap.com" if path.startswith("v4/map/styles") else "https://restapi.amap.com"
    params = [(k, v) for k, v in request.query_params.multi_items() if k.lower() != "jscode"]
    params.append(("jscode", secret))
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            upstream = await client.get(f"{host}/{path}", params=params)
    except httpx.RequestError:
        raise HTTPException(502, "AMap upstream unavailable")
    headers = {"content-type": upstream.headers.get("content-type", "application/octet-stream")}
    return Response(content=upstream.content, status_code=upstream.status_code, headers=headers)


from backend.auth import router as auth_router
app.include_router(auth_router)
from backend.workflow import router as workflow_router
app.include_router(workflow_router)

static = Path(__file__).parent / "static"
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="static")
