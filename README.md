# Taxonomy Review Queue API — 复核队列接口

Repository: https://github.com/Michaelyi07/review-queue-api（公开仓库，匿名可取回；commit hash 见交付正文）。

会员空间平台（虚构项目背景）词库标签复核队列：列表（过滤+分页）、单条通过与驳回（reason 必填）、批量通过（≤50/次、逐条校验逐条返回、单条失败不影响其他）。

> 全部测试数据虚构，无真实个人/企业信息；交付内容不含客户名。
> GitHub 仓库地址中的账户名为发布账号标识（平台交付标准要求公开仓库+正文写明地址），非交付内容人名。

## 技术栈

Python 3.13 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（真库测试）。配置只从环境变量读取（`DATABASE_URL`）；无境外 SDK；密钥零硬编码。

## 端点（路径与订单原文逐字一致）

```
GET    /api/taxonomy/proposals                      列表（dict_code/type/source/status 过滤 + 分页）
POST   /api/taxonomy/proposals/{id}/approve         单条通过（冲突 → 409 带原因）
POST   /api/taxonomy/proposals/{id}/reject          单条驳回 {reason}（缺失/空白 → 422）
POST   /api/taxonomy/proposals/batch-approve        批量通过 {ids}（≤50/次；逐条 SAVEPOINT；逐条结果 {id, ok, error?}）
```

接口契约详见 `docs/api.md`；OpenAPI 由应用自动暴露（/docs、/openapi.json）。

## 数据模型

`taxonomy_proposal`（迁移 `migrations/versions/0001_review_queue.py`）：
统一约定七列逐字齐备（id UUID gen_random_uuid / org_id / site_id / created_at / created_by / updated_at / deleted_at 软删）+ 业务列（dict_code/dict_id/target_tag_id/proposal_type/source/status/proposed_content JSONB/evidence JSONB/proposer_name/proposed_at/reviewed_by/reviewed_at/reject_reason/applied_at），CheckConstraint 锁定三个词表（pending_review/approved/rejected；create/update/deprecate；employee/ai）。

## 集成点（依赖说明，订单允许 stub 先行）

1. **词库中心写路径**：兄弟工单拥有 taxonomy_dict/taxonomy_tag 及写入服务。本工单 `review_queue.service.apply_to_tag_center()` 为文档化 stub（签名即契约），通过时在 `applied_at` 落库标记移交；核心团队以真实服务调用替换函数体。
2. **冲突检测委托**：`detect_conflict()` 以"已批准 create 提议登记表"近似兄弟工单的同字典词条活性唯一性（stub 边界），使本队列在不依赖兄弟表的前提下可在真实 PostgreSQL 16 上完整测试。
3. **IAM**：审核权限经 `require_reviewer` 依赖（X-User-Id / X-User-Role 头，角色=knowledge_admin，可用 `REVIEWER_ROLE` 环境变量覆盖），403 拒绝；真实 IAM 依赖替换时签名不变。
4. **前端消费方**：复核队列前端页（兄弟工单）的数据契约（type=create/update/deprecate、source=employee/ai、批量结果 `{id, ok, error?}`、422 on 空 reason）与本 API 对齐；其假设的路径前缀（/api/v1/admin/...）与订单原文路径不同，以订单原文为准，映射由核心团队统一处理。

## 构建与验证

```bash
python -m venv <venv> && <venv>/python -m pip install -r requirements.txt
# 测试：真实 PostgreSQL 16（默认 127.0.0.1:5433，可用 TEST_DATABASE_URL 覆盖）
#       每次运行 drop/create 数据库并跑真实 Alembic 迁移（无 create_all）
<venv>/python -m pytest tests/ -v
# 实机冒烟：uvicorn 启动真实服务，跑订单脚本序列（过滤列表→通过→驳回422→批量含1冲突）
<venv>/python tools/smoke_check.py
```

原始输出见 `docs/verification_log.md` 与 `evidence/verification_raw_output.txt`（19 passed + SMOKE PASS，环境与版本见 `evidence/env_versions.txt`）。

## 目录结构

```
src/review_queue/   models.py / db.py / service.py(冲突检测+apply stub) / api.py(四端点)
migrations/         Alembic 迁移（0001_create taxonomy_proposal）
tests/              conftest(真库+真迁移) + test_batch/test_reject/test_list/test_gates
tools/smoke_check.py  uvicorn 实机冒烟脚本
docs/               api.md(接口文档) / verification_log.md
evidence/           真实运行原始输出 + 依赖版本
```
