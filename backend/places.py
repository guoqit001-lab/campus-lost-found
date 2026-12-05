"""地点（places）的 CRUD 接口。

B 的 app.py 里加两行即可：
    from backend.places import router as places_router, init_places
    app.include_router(places_router)
    init_places()

数据库默认在仓库根目录 app.db，可用环境变量 APP_DB 覆盖。
"""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DB_PATH = os.environ.get("APP_DB", os.path.join(ROOT_DIR, "app.db"))
SEED_PATH = os.path.join(ROOT_DIR, "static", "data", "places.json")

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")

router = APIRouter(prefix="/api/places", tags=["places"])


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_places():
    """建表；表为空时从 static/data/places.json 导入种子数据。"""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS places (
                id         TEXT PRIMARY KEY,
                name       TEXT NOT NULL,
                lng        REAL NOT NULL,
                lat        REAL NOT NULL,
                active     INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
            """
        )
        if conn.execute("SELECT COUNT(*) FROM places").fetchone()[0] > 0:
            return
        if not os.path.exists(SEED_PATH):
            return
        with open(SEED_PATH, "r", encoding="utf-8") as f:
            rows = json.load(f)
        now = _now()
        conn.executemany(
            "INSERT INTO places (id, name, lng, lat, active, updated_at) VALUES (?, ?, ?, ?, 1, ?)",
            [(r["id"], r["name"], float(r["lng"]), float(r["lat"]), now) for r in rows],
        )


def _row_to_dict(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "lng": row["lng"],
        "lat": row["lat"],
        "active": bool(row["active"]),
    }


def _check_admin(request: Request):
    """设置了 ADMIN_TOKEN 就必须带对请求头；没设置则放行（课程项目默认）。"""
    token = os.environ.get("ADMIN_TOKEN", "")
    if not token:
        return
    if request.headers.get("x-admin-token") != token:
        raise HTTPException(status_code=401, detail="管理令牌无效")


class PlaceCreate(BaseModel):
    id: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=1, max_length=40)
    lng: float
    lat: float

    @field_validator("id")
    @classmethod
    def check_id(cls, v):
        if not ID_PATTERN.match(v):
            raise ValueError("id 只能用小写字母、数字和短横线，2-32 位")
        return v

    @field_validator("lng")
    @classmethod
    def check_lng(cls, v):
        if not -180 <= v <= 180:
            raise ValueError("经度超出范围")
        return v

    @field_validator("lat")
    @classmethod
    def check_lat(cls, v):
        if not -90 <= v <= 90:
            raise ValueError("纬度超出范围")
        return v


class PlaceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=40)
    lng: Optional[float] = None
    lat: Optional[float] = None
    active: Optional[bool] = None

    @field_validator("lng")
    @classmethod
    def check_lng(cls, v):
        if v is not None and not -180 <= v <= 180:
            raise ValueError("经度超出范围")
        return v

    @field_validator("lat")
    @classmethod
    def check_lat(cls, v):
        if v is not None and not -90 <= v <= 90:
            raise ValueError("纬度超出范围")
        return v


@router.get("")
def list_places(include_inactive: bool = False):
    sql = "SELECT * FROM places"
    if not include_inactive:
        sql += " WHERE active = 1"
    sql += " ORDER BY rowid"
    with get_conn() as conn:
        return [_row_to_dict(r) for r in conn.execute(sql).fetchall()]


@router.get("/{place_id}")
def get_place(place_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="地点不存在")
    return _row_to_dict(row)


@router.post("", status_code=201)
def create_place(place: PlaceCreate, request: Request):
    _check_admin(request)
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM places WHERE id = ?", (place.id,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="id 已存在")
        conn.execute(
            "INSERT INTO places (id, name, lng, lat, active, updated_at) VALUES (?, ?, ?, ?, 1, ?)",
            (place.id, place.name, place.lng, place.lat, _now()),
        )
        row = conn.execute("SELECT * FROM places WHERE id = ?", (place.id,)).fetchone()
    return _row_to_dict(row)


@router.put("/{place_id}")
def update_place(place_id: str, patch: PlaceUpdate, request: Request):
    _check_admin(request)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="地点不存在")

        name = patch.name if patch.name is not None else row["name"]
        lng = patch.lng if patch.lng is not None else row["lng"]
        lat = patch.lat if patch.lat is not None else row["lat"]
        active = 1 if (patch.active if patch.active is not None else bool(row["active"])) else 0

        conn.execute(
            "UPDATE places SET name = ?, lng = ?, lat = ?, active = ?, updated_at = ? WHERE id = ?",
            (name, lng, lat, active, _now(), place_id),
        )
        row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
    return _row_to_dict(row)


@router.delete("/{place_id}")
def delete_place(place_id: str, request: Request):
    _check_admin(request)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM places WHERE id = ?", (place_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="地点不存在")
        conn.execute("UPDATE places SET active = 0, updated_at = ? WHERE id = ?", (_now(), place_id))
    return {"id": place_id, "active": False}
