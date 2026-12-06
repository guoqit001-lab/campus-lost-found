# B 模块：PostgreSQL 首轮联调

## 文档入口

- [B 模块开发思路](docs/B模块_开发思路.md)：职责边界、阶段顺序、状态机、文件组织和验收重点。
- [B 模块接口契约草案](docs/B模块_接口契约.md)：给 A/C 确认的字段、返回结构和后续接口。

本轮仅整理 B 模块文档与文件组织，**不进行远程数据库连接、初始化或联调运行**。以下命令供以后开始联调时使用。

此目录目前实现**登记、公开拾物搜索、默认匹配、招领点列表和高德代理**，用于三人第一轮联调。附件中的登录、认领、交存、归还、消息、通知等真实试点功能**尚未实现**，不可当作已完成的试点后端。私有遗失记录和写接口仅在 `DEMO_MODE=true` 时开放，且该模式只能在本机运行。

## 本地安装和连接

从仓库根目录运行（Python 3.11+）：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL = 'postgresql+psycopg://lost_found:你的密码@你的主机:5432/LOST_FOUND'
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

不要在公网开启 `DEMO_MODE`。真实试点必须先实现账号、授权、CSRF、限流及审核流程。远程 PostgreSQL 应限制来源地址，使用专门应用账号和加密连接；切勿在公开仓库或聊天中粘贴密码。

## A、C 首轮接口

- `POST /api/reports` → `201 {"report_id":1}`。`type` 为 `lost`/`found`，`item_name` 和 `category` 必填。拾物须带时区的 `occurred_at` 和地点；遗失时间可以为空，地点可以为 `unknown`。
- `GET /api/reports/{lost_id}/matches` → `{lost, items, applied_filters, page, page_size, total}`。只有可靠的 `last_seen_at` 或 `occurred_at` 才作为时间下限；仅有 `noticed_missing_at` 时不设时间下限。已知坐标时默认搜索公开拾到位置周围 300 米；未知/文字地点时不设地点限制。
- `GET /api/found-reports?category=bottle`，可选 `q`、`found_after`、`found_before`、成组的 `lng/lat/radius_m`、`desk_id`、`page`、`page_size`。
- `GET /api/found-reports/{id}`，`GET /api/desks`，`GET /api/map-config`。
- 地图代理前缀 `/_AMapService`，需在进程环境设置 `AMAP_WEB_KEY`、`AMAP_SECURITY_JS_CODE`。Web Key 可返回给浏览器，安全密钥只在服务端追加到代理请求。

首轮登记样例：

```json
{"type":"lost","item_name":"黑色水杯","category":"bottle","occurred_at":"2026-12-05T14:00:00+08:00","location":{"location_precision":"point","name":"图书馆附近","lng":114.362,"lat":30.54}}
```

模拟数据中的两个遗失点分别靠近两条不同的水杯拾物记录，适合演示空间位置变化引起首选候选变化。所有种子数据均标注为模拟，不代表真实校区点位或真实招领处。
