# verification_log — 真实运行记录

> 原始完整输出（未删节）见 `evidence/verification_raw_output.txt`；依赖版本见 `evidence/env_versions.txt`。所有验证在真实 PostgreSQL 16 上执行（无 SQLite 兜底、无 create_all——每轮测试先 drop/create 数据库再跑真实 Alembic 迁移 upgrade head）。

## 一、环境与版本

| 项 | 值 |
|---|---|
| OS | Windows-10-10.0.19045-SP0 |
| Python | 3.13.14（独立 venv） |
| PostgreSQL | 16（当次运行实例 127.0.0.1:5433；实例地址经 TEST_DATABASE_URL/DATABASE_URL 环境变量提供，任意 PG16 地址可复现） |
| fastapi | 0.168.0 |
| sqlalchemy | 2.0.59 |
| alembic | 1.20.1 |
| psycopg2 | 2.9.13 (dt dec pq3 ext lo64) |
| pytest | 9.2.0 |
| httpx | 0.29.0 |
| uvicorn | 0.56.0 |
| 运行日期 | 2026-12-12（交付当日实测） |

## 二、命令与实测输出

### 1. 测试套件（真实 PG16）

```text
$ <venv-python> -m pytest tests/ -v
tests/test_batch.py::test_batch_partial_success PASSED                   [  5%]   ← AC1
tests/test_batch.py::test_single_approve_conflict_returns_409 PASSED     [ 10%]
tests/test_gates.py::test_batch_over_50_items_422_before_processing PASSED [ 15%]
tests/test_gates.py::test_batch_exactly_50_ok PASSED                     [ 21%]
tests/test_gates.py::test_batch_dedup_with_warning PASSED                [ 26%]
tests/test_gates.py::test_batch_single_failure_does_not_affect_others PASSED [ 31%]
tests/test_gates.py::test_single_approve_and_already_reviewed PASSED     [ 36%]
tests/test_gates.py::test_review_requires_reviewer_role PASSED           [ 42%]
tests/test_gates.py::test_migration_schema_convention_columns PASSED     [ 47%]
tests/test_gates.py::test_openapi_documents_four_endpoints PASSED        [ 52%]
tests/test_list.py::test_filter_each_dimension_alone PASSED              [ 57%]   ← AC3
tests/test_list.py::test_filter_combined PASSED                          [ 63%]
tests/test_list.py::test_unknown_filter_value_returns_empty_set_not_error PASSED [ 68%]
tests/test_list.py::test_pagination_boundaries_and_stability PASSED      [ 73%]
tests/test_list.py::test_pagination_respects_filters PASSED              [ 78%]
tests/test_reject.py::test_reject_missing_reason_422 PASSED              [ 84%]   ← AC2
tests/test_reject.py::test_reject_blank_reason_422 PASSED                [ 89%]
tests/test_reject.py::test_reject_valid_reason_200_and_stored_verbatim PASSED [ 94%]
tests/test_reject.py::test_reject_missing_reason_422_and_no_state_change PASSED [100%]
======================= 19 passed, 1 warning in 15.17s ========================
```

### 2. 实机冒烟（uvicorn 真实启动，订单脚本序列）

```text
$ <venv-python> tools/smoke_check.py
GET /api/taxonomy/proposals?dict_code=industry&status=pending_review&page_size=5 -> 200
  body.total=10 items=5
POST .../bcf7a5f0-.../approve -> 200 {'ok': True, ..., 'status': 'approved'}
POST .../a3e22a40-.../reject (no reason) -> 422
POST .../a3e22a40-.../reject (with reason) -> 200 {'ok': True, ..., 'status': 'rejected'}
POST /api/taxonomy/proposals/batch-approve (8 items) -> 200
  ...7 项 ok=True...
  1227e6f0... ok=False error=term conflict: term 'dup-term' already approved in dictionary 'industry'
  summary: ok=7 failed=1
SMOKE PASS
```

## 三、验收标准 → 证据对照

| 验收标准 | 测试 | 关键断言 |
|---|---|---|
| 1. Batch approving 10 items where 1 has a conflict returns 9 successes and 1 failure with reason | test_batch_partial_success | 200；results 10 条：ok=9、failed=1 且 error 带 term conflict 原因；9 条真实落库（approved 计数断言）；另 test_single_approve_conflict_returns_409（单条 409） |
| 2. Rejecting without providing a reason returns 422 | test_reject_missing_reason_422 / test_reject_blank_reason_422 / test_reject_missing_reason_422_and_no_state_change | 缺 reason→422；空白→422；422 发生在请求边界（pending_review 总数不变）；合法 reason→200 且逐字落库 |
| 3. Filter and pagination parameters take effect correctly | test_filter_each_dimension_alone / test_filter_combined / test_unknown_filter_value_returns_empty_set_not_error / test_pagination_boundaries_and_stability / test_pagination_respects_filters | 单维+组合过滤计数正确；未知值→空集非报错；12 条 page_size=5 → 5/5/2、第 4 页空、跨页无重无漏；total 恒为全量 |

## 四、口径说明

- 批量上限 50/请求：恰好 50 → 全部成功（test_batch_exactly_50_ok）；51 → 422 且零副作用（断言 approved 计数=0）。
- 批量逐条 SAVEPOINT：单条失败（不存在/已处理/应用冲突）不影响其他条目（test_batch_single_failure_does_not_affect_others）。
- 请求内重复 id：只处理一次并出 warnings（test_batch_dedup_with_warning）。
- RBAC：IAM stub（X-User-Id/X-User-Role），无身份/角色不符 → 403（test_review_requires_reviewer_role）。
- 验证与重建依赖边界：pytest 与 smoke 只需仓库文件 + requirements.txt 依赖 + 任一可连接的 PostgreSQL 16 实例（连接串全部来自环境变量 TEST_DATABASE_URL / DATABASE_URL；127.0.0.1:5433 仅为当次运行实例地址的披露，非硬编码依赖）。订单【统一技术约定】明文 PostgreSQL 16，验证必须在该环境真实执行（平台交付标准④）；本单不使用 SQLite 兜底。无其他系统级依赖。
