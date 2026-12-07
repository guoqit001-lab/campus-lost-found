# B 模块接口契约草案（供 A/C 确认）

状态：**待 A/C 确认**。主要路径已有本地实现，但未做三人联调和远程 PostgreSQL 验证；实际接口以 `/docs` 和 `../BACKEND.md` 为准。

## 通用约定

- 路径前缀 `/api/`，JSON 请求/响应；编号为整数；时间为带时区的 ISO 8601；坐标为 GCJ-02 `[lng, lat]`。
- 创建 `201`，查询/更新 `200`。错误统一 `{ "error": { "code": "validation_error", "message": "…" } }`；`401` 未登录、`403` 无权、`404` 不存在、`409` 状态冲突、`422` 输入无效。
- 列表统一 `{ "items": [], "page": 1, "page_size": 20, "total": 0 }`，每页最多 100 条。前端不依赖数据库内部主键、SQL 列名或当前表结构。
- 写请求正式环境使用同源会话 Cookie，并传 `X-CSRF-Token`；不能依赖前端按钮隐藏来做权限控制。当前本地 `DEMO_MODE` 仅服务开发，不属于最终契约。

## 记录和地点字段

`POST /api/reports` 的基本对象：

```json
{
  "type": "lost",
  "item_name": "黑色保温杯",
  "category": "bottle",
  "description": "黑色杯身",
  "last_seen_at": "2026-12-05T12:30:00+08:00",
  "noticed_missing_at": "2026-12-05T14:00:00+08:00",
  "location": {
    "location_precision": "area",
    "name": "图书馆附近",
    "lng": 114.362,
    "lat": 30.54,
    "radius_m": 150,
    "location_note": "可能在东门外"
  }
}
```

`type=found` 必须有 `occurred_at` 和有效拾到位置；`type=lost` 允许时间和地点未知。`point`/`area` 要有成对坐标，`area` 还要正半径；`text` 要有文字；`unknown` 不带坐标。成功返回 `{"report_id": 101}`。A 只根据返回编号跳转 `/results.html?lost_id=101`。

## 查询与匹配

`GET /api/found-reports` 接受 `category`、`q`（两者至少一个）、`found_after`、`found_before`、成组的 `lng/lat/radius_m`、`desk_id`、`page/page_size`。`GET /api/reports/{lost_id}/matches` 返回：

```json
{
  "lost": {"report_id": 101, "type": "lost", "item_name": "黑色保温杯", "category": "bottle", "location": {"location_precision": "unknown"}},
  "items": [{
    "report_id": 201,
    "item_name": "黑色保温杯",
    "category": "bottle",
    "description": "黑色杯身",
    "occurred_at": "2026-12-05T13:00:00+08:00",
    "custody_status": "held_by_finder",
    "public_location": {"label": "位置约略", "lng": 114.362, "lat": 30.54, "radius_m": 150},
    "pickup_desk": null,
    "distance_m": null
  }],
  "applied_filters": {"category": "bottle", "found_after": null, "lng": null, "lat": null, "radius_m": null},
  "page": 1, "page_size": 20, "total": 1
}
```

`lost` 只向记录本人返回；`items` 是公开投影，不包含联系方式、未公开特征、认领证据或私密地点说明。地图只使用 `public_location`，不能用登记原始坐标替代。未知遗失地点时地点筛选默认关闭；仅有 `noticed_missing_at` 时默认关闭时间筛选。无匹配返回 `200` 且 `items=[]`。

## 后续状态与动作接口

| 路径 | 核心用途 | 调用方 |
| --- | --- | --- |
| `GET /api/me`、登录/登出 | 当前身份、角色、CSRF Token | A、C |
| `GET /api/me/reports`、`PATCH /api/reports/{id}` | 我的记录、补充和撤回 | A |
| `GET /api/desks` | 公开招领处列表 | A、C |
| `POST /api/reports/{id}/deposit-request`、`cancel-deposit`、`accept-deposit` | 申请/撤销/确认实物交存 | A、C |
| `GET /api/desks/{desk_id}/queue` | 本点待接收、待核验、待领取 | C |
| `POST /api/found-reports/{id}/claims`、`GET /api/me/claims`、`GET /api/claims/{id}` | 认领创建与查看 | C |
| `PATCH /api/claims/{id}` | `request_info/submit_info/approve/reject/withdraw/revoke_approval/confirm_handed_over/confirm_received/confirm_desk_handover` | C |
| `GET/POST /api/claims/{id}/messages`、`POST /api/claims/{id}/contact-share` | 授权参与人的消息与主动共享 | C |
| `GET /api/me/notifications` | 本人通知 | C |
| `GET /api/map-config` | Web Key 和同源代理地址 | A、C |

认领详情至少返回 `claim_id`、`found_report_id`、`status`、`custody_status`、`available_actions`、`handover`。C 只显示 `available_actions`，B 每次请求仍重新校验权限与状态。`pickup_desk` 只有确认实物接收后非空。

## 需要 A/C 先确认的四点

1. A 的地点字段是否完全采用上面的 `location` 对象（不再使用旧版 `place_id`）。
2. C 的结果页是否统一读取 `items`（不再使用旧版 `matches`）。
3. 登录接口未就绪前，是否用明确标注的本地模拟身份联调；不得用于公网。
4. 公开地点如何降精度：当前代码将点坐标约略化；具体公开标签与半径要由三人确认后固定。
