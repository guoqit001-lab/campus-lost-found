"""临时假接口，用于在没有 B 的后端时验收 A 端（V4）。

用法：
    python tools/mock_api.py            # 默认 8000
    python tools/mock_api.py 8010

提供：
    POST /api/auth/email/request-code   验证码固定 123456
    POST /api/auth/email/verify         写入会话 Cookie
    POST /api/auth/logout
    GET  /api/me                        用户、角色、csrf_token
    GET  /api/map-config                key 为空 -> 前端降级为文字模式
    POST /api/reports                   201 {"report_id": N}
    GET  /api/me/reports                {"items":[...],...}
    PATCH /api/reports/{id}             {"report_status":"closed|withdrawn"|"active"}
    GET  /api/desks
    POST /api/reports/{id}/deposit-request / cancel-deposit
    GET  /api/reports/{id}/matches      占位候选
    GET  /results.html                  占位结果页
"""

import json
import os
import re
import secrets
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")

with open(os.path.join(STATIC, "data", "places.json"), "r", encoding="utf-8") as f:
    PLACES = json.load(f)

VALID_TYPES = {"lost", "found"}
VALID_CATEGORIES = {"bottle", "card", "electronics", "umbrella", "bag", "other"}
VALID_PRECISION = {"point", "area", "text", "unknown"}
VALID_REPORT_STATUS = {"withdrawn", "closed"}
FIXED_CODE = "123456"

TIME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")

DESKS = [
    {"desk_id": 1, "name": "保卫处值班室（东门）", "address": "东门内侧 10 米",
     "entrance_note": "进门右手第一间", "opening_hours": "周一至周五 08:00-18:00",
     "lng": 114.3603, "lat": 30.5276},
    {"desk_id": 2, "name": "宿管中心（3舍一楼）", "address": "3 舍一楼大厅",
     "entrance_note": "3 舍东侧门", "opening_hours": "每天 09:00-21:00",
     "lng": 114.3582, "lat": 30.5284},
]

SESSIONS = {}
NEXT_ID = 104

REPORTS = [
    {
        "report_id": 101, "type": "lost", "owner_email": "owner@whu.edu.cn",
        "item_name": "黑色保温杯", "category": "bottle", "description": "黑色杯身",
        "report_status": "active", "noticed_missing_at": "2026-12-05T14:00:00+08:00",
        "public_location": {"label": "图书馆东门", "lng": 114.3603, "lat": 30.5276, "radius_m": None},
    },
    {
        "report_id": 201, "type": "found", "owner_email": "finder@whu.edu.cn",
        "item_name": "白色无线耳机", "category": "electronics", "description": "白色充电盒",
        "report_status": "active", "occurred_at": "2026-12-05T16:00:00+08:00",
        "custody_status": "held_by_finder", "desk_id": None,
        "public_location": {"label": "实验楼", "lng": 114.3598, "lat": 30.5281, "radius_m": None},
    },
    {
        "report_id": 202, "type": "found", "owner_email": "finder@whu.edu.cn",
        "item_name": "蓝色折叠伞", "category": "umbrella", "description": "蓝色，普通折叠伞",
        "report_status": "active", "occurred_at": "2026-12-04T19:00:00+08:00",
        "custody_status": "held_by_finder", "desk_id": None,
        "public_location": {"label": "食堂门口", "lng": 114.3611, "lat": 30.5261, "radius_m": 150},
    },
]


def error_payload(code, message):
    return {"error": {"code": code, "message": message}}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC, **kwargs)

    def log_message(self, fmt, *args):
        sys.stdout.write("  %s\n" % (fmt % args))

    # ---------- 基础 ----------

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    def _session(self):
        cookie = self.headers.get("Cookie") or ""
        m = re.search(r"session=([A-Za-z0-9_-]+)", cookie)
        if not m:
            return None
        return SESSIONS.get(m.group(1))

    def _require_user(self):
        session = self._session()
        if session is None:
            self._send_json(401, error_payload("unauthorized", "请先登录"))
            return None
        return session

    def _require_csrf(self, session):
        if self.headers.get("X-CSRF-Token") != session["csrf"]:
            self._send_json(403, error_payload("csrf_failed", "CSRF 校验失败"))
            return False
        return True

    # ---------- GET ----------

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/api/me":
            session = self._session()
            if session is None:
                return self._send_json(401, error_payload("unauthorized", "请先登录"))
            return self._send_json(200, {
                "user_id": session["user_id"],
                "email": session["email"],
                "roles": ["member"],
                "desk_ids": [],
                "csrf_token": session["csrf"],
            })

        if path == "/api/map-config":
            return self._send_json(200, {"key": "", "service_host": "/_AMapService"})

        if path == "/api/places":
            return self._send_json(200, {"items": PLACES})

        if path == "/api/desks":
            return self._send_json(200, {"items": DESKS})

        if path == "/api/me/reports":
            session = self._require_user()
            if session is None:
                return
            items = [r for r in REPORTS if r.get("owner_email") == session["email"]]
            return self._send_json(200, {"items": items, "page": 1, "page_size": 20, "total": len(items)})

        m = re.match(r"^/api/reports/(\d+)/matches$", path)
        if m:
            lost_id = int(m.group(1))
            return self._send_json(200, {
                "lost": {"report_id": lost_id, "type": "lost", "item_name": "黑色保温杯"},
                "items": [{
                    "report_id": 201, "item_name": "白色无线耳机", "category": "electronics",
                    "occurred_at": "2026-12-05T16:00:00+08:00",
                    "custody_status": "held_by_finder",
                    "public_location": {"label": "实验楼", "lng": 114.3598, "lat": 30.5281, "radius_m": None},
                    "pickup_desk": None, "distance_m": 62,
                }],
                "applied_filters": {}, "page": 1, "page_size": 20, "total": 1,
            })

        if path == "/results.html" and not os.path.exists(os.path.join(STATIC, "results.html")):
            query = urlparse(self.path).query
            html = (
                "<!DOCTYPE html><meta charset='utf-8'><title>结果页占位</title>"
                "<body style='font-family:sans-serif;padding:40px'>"
                "<h1>结果页占位</h1><p>C 的 results.html 还没写。</p>"
                "<p>查询串：<code>%s</code></p><p><a href='/'>返回登记页</a></p></body>"
            ) % query
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)

        return super().do_GET()

    # ---------- POST ----------

    def do_POST(self):
        global NEXT_ID
        path = urlparse(self.path).path

        if path == "/api/auth/email/request-code":
            data = self._read_json() or {}
            email = str(data.get("email", "")).strip()
            if "@" not in email:
                return self._send_json(422, error_payload("validation_error", "邮箱格式不正确"))
            print("  发送验证码到 %s：%s" % (email, FIXED_CODE))
            return self._send_json(200, {"message": "code sent", "demo_code": FIXED_CODE})

        if path == "/api/auth/email/verify":
            data = self._read_json() or {}
            email = str(data.get("email", "")).strip()
            code = str(data.get("code", "")).strip()
            if code != FIXED_CODE:
                return self._send_json(401, error_payload("invalid_code", "验证码无效"))
            token = secrets.token_urlsafe(16)
            csrf = secrets.token_urlsafe(16)
            SESSIONS[token] = {"user_id": len(SESSIONS) + 1, "email": email, "csrf": csrf}
            body = json.dumps({"user_id": len(SESSIONS), "email": email}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", "session=%s; Path=/; HttpOnly; SameSite=Lax" % token)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)

        if path == "/api/auth/logout":
            session = self._session()
            if session:
                for key, value in list(SESSIONS.items()):
                    if value is session:
                        del SESSIONS[key]
            self.send_response(200)
            self.send_header("Set-Cookie", "session=; Path=/; Max-Age=0")
            self.send_header("Content-Length", "2")
            self.end_headers()
            return self.wfile.write(b"{}")

        if path == "/api/reports":
            return self._create_report()

        m = re.match(r"^/api/reports/(\d+)/deposit-request$", path)
        if m:
            return self._deposit(int(m.group(1)))

        m = re.match(r"^/api/reports/(\d+)/cancel-deposit$", path)
        if m:
            return self._cancel_deposit(int(m.group(1)))

        return self._send_json(404, error_payload("not_found", "接口不存在"))

    def _find(self, report_id):
        for item in REPORTS:
            if item["report_id"] == report_id:
                return item
        return None

    def _deposit(self, report_id):
        session = self._require_user()
        if session is None:
            return
        if not self._require_csrf(session):
            return
        data = self._read_json() or {}
        desk_id = data.get("desk_id")
        item = self._find(report_id)
        if item is None:
            return self._send_json(404, error_payload("not_found", "记录不存在"))
        if not any(d["desk_id"] == desk_id for d in DESKS):
            return self._send_json(422, error_payload("validation_error", "招领处不存在"))
        item["custody_status"] = "pending_deposit"
        item["desk_id"] = desk_id
        return self._send_json(200, {
            "report_id": report_id, "desk_id": desk_id, "custody_status": "pending_deposit"
        })

    def _cancel_deposit(self, report_id):
        session = self._require_user()
        if session is None:
            return
        if not self._require_csrf(session):
            return
        item = self._find(report_id)
        if item is None:
            return self._send_json(404, error_payload("not_found", "记录不存在"))
        item["custody_status"] = "held_by_finder"
        item["desk_id"] = None
        return self._send_json(200, {
            "report_id": report_id, "desk_id": None, "custody_status": "held_by_finder"
        })

    def _create_report(self):
        global NEXT_ID
        session = self._require_user()
        if session is None:
            return
        if not self._require_csrf(session):
            return

        data = self._read_json()
        if data is None:
            return self._send_json(422, error_payload("validation_error", "请求体不是合法 JSON"))

        errors = []
        if data.get("type") not in VALID_TYPES:
            errors.append("type 无效")
        if not str(data.get("item_name", "")).strip():
            errors.append("item_name 必填")
        if data.get("category") not in VALID_CATEGORIES:
            errors.append("category 无效")

        loc = data.get("location") or {}
        precision = loc.get("location_precision")
        if precision not in VALID_PRECISION:
            errors.append("location_precision 无效")
        elif precision in ("point", "area"):
            if not isinstance(loc.get("lng"), (int, float)) or not isinstance(loc.get("lat"), (int, float)):
                errors.append("point/area 需要有效经纬度")
        elif precision == "text" and not str(loc.get("location_note", "")).strip():
            errors.append("text 需要 location_note")
        elif precision == "unknown" and data.get("type") == "found":
            errors.append("拾物记录不能是「不知道在哪」")

        if data.get("type") == "found" and not TIME_PATTERN.match(str(data.get("occurred_at", ""))):
            errors.append("拾物需要 occurred_at")

        if errors:
            return self._send_json(422, error_payload("validation_error", "；".join(errors)))

        report_id = NEXT_ID
        NEXT_ID += 1

        item = {
            "report_id": report_id,
            "type": data["type"],
            "owner_email": session["email"],
            "item_name": data["item_name"].strip(),
            "category": data["category"],
            "description": data.get("description", ""),
            "report_status": "active",
            "public_location": {
                "label": loc.get("name") or loc.get("location_note") or "未命名地点",
                "lng": loc.get("lng"),
                "lat": loc.get("lat"),
                "radius_m": loc.get("radius_m"),
            },
        }
        if data["type"] == "found":
            item["occurred_at"] = data["occurred_at"]
            item["custody_status"] = "held_by_finder"
            item["desk_id"] = None
        else:
            for key in ("last_seen_at", "noticed_missing_at", "occurred_at"):
                if data.get(key):
                    item[key] = data[key]

        REPORTS.insert(0, item)
        print("  登记 #%d %s %s" % (report_id, data["type"], item["item_name"]))
        return self._send_json(201, {"report_id": report_id})

    # ---------- PATCH ----------

    def do_PATCH(self):
        path = urlparse(self.path).path
        m = re.match(r"^/api/reports/(\d+)$", path)
        if not m:
            return self._send_json(404, error_payload("not_found", "接口不存在"))

        session = self._require_user()
        if session is None:
            return
        if not self._require_csrf(session):
            return

        item = self._find(int(m.group(1)))
        if item is None:
            return self._send_json(404, error_payload("not_found", "记录不存在"))
        if item.get("owner_email") != session["email"]:
            return self._send_json(403, error_payload("forbidden", "无权修改这条记录"))

        data = self._read_json() or {}
        status = data.get("report_status") or data.get("status")
        if status not in VALID_REPORT_STATUS:
            return self._send_json(422, error_payload("validation_error", "report_status 无效"))
        if status == "closed" and item.get("type") != "lost":
            return self._send_json(422, error_payload("validation_error", "only lost reports can be closed by owner"))

        item["report_status"] = status
        return self._send_json(200, item)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("假接口已启动: http://127.0.0.1:%d/" % port)
    print("验证码固定 %s；登录页 /login.html" % FIXED_CODE)
    print("按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
