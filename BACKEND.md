# B 模块：PostgreSQL API 实现

## 文档入口

- [B 模块开发思路](docs/B模块_开发思路.md)：职责边界、阶段顺序、状态机、文件组织和验收重点。
- [B 模块接口契约草案](docs/B模块_接口契约.md)：给 A/C 确认的字段、返回结构和后续接口。

本轮已把 B 负责的接口写入本地 B 分支，**没有连接远程 PostgreSQL，也没有与 A/C 联调或推送 GitHub**。以下命令供以后开始联调时使用。

已实现登记、公开拾物搜索、默认匹配、招领点列表、高德代理，以及邮箱验证码会话、CSRF、我的记录、交存、认领、核验、两种归还、站内消息、联系方式主动共享和通知的 API。正式使用前仍需 PostgreSQL 迁移与实际连接验证、SMTP 配置、请求限流、安全审查、部署 HTTPS 和三人联调；当前不能视为可上线的试点后端。

## 本地安装和连接

从仓库根目录运行（Python 3.11+）：

项目会自动读取根目录的 `.env`；它已被 `.gitignore` 排除。`.env.example` 仅用于展示字段，不能放真实密码。若本机已有 `.env`，不必再在命令行设置 `DATABASE_URL`。远程连接默认要求 TLS (`sslmode=require`)；如服务器未启用 TLS，优先配置 TLS 或 SSH 隧道，不建议改成明文连接。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DEMO_MODE = 'true'
.\.venv\Scripts\python -m backend.cli init-db
.\.venv\Scripts\python -m backend.cli seed-demo
.\.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

从截图可确认数据库名为 `LOST_FOUND`、用户名为 `lost_found`、端口为 `5432`；密码不可从截图读取，**不要**把密码提交到 Git。若密码含 `@`、`:`、`/` 等字符，要先做 URL 编码。确认数据库账号具有建表和增删改查权限。首次建表使用 `create_all`，后续变更应改用迁移工具，不能靠 `create_all` 升级已有表。

`/docs` 可查看实际接口。自动化测试使用临时 SQLite，仅验证接口和排序逻辑；**尚未对用户的远程 PostgreSQL 实例做连接或迁移验证**：

```powershell
.\.venv\Scripts\python -m pytest -q
```

不要在公网开启 `DEMO_MODE`。正式模式要求 `AUTH_PEPPER`、`ALLOWED_EMAIL_DOMAIN`、SMTP 与 HTTPS；浏览器从 `/api/me` 取得 CSRF Token，写请求传 `X-CSRF-Token`。**目前没有全局/IP 限流和正式迁移脚本**，上线前必须补齐。远程 PostgreSQL 应限制来源地址，使用专门应用账号和加密连接；切勿在公开仓库或聊天中粘贴密码。

## A、C 首轮接口

- `POST /api/reports` → `201 {"report_id":1}`。`type` 为 `lost`/`found`，`item_name` 和 `category` 必填。拾物须带时区的 `occurred_at` 和地点；遗失时间可以为空，地点可以为 `unknown`。
- `GET /api/reports/{lost_id}/matches` → `{lost, items, applied_filters, page, page_size, total}`。只有可靠的 `last_seen_at` 或 `occurred_at` 才作为时间下限；仅有 `noticed_missing_at` 时不设时间下限。已知坐标时默认搜索公开拾到位置周围 300 米；未知/文字地点时不设地点限制。
- `GET /api/found-reports?category=bottle`，可选 `q`、`found_after`、`found_before`、成组的 `lng/lat/radius_m`、`desk_id`、`page`、`page_size`。
- `GET /api/found-reports/{id}`，`GET /api/desks`，`GET /api/map-config`。
- 身份接口：`POST /api/auth/email/request-code`、`POST /api/auth/email/verify`、`POST /api/auth/logout`、`GET /api/me`。仅本机 `DEMO_MODE` 的验证码响应带 `demo_code`；正式环境须配置 SMTP。
- 记录/交接接口：`GET /api/me/reports`、`PATCH /api/reports/{id}`、三种交存操作、招领处队列、认领创建/查看/动作、消息、联系方式共享、本人通知。路径和请求字段详见 [接口契约](docs/B模块_接口契约.md) 与 `/docs`。
- 地图代理前缀 `/_AMapService`，需在进程环境设置 `AMAP_WEB_KEY`、`AMAP_SECURITY_JS_CODE`。Web Key 可返回给浏览器，安全密钥只在服务端追加到代理请求。

首轮登记样例：

```json
{"type":"lost","item_name":"黑色水杯","category":"bottle","occurred_at":"2026-12-05T14:00:00+08:00","location":{"location_precision":"point","name":"图书馆附近","lng":114.362,"lat":30.54}}
```

模拟数据中的两个遗失点分别靠近两条不同的水杯拾物记录，适合演示空间位置变化引起首选候选变化。所有种子数据均标注为模拟，不代表真实校区点位或真实招领处。
