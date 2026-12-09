# C 分支联调与验收

本分支按《校园失物招领系统｜实际应用方案与开工说明》实现查询、认领和招领处前端。三方文件放进同一份工作副本，由 B 的 FastAPI 同源提供。

| 入口 | 操作 |
| --- | --- |
| `/results.html` | 公开搜拾物、地图查看拾到位置、查看详情和发起认领 |
| `/results.html?lost_id=101` | A 提交遗失登记后的入口。读取本人的遗失记录、默认筛选和候选 |
| `/claims/index.html` | 查看本人认领和通知。认领详情可附 `?claim_id=301` |
| `/desk/index.html` | 在账号负责的招领处查看待接收、待核验和待领取，可确认实物接收，并进入认领单核验与交付 |

## 接口对接

- A 的 `/login.html` 识别 `next`，登录后返回发起登录的 C 页面。登记提交仍用 `report_id` 跳转，通知可以打开 A 的 `/my-reports.html`。
- C 读 `items`、`applied_filters` 和统一分页。默认匹配由 B 选择时间和地点条件，用户按需关闭。C 按服务端顺序展示，公开拾物地图只用 `public_location`，招领处领取信息使用 `pickup_desk`。
- 认领动作由 B 的 `available_actions` 控制，写请求用 `GET /api/me` 返回的 CSRF Token。队列和认领材料仍由 B 验证角色及归属。当前 B 在点对点认领已批准且仍由拾取者保管时允许共享和撤回联系方式。如需要在归还后也能撤回，B 需同步开放对应动作。
- A、C 共用 `/api/map-config`。C 从 A 的 `/data/campus.json` 读取初始中心和缩放。上线或真实底图验收时，由 B 设置 `AMAP_WEB_KEY` 和 `AMAP_SECURITY_JS_CODE`，并通过同源 `/_AMapService` 代理。地图加载失败时，公开列表和搜索照常可用。[高德代理说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)

## 验收流程

1. 从 A 的登记页提交一条地点未知的遗失记录。确认 C 自动跳转，只有发现不见的时间时默认关闭时间筛选。再用已知地点和最后持有时间打开结果页，确认默认显示 300 米搜索圈，可分别取消地点和时间限制。文字地点保留在列表。
2. 失主从拾物详情发起认领。拾取者从「我的认领」打开详情，请失主补证再批准。双方使用消息与主动共享联系信息，分别确认交出与收到。用无关账号打开认领或读取消息，应被拒绝。
3. 用拾取者身份申请交存。待交存时公开页只展示保管状态。值班人员确认已收到实物后，公开详情显示已交存、领取地址与时间。工作人员在队列进入认领单，批准后从待领取队列确认现场交付。两个场景中已归还物品退出公开搜索。

## 浏览器回归

先在独立演示库按 B 的说明安装依赖、初始化并运行 `python -m backend.cli seed-demo`，本机运行时开启 `DEMO_MODE`。把 A、C 的静态文件放到该服务的 `static/` 下，设置一个测试用 `AMAP_WEB_KEY`，启动 B 的服务。测试会用 B 的 `owner@example.edu`、`finder@example.edu`、`worker@example.edu` 和 `stranger@example.edu` 四个演示身份创建记录。

装有 Playwright 和 Chromium 时可运行 `node --test tests/c-results.test.cjs`。可通过 `CAMPUS_TEST_BASE_URL` 指定服务地址，或用 `PLAYWRIGHT_MODULE`、`CAMPUS_TEST_BROWSER` 指向本机测试运行环境。测试使用 A 的真实登记页和 B 的真实 API，以浏览器内 SDK 替身验证地图联动。真实高德底图和公共网络部署须另验。

本地联调发现 B 的搜索关键字转义在 Python 3.11 中存在语法问题，SQLite 演示库写入带时区的时间后也会丢失偏移量。联调在临时 B 副本里将转义提到 f-string 外，并把 SQLite 演示库的写入和查询时间统一转到 UTC。C 按接口约定处理带时区的 ISO 8601 时间。团队采用 PostgreSQL 时，仍应确认同一条 12:30 北京时间记录的登记、回显和筛选结果一致。
