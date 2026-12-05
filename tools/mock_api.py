"""临时假接口，只用来验收 A 端（登记页 + 提交 + 跳转）。

用法：
    python tools/mock_api.py            # 默认 8000
    python tools/mock_api.py 8010

它同时提供：
    - static/ 下的页面
    - GET  /api/places                 27 个地标
    - POST /api/reports                201 {"report_id": 101}；字段缺失 422
    - GET  /api/reports/{id}/matches   假候选（给结果页占位用）
    - GET  /results.html               C 的页面还没写时，返回一个占位页

真后端（B 的 app.py）一就绪就删掉这个文件。
"""

import json
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")
PLACES_FILE = os.path.join(STATIC, "data", "places.json")

with open(PLACES_FILE, "r", encoding="utf-8") as f:
    PLACES = json.load(f)

VALID_TYPES = {"lost", "found"}
VALID_CATEGORIES = {"bottle", "card", "electronics", "umbrella", "other"}
PLACE_IDS = {p["id"] for p in PLACES}
TIME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")

NEXT_ID = 101


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC, **kwargs)

    def log_message(self, fmt, *args):
        sys.stdout.write("  %s\n" % (fmt % args))

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/api/places":
            return self._send_json(200, PLACES)

        m = re.match(r"^/api/reports/(\d+)/matches$", path)
        if m:
            lost_id = int(m.group(1))
            return self._send_json(200, {
                "lost": {
                    "report_id": lost_id, "type": "lost", "category": "bottle",
                    "occurred_at": "2026-12-04T14:00:00+08:00",
                    "place_id": "library", "description": "黑色水杯"
                },
                "matches": [{
                    "report_id": 201, "type": "found", "category": "bottle",
                    "occurred_at": "2026-12-04T14:40:00+08:00",
                    "place_id": "library", "description": "黑色保温杯",
                    "distance_m": 0, "same_place": True, "minutes_after_loss": 40
                }]
            })

        if path == "/results.html" and not os.path.exists(os.path.join(STATIC, "results.html")):
            query = urlparse(self.path).query
            html = (
                "<!DOCTYPE html><meta charset='utf-8'><title>结果页占位</title>"
                "<body style='font-family:sans-serif;padding:40px'>"
                "<h1>结果页占位</h1>"
                "<p>C 的 <code>results.html</code> 还没写，这里只是证明跳转带对了参数。</p>"
                "<p>查询串：<code>%s</code></p>"
                "<p><a href='/'>返回登记页</a></p></body>"
            ) % query
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)

        return super().do_GET()

    def do_POST(self):
        global NEXT_ID
        path = urlparse(self.path).path
        if path != "/api/reports":
            return self._send_json(404, {"detail": "not found"})

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._send_json(422, {"detail": "请求体不是合法 JSON"})

        errors = []
        if data.get("type") not in VALID_TYPES:
            errors.append("type 无效")
        if data.get("category") not in VALID_CATEGORIES:
            errors.append("category 无效")
        if not TIME_PATTERN.match(str(data.get("occurred_at", ""))):
            errors.append("occurred_at 格式应为 YYYY-MM-DDTHH:mm:ss+08:00")
        if data.get("place_id") not in PLACE_IDS:
            errors.append("place_id 不存在")
        if errors:
            return self._send_json(422, {"detail": errors})

        report_id = NEXT_ID
        NEXT_ID += 1
        print("  收到登记: %s / %s / %s" % (data["type"], data["place_id"], data["occurred_at"]))
        return self._send_json(201, {"report_id": report_id})


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("假接口已启动: http://127.0.0.1:%d/" % port)
    print("打开 / 是登记页，按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
