# VERIFICATION — Admin Academy Course Management API (S6-ACAD-012)

所有验证记录为真实运行的命令与原始输出。

## 环境与版本

| 项 | 值 |
|---|---|
| OS | Windows 11 (win32, x64) |
| Python | 3.13.14（`python --version` 实测，见 `python_version.txt`） |
| PostgreSQL | **16.9**（`SELECT version()` 实测原文见 `pg_version.txt`；本地专用测试集群，端口按仓库 README 环境变量约定配置） |
| FastAPI | 0.165.0 |
| SQLAlchemy | 2.1.8 |
| Alembic | 1.20.1 |
| Pydantic | 2.14.4 |
| psycopg | 3.3.9 |
| pytest | 9.2.0 |
| httpx | 0.28.1 |

数据库 `academy1893` 由 Alembic 迁移建立（`python -m alembic upgrade head`，6 表 + alembic_version）。测试跑在该真实 PG16 实例上，无 SQLite 兜底。

## 1. Alembic 迁移

命令：`python -m alembic upgrade head`

结果：6 张业务表建立（courses / instructors / course_agenda / course_instructors / course_periods / course_registrations + alembic_version），`\dt` 实查确认。

## 2. 测试矩阵（pytest，真实 PG16）

命令：`pytest tests/ -v`（原始输出全文见 `pytest_final.log`）

```
tests/test_courses_matrix.py::test_list_success_and_filters PASSED       [  3%]
tests/test_courses_matrix.py::test_list_keyword_matches_title_and_course_no PASSED [  7%]
tests/test_courses_matrix.py::test_list_sort_updated_at_and_sort_weight PASSED [ 10%]
tests/test_courses_matrix.py::test_list_pagination_page_size_cap PASSED  [ 14%]
tests/test_courses_matrix.py::test_create_success_generated_course_no_draft PASSED [ 17%]
tests/test_courses_matrix.py::test_create_invalid_enum_422 PASSED        [ 21%]
tests/test_courses_matrix.py::test_create_title_length_bounds PASSED     [ 25%]
tests/test_courses_matrix.py::test_detail_success_with_lecturers_and_period_summary PASSED [ 28%]
tests/test_courses_matrix.py::test_detail_missing_404 PASSED             [ 32%]
tests/test_courses_matrix.py::test_cross_club_detail_404_and_list_isolation PASSED [ 35%]
tests/test_courses_matrix.py::test_spoofed_site_id_query_param_cannot_widen_scope PASSED [ 39%]
tests/test_courses_matrix.py::test_patch_published_title_409_and_sort_weight_200 PASSED [ 42%]
tests/test_courses_matrix.py::test_patch_draft_title_200 PASSED          [ 46%]
tests/test_courses_matrix.py::test_patch_invalid_enum_422 PASSED         [ 50%]
tests/test_courses_matrix.py::test_delete_draft_200_then_hidden PASSED   [ 53%]
tests/test_courses_matrix.py::test_delete_published_409 PASSED           [ 57%]
tests/test_courses_matrix.py::test_delete_missing_404 PASSED             [ 60%]
tests/test_courses_matrix.py::test_duplicate_semantics PASSED            [ 64%]
tests/test_courses_matrix.py::test_duplicate_missing_404 PASSED          [ 67%]
tests/test_courses_matrix.py::test_duplicate_cross_club_404 PASSED       [ 71%]
tests/test_courses_matrix.py::test_replace_instructors_valid_swap PASSED [ 75%]
tests/test_courses_matrix.py::test_replace_instructors_empty_422 PASSED  [ 78%]
tests/test_courses_matrix.py::test_replace_instructors_no_lead_422 PASSED [ 82%]
tests/test_courses_matrix.py::test_replace_instructors_deactivated_422 PASSED [ 85%]
tests/test_courses_matrix.py::test_replace_instructors_cross_club_422 PASSED [ 89%]
tests/test_courses_matrix.py::test_missing_identity_headers_422 PASSED   [ 92%]
tests/test_courses_matrix.py::test_bad_role_403 PASSED                   [ 96%]
tests/test_courses_matrix.py::test_garbage_identity_headers_401 PASSED   [100%]

============================= 28 passed in 5.64s ==============================
```

## 3. 验收标准逐条对应

| AC | 测试（真实 PG16） | 结果 |
|---|---|---|
| AC1：7 接口各有成功+失败用例，pytest 全过 | 28 用例覆盖 7 端点成功/失败路径 + 身份失败路径 | 28 passed |
| AC2：他会所访问本会所课程详情返回 404 | `test_cross_club_detail_404_and_list_isolation`（B→A 详情 404、B 列表 total=0、A 列表 total=1）；`test_spoofed_site_id_query_param_cannot_widen_scope`（query 伪造 site_id 被覆盖） | passed |
| AC3：published 课程 PATCH title 返回 409 | `test_patch_published_title_409_and_sort_weight_200`（title→409 且错误体含字段名；sort_weight→200；draft+title→200） | passed |
| AC4：复制课程 status=draft 且无课期 | `test_duplicate_semantics`（复制体 draft、periods=0、报名=0 直查断言、大纲 2 行=源、讲师集一致、源课期数不变） | passed |

## 4. OpenAPI 文档截图

- `evidence/openapi_screenshot.png`：4 路径 / 7 操作全表（方法/路径/操作 ID/请求体/响应码）——从 `src/app.py` 的 FastAPI 实例生成，规范 JSON 在 `evidence/openapi.json`（openapi 3.1.0）。
- 生成方式：`python -c "from src.app import app; ...app.openapi()..."`，渲染 HTML 后 Playwright Chromium 实拍。

## 5. 测试隔离自检（假绿反向核对）

- 测试数据经 Alembic 迁移的真实 schema，无 create_all 绕过；每测试 TRUNCATE 全表隔离。
- published 状态由测试直连 DB 更新模拟（状态流转端点属 S6-ACAD-010 排除项），PATCH 409 逻辑本身被实现代码执行而非测试模拟。
- 删掉 router 的 `status == "published" and forbidden → 409` 分支 → AC3 用例必红；删掉 site_scope 过滤 → AC2 三个用例必红；把 duplicate 的 periods/registrations 复制打开 → AC4 断言必红。
- 身份头缺失/垃圾/角色不符三条失败路径由依赖注入层真实抛出（422/401/403）。
