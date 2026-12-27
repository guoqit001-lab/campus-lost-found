# A 端说明（V4 版）

按《实际应用方案》第二版实现：登录、登记、我的登记、交存申请。

## 页面

| 页面 | 文件 | 做什么 |
|---|---|---|
| 登录 | `static/login.html` + `login.js` | 校园邮箱 + 验证码，成功后回跳 `next` |
| 登记 | `static/index.html` + `register.js` + `register.css` | 遗失/拾物登记，四种地点模式 |
| 我的登记 | `static/my-reports.html` + `my-reports.js` | 列表、已找回、撤回、交存与撤销交存 |
| 校区数据 | `static/data/campus.json` | 地图中心点、缩放、是否模拟 |

## 登录与 CSRF

1. 页面加载先 `GET /api/me`；
2. 未登录：显示黄色提示条，提交时 401 自动跳 `/login.html?next=当前页`；
3. 登录：`POST /api/auth/email/request-code` → `POST /api/auth/email/verify`，B 写会话 Cookie；
4. 写请求统一带 `X-CSRF-Token`，值来自 `/api/me` 的 `csrf_token`。

假接口的验证码固定 `123456`，登录页会直接提示。

## 登记提交的数据

```json
{
  "type": "lost",
  "item_name": "黑色保温杯",
  "category": "bottle",
  "description": "黑色杯身",
  "last_seen_at": "2026-12-05T12:30:00+08:00",
  "noticed_missing_at": "2026-12-05T14:00:00+08:00",
  "location": {
    "name": "图书馆东门",
    "lng": 114.362,
    "lat": 30.54,
    "location_precision": "area",
    "radius_m": 150
  }
}
```

- 拾物用 `occurred_at`（必填），遗失用 `last_seen_at` / `noticed_missing_at`（可空）。
- 类别：`bottle / card / electronics / umbrella / bag / other`（服务器不校验枚举，但前端只给这六个）。
- 地点四态：`point / area / text / unknown`，`unknown` 只有遗失可用。
- 拾物可选一张照片：先 `POST /api/reports` 拿到 `report_id`，再用 `PUT /api/reports/{id}/photo` 上传（`multipart/form-data`，字段名 `file`）。照片失败不影响登记，页面提供「重试上传」和「跳过照片」。`post` 里不传照片字段。

**字段以服务器 `/docs` 为准**：目前 `ReportIn` 没有「核验特征」字段，所以 A 端不提交它；`ReportPatch.report_status` 目前接受 `"withdrawn"` 和 `"closed"`（后者需 B 应用补丁），所以「我的登记」同时提供「已找回」和「撤回」。

## 依赖的接口

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/me` | 用户、角色、`csrf_token` |
| POST | `/api/auth/email/request-code`、`/verify`、`/logout` | 登录 |
| POST | `/api/reports` | 登记 |
| GET | `/api/me/reports` | 我的登记 |
| PATCH | `/api/reports/{id}` | `report_status` = `withdrawn`（撤回）/ `closed`（已找回） |
| GET | `/api/desks` | 招领处列表 |
| POST | `/api/reports/{id}/deposit-request`、`/cancel-deposit` | 交存与撤销 |
| PUT / DELETE | `/api/reports/{id}/photo` | 上传 / 替换 / 移除拾物照片 |
| GET | `/api/reports/{id}/photo` | 登记人专用照片地址 |
| GET | `/api/map-config` | 高德 key 与代理地址 |

状态枚举：`custody_status = held_by_finder / pending_deposit / at_desk / returned`；`report_status = active / withdrawn / closed`，未打补丁的服务器只允许 PATCH 成 `withdrawn`。

错误响应：服务器统一返回 `{"error":{"code","message"}}`（实测 401/422 均如此），页面优先展示 `message`；拿不到时按状态码给中文兜底（422 必填项、403 无权限、409 状态冲突、404 不存在）。

## 本地验收

```powershell
cd D:\团队\campus-lost-found
python tools\mock_api.py
```

1. 打开 `http://127.0.0.1:8000/`，会看到未登录提示
2. 点「登录」→ 填任意校园邮箱 → 发验证码 → 输 `123456`
3. 回登记页，填物品、选类别；地图因 key 为空会自动降级为「只记得文字」
4. 提交遗失 → 跳 `/results.html?lost_id=104`（占位页）
5. 打开「我的登记」→ 遗失记录可「已找回」或「撤回」；拾物记录可「交到招领处」「撤销交存」「撤回」

## 已验证

```
register.js / my-reports.js / login.js 语法通过
POST /api/me 未登录 -> 401
request-code -> 200，verify -> 200，/api/me -> 200 带 csrf
POST /api/reports 无 CSRF -> 403
POST /api/reports 带 CSRF -> 201
GET /api/me/reports -> 只返回本人记录
PATCH 他人记录 -> 403
deposit-request / cancel-deposit -> 200，状态在 pending_deposit 与 held_by_finder 之间切换
```

## 还没做的

- 演示数据 `static/data/demo-reports.json` 仍是 V2 结构，没迁到 V4。
- 地点搜索联想未做；照片已支持单张（格式/大小校验、EXIF 剥离在服务端），多图未做。
- `static/register/` 目录拆分没做，JS/CSS 暂时平铺在 `static/` 下。
