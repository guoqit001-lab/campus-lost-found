# 地点接口（给 B 接入）

`backend/places.py` 是一个独立的 FastAPI 路由，B 在 `app.py` 里加两行即可：

```python
from backend.places import router as places_router, init_places

app.include_router(places_router)
init_places()          # 建表 + 首次从 static/data/places.json 导入种子
```

数据库默认在仓库根目录 `app.db`，可用环境变量 `APP_DB` 指定别的路径。

## 接口

| 方法 | 路径 | 作用 | 说明 |
|---|---|---|---|
| GET | `/api/places` | 列表 | 默认只返回 `active=1`；`?include_inactive=true` 返回全部 |
| GET | `/api/places/{id}` | 单个 | 已停用的也会返回，带 `active: false`，供历史记录解析名称 |
| POST | `/api/places` | 新增 | `201`；`id` 重复返回 `409` |
| PUT | `/api/places/{id}` | 修改 | 部分更新：`name` / `lng` / `lat` / `active` |
| DELETE | `/api/places/{id}` | 停用 | **软删除**，置 `active=0`，不物理删除 |

响应字段：`{id, name, lng, lat, active}`。

## 三个约定

1. **`id` 只读**。新增时由调用方给，之后不能改——它是 `place_id` 外键。
2. **删除是软删**。地点被记录引用过，硬删会让历史记录查不到名字。
3. **坐标是 GCJ-02**，和前端、`places.json` 保持一致，不做任何转换。

## 校验

| 字段 | 规则 |
|---|---|
| `id` | 小写字母、数字、短横线，2–32 位，形如 `dorm-3`、`teach-1` |
| `name` | 1–40 字 |
| `lng` | -180 ~ 180 |
| `lat` | -90 ~ 90 |

不合法返回 `422`，`id` 重复返回 `409`，编号不存在返回 `404`。

## 鉴权

- 设置环境变量 `ADMIN_TOKEN` 后，写操作（POST/PUT/DELETE）必须带请求头 `x-admin-token: <值>`，否则 `401`。
- 没设置时直接放行，方便本地调试；正式演示可以在 `.env` 里加一行 `ADMIN_TOKEN=随便一串`。
- 读接口永远不需要令牌。

## 种子数据

首次启动且表为空时，从 `static/data/places.json` 导入 27 条。之后以数据库为准，改 JSON 不再生效——这是有意的，避免两个数据源打架。

想重置：删掉 `app.db` 再启动一次。

## 前端已配合

`static/register.js` 现在是「先调 `/api/places`，失败再读 `data/places.json`」。所以：

- 后端没起来时，登记页照样能用（读静态文件）；
- 后端起来后，自动走接口，拿到的是数据库里的最新地名。
