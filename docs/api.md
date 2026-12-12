# Review Queue API — 接口文档

基础约定：配置只从环境变量读取（`DATABASE_URL`）；审核权限走 IAM stub（请求头 `X-User-Id` + `X-User-Role=knowledge_admin`，缺一或角色不符 → 403）；全部数据虚构。

## 端点

### GET /api/taxonomy/proposals

列表 + 过滤 + 分页。

| 参数 | 类型 | 说明 |
|---|---|---|
| `dict_code` | str? | 字典编码等值过滤 |
| `type` | str? | 提议类型等值过滤（create / update / deprecate） |
| `source` | str? | 来源等值过滤（employee / ai） |
| `status` | str? | 状态等值过滤（pending_review / approved / rejected） |
| `page` | int≥1 | 页码，默认 1 |
| `page_size` | int 1..100 | 每页条数，默认 20 |

- 过滤为等值匹配；**未知过滤值返回空集而非报错**。
- 稳定排序 `created_at DESC, id ASC`，插入不影响分页稳定性。
- 响应：`{ items: [...], total, page, page_size }`；item 含统一约定七列
  （id/org_id/site_id/created_at/created_by/updated_at/deleted_at）+ 业务字段
  （dict_code/dict_id/target_tag_id/proposal_type/source/status/proposed_content/
  evidence/proposer_name/proposed_at/reject_reason/reviewed_by/reviewed_at/applied_at）。
- 软删行永不出现（deleted_at 非空的行被排除）。

### POST /api/taxonomy/proposals/{id}/approve

单条通过。200 `{ok: true, id, status: "approved"}`。
应用冲突（如 create 提议与已批准词条重名）或提议已被处理 → **409** `{detail: "原因"}`；id 不存在 → 404。

### POST /api/taxonomy/proposals/{id}/reject

单条驳回。请求体 `{reason: string}`：

- **reason 缺失或纯空白 → 422**（请求边界校验，无任何状态变更）；
- 合法 reason → 200 `{ok: true, id, status: "rejected"}`；reason **逐字落库**（`reject_reason`），并记录 reviewed_by/reviewed_at。

### POST /api/taxonomy/proposals/batch-approve

批量通过。请求体 `{ids: [UUID]}`，响应 `{results: [{id, ok, error?}], warnings: [...]}`：

- **单次最多 50 条**：超出 → 422，处理前整单拒绝，零副作用；
- **逐条校验逐条应用**：每条在自己的 SAVEPOINT 内执行，结果逐条返回；单条失败（不存在 / 已处理 / 应用冲突）不影响其他条目；
- 请求内重复 id：只处理一次，并在 `warnings` 中逐条报告。

## 冲突判定口径（approve）

| 提议类型 | 冲突条件 |
|---|---|
| create | 同字典下已有批准的 create 提议带相同 term（词库中心词条活性唯一性的队列侧 stub 近似） |
| update / deprecate | target_tag_id 缺失（目标词条不存在，无法应用） |

> 集成点：兄弟工单（词库与标签中心）拥有 taxonomy_dict/taxonomy_tag 及写入路径。本工单 `service.apply_to_tag_center()` 为文档化 stub——核心团队以真实词库服务调用替换其函数体；冲突检测 `detect_conflict()` 的词表唯一性校验同属该委托契约（README 详述）。

## 状态机

`pending_review → approved`（approve / batch-approve）
`pending_review → rejected`（reject，reason 逐字留存）
终态后再次操作 → 单条 409 / 批量逐条 ok=false（"already reviewed"）。
