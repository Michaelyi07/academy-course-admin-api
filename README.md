# Admin Academy Course Management API（S6-ACAD-012）

工作台学院课程管理接口：FastAPI + SQLAlchemy 2 + PostgreSQL 16 + Alembic，前缀 `/api/admin/academy/courses`。7 个端点：列表、创建、详情、修改（PATCH 409 规则）、软删除、复制、讲师整体替换。数据范围按 site_id 隔离（S2-IAM 接口桩）。

## 运行与测试

前置：本地 PostgreSQL 16（验收要求的真实 PG 环境；连接串可用环境变量 `ACADEMY_DATABASE_URL` 覆盖，或按 PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE 标准变量拼装——本仓库不含任何真实密码，默认端口 5433）。

```bash
pip install -r requirements.txt
python -m alembic upgrade head      # 建表（6 表 + alembic_version）
pytest tests/ -v                    # 31 个用例，跑在真实 PG16 上
uvicorn src.app:app --port 8000     # 启动服务；OpenAPI 文档在 /docs
```

环境变量：`ACADEMY_DATABASE_URL`（完整连接串）或标准 `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD`/`PGDATABASE`（默认 host `127.0.0.1`、port `5433`、db `academy1893`；密码经 PGPASSWORD 注入，不写入任何文件）；`ACADEMY_COURSE_NO_PREFIX`（默认 `C`）。密钥与连接串只从环境读取。

## 端点一览

| 方法 | 路径 | 语义 |
|---|---|---|
| GET | `/api/admin/academy/courses` | 列表：status/category/audience 筛选；keyword 匹配 title+course_no；sort=updated_at（默认）或 sort_weight；page/page_size≤100（超限 422） |
| POST | `/api/admin/academy/courses` | 创建：自动生成 course_no，初始 status=draft；非法枚举/超长 422 |
| GET | `/{course_id}` | 详情：含讲师列表与课期摘要；他会所/不存在 → 404 |
| PATCH | `/{course_id}` | 修改：published 只允许改 sort_weight，其余字段 → 409（错误体列字段名） |
| DELETE | `/{course_id}` | 软删除（deleted_at 置值）：只允许 draft/archived，published → 409 |
| POST | `/{course_id}/duplicate` | 复制为新 draft：复制大纲与讲师关联，**不复制**课期与报名 |
| PUT | `/{course_id}/instructors` | 整体替换讲师关联：至少 1 名 lead，停用讲师/他会所讲师 → 422 |

请求体全部经 Pydantic 校验长度与枚举（422）。

## 与其他工单的对接点

- **S2-IAM（身份、角色与数据范围）**：`src/deps.py` 的 `get_site_scope` 为接口桩——网关注入可信头 `X-Org-Id` / `X-Site-Id` / `X-Role`，依赖解析出调用方会所并注入每条查询；S2-IAM 集成时替换为真实依赖（契约相同）。查询串/请求体里的 site_id 一律被覆盖，运营专员只能看到本会所课程（越权=404，不泄漏存在性）。
- **S6-ACAD-010（课程状态流转）**：状态机端点不在本单范围；测试把课程置为 published 用直连 DB 更新模拟状态已流转后的场景。

## 数据模型

6 表（Alembic 迁移 `migrations/versions/0001_initial.py`）：`courses`、`instructors`、`course_agenda`（大纲）、`course_instructors`（讲师关联）、`course_periods`（课期）、`course_registrations`（报名）。统一约定：id(UUID)、org_id、site_id、created_at、created_by（记录操作人，来自 S2-IAM 身份头的 X-User-Id）、updated_at、deleted_at（软删除）。

## 验收标准对照

1. **7 接口各含成功与失败用例，pytest 全过** — `tests/test_courses_matrix.py` 31 个用例全绿（真实 PG16）：列表（筛选/关键词/排序/分页/page_size=101→422）、创建（course_no 自动生成+draft / 非法枚举 422 / 标题长度边界）、详情（含讲师+课期 / 404）、PATCH（published+title→409 / published+sort_weight→200 / draft+title→200 / 非法枚举 422）、DELETE（draft→200 且列表不可见 / published→409 / 404）、duplicate（复制语义 / 404 / 跨会所 404）、讲师替换（合法替换 / 空 422 / 无 lead 422 / 停用 422 / 跨会所 422），另含身份头失败路径（缺失 422 / 角色不符 403 / 垃圾头 401）。
2. **他会所访问本会所课程详情返回 404** — `test_cross_club_detail_404_and_list_isolation`：B 会所请求 A 会所课程详情→404；B 列表 total=0；A 列表 total=1。`test_spoofed_site_id_query_param_cannot_widen_scope`：query string 伪造 site_id 被依赖覆盖。
3. **published 课程 PATCH title 返回 409** — `test_patch_published_title_409_and_sort_weight_200`：409 错误体含字段名；同课 PATCH sort_weight→200；draft 改 title→200。
4. **复制课程 status=draft 且无课期** — `test_duplicate_semantics`：复制体 draft、periods=0、报名=0（直查断言）、大纲行数=源（2）、讲师 id 集一致、源课期数不变（1）。

## 验证记录

见 `verification/VERIFICATION.md`（真实命令与原始输出，环境标注 PostgreSQL 16.9，测试在本地专用 PG16 测试集群实跑）。
