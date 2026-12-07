# B 模块 PostgreSQL 数据库草案

> 这是后续迁移设计，不表示这些表已全部创建。当前代码仅有 `reports`、`desks` 的初版模型；任何正式数据迁移前应先审阅字段、生成 Alembic 迁移并备份。

## 表与关键关系

| 表 | 主键及关键列 | 约束/索引思路 |
| --- | --- | --- |
| `users` | `user_id`、校园邮箱、验证状态、角色信息、创建时间 | 邮箱唯一；工作人员与招领处关系另建表 |
| `desks` | `desk_id`、名称、校区、公开地址/入口、开放时间、坐标、启用状态 | 只有启用点可选；真实点必须先人工确认 |
| `desk_staff` | `desk_id`、`user_id` | 联合唯一；权限只限所属点 |
| `reports` | `report_id`、`type`、`owner_id`、物品名称/类别/公开描述、事件时间、遗失时间线、地点、发布状态、保管状态 | `report_id` 整数主键；按 `(type, report_status, category, occurred_at)` 建查询索引；地点精度与坐标字段加约束 |
| `claims` | `claim_id`、`found_report_id`、`lost_report_id?`、申请人、状态、核验人、交接双方确认位、时间 | 同一拾物仅一条活动且 `approved` 的部分唯一索引；指向的报告必须是拾物/遗失类型 |
| `deposits` | `deposit_id`、`found_report_id`、`desk_id`、申请/撤销/接收时间、接收人、入库编号 | 只有工作人员实物接收后才改变保管状态 |
| `claim_messages` | `message_id`、`claim_id`、发送人、正文、发送时间 | 只向该认领参与人和本点授权人员读取 |
| `contact_shares` | `claim_id`、共享人、接收方、联系方式类型/值、撤回时间 | 通过核验后主动共享；撤回后不再返回 |
| `notifications` | `notification_id`、接收人、类型、关联编号、时间、已读时间 | 只允许接收人读取 |
| `audit_events` | `event_id`、操作人、对象、动作、前后状态、时间、请求关联号 | 不记录密码、验证码、认领秘密或联系方式明文 |

## 核心约束

1. `type` 只能为 `lost/found`。拾物的 `occurred_at` 必填；遗失允许时间未知。
2. 地点模式为 `point/area/text/unknown`：点或区域要成对经纬度，区域要正半径；未知地点的经纬度/半径为 `NULL`。经度 `[-180,180]`、纬度 `[-90,90]`。
3. `custody_status` 仅用于拾物，取 `held_by_finder/pending_deposit/at_desk/returned`；报告发布状态另用 `active/withdrawn/closed`，不要混为一个字段。
4. `at_desk` 必有已确认接收的交存记录；`returned` 后报告关闭并退出默认搜索。需要事务保证同步更新。
5. `claims` 中相同拾物最多一条活动批准单；审批时锁定拾物行，并在数据库层用部分唯一索引兜底。可讨论索引条件：`WHERE status = 'approved'`，如果还有交付中间态则一并纳入。
6. 内部精确坐标/地点说明与公开投影分离。公开搜索不直接序列化 ORM 对象；只经过明确的输出函数/Schema。

## 迁移与环境

开发库、演示库、正式试点库分开。首次迁移按 `users → desks → reports → claims/deposits → messages/contact_shares → notifications/audit_events` 建表。后续每次改表结构提交迁移脚本和回滚说明。连接串从环境变量 `DATABASE_URL` 读取，密码不落库、不进文档。备份恢复在正式试点前单独验收。
