"""AC1 matrix: 7 endpoints x (success + failure) — runs against real PG16.

Also covers AC2 (cross-club 404 + spoof override), AC3 (published PATCH 409),
AC4 (duplicate semantics).
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.conftest import HEADERS_A, HEADERS_B, SITE_A, USER_1, make_course, seed_instructor

BASE = "/api/admin/academy/courses"


# ---------- R1 GET list ----------

def test_list_success_and_filters(client):
    a = make_course(client, title="Python 入门", category="skills", audience="operators")
    b = make_course(client, title="合规速览", category="compliance", audience="all")
    r = client.get(BASE, headers=HEADERS_A)
    assert r.status_code == 200
    assert r.json()["total"] == 2

    r = client.get(BASE, params={"category": "skills"}, headers=HEADERS_A)
    assert [i["id"] for i in r.json()["items"]] == [a["id"]]

    r = client.get(BASE, params={"audience": "operators"}, headers=HEADERS_A)
    assert [i["id"] for i in r.json()["items"]] == [a["id"]]

    r = client.get(BASE, params={"status": "draft"}, headers=HEADERS_A)
    assert r.json()["total"] == 2
    r = client.get(BASE, params={"status": "published"}, headers=HEADERS_A)
    assert r.json()["total"] == 0


def test_list_keyword_matches_title_and_course_no(client):
    a = make_course(client, title="Deep Learning 深耕")
    no = a["course_no"]
    r = client.get(BASE, params={"keyword": "Deep"}, headers=HEADERS_A)
    assert [i["id"] for i in r.json()["items"]] == [a["id"]]
    r = client.get(BASE, params={"keyword": no}, headers=HEADERS_A)
    assert [i["id"] for i in r.json()["items"]] == [a["id"]]
    r = client.get(BASE, params={"keyword": "no-such-thing"}, headers=HEADERS_A)
    assert r.json()["total"] == 0


def test_list_sort_updated_at_and_sort_weight(client):
    low = make_course(client, title="低权重", sort_weight=1)
    high = make_course(client, title="高权重", sort_weight=99)
    r = client.get(BASE, params={"sort": "sort_weight"}, headers=HEADERS_A)
    items = r.json()["items"]
    assert items[0]["sort_weight"] == 99 and items[-1]["sort_weight"] == 1
    r = client.get(BASE, headers=HEADERS_A)  # default updated_at desc
    items = r.json()["items"]
    assert items[0]["id"] == high["id"]  # created last


def test_list_pagination_page_size_cap(client):
    for i in range(3):
        make_course(client, title=f"课程{i}")
    r = client.get(BASE, params={"page": 1, "page_size": 2}, headers=HEADERS_A)
    body = r.json()
    assert body["total"] == 3 and len(body["items"]) == 2 and body["page"] == 1
    r = client.get(BASE, params={"page": 2, "page_size": 2}, headers=HEADERS_A)
    assert len(r.json()["items"]) == 1
    # failure: page_size above the 100 cap
    r = client.get(BASE, params={"page_size": 101}, headers=HEADERS_A)
    assert r.status_code == 422


# ---------- R2 POST create ----------

def test_create_success_generated_course_no_draft(client):
    body = make_course(client, title="创建成功")
    assert body["status"] == "draft"
    assert body["course_no"] and body["course_no"].startswith("C")


def test_create_invalid_enum_422(client):
    r = client.post(
        BASE,
        json={"title": "x", "category": "not-a-category", "audience": "all"},
        headers=HEADERS_A,
    )
    assert r.status_code == 422
    r = client.post(
        BASE,
        json={"title": "x", "category": "general", "audience": "bogus"},
        headers=HEADERS_A,
    )
    assert r.status_code == 422


def test_create_title_length_bounds(client):
    r = client.post(BASE, json={"title": "", "category": "general", "audience": "all"}, headers=HEADERS_A)
    assert r.status_code == 422
    r = client.post(BASE, json={"title": "长" * 201, "category": "general", "audience": "all"}, headers=HEADERS_A)
    assert r.status_code == 422


# ---------- R3 GET detail ----------

def test_detail_success_with_lecturers_and_period_summary(client):
    iid = seed_instructor(SITE_A, "王讲师")
    course = make_course(client, title="详情课")
    client.put(
        f"{BASE}/{course['id']}/instructors",
        json={"lecturers": [{"instructor_id": str(iid), "role": "lead"}]},
        headers=HEADERS_A,
    )
    # seed one real period so the summary fields are asserted with data
    from src.deps import engine

    period_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO course_periods (id, org_id, site_id, created_by, course_id,"
            " period_no, starts_at, ends_at)"
            " VALUES (:pid, :org, :site, :user, :cid, 'P1',"
            " '2026-12-01T09:00:00Z', '2026-12-01T11:00:00Z')"
        ), {"pid": period_id, "org": "11111111-1111-1111-1111-111111111111",
            "site": str(SITE_A), "user": str(USER_1), "cid": course["id"]})

    r = client.get(f"{BASE}/{course['id']}", headers=HEADERS_A)
    assert r.status_code == 200
    detail = r.json()
    assert detail["instructors"][0]["instructor_id"] == str(iid)
    assert detail["instructors"][0]["role"] == "lead"
    # period summary content asserted, not just the count
    assert len(detail["periods"]) == 1
    assert detail["periods"][0]["period_no"] == "P1"
    # compare instants, not string representations (tz offset varies by host)
    from datetime import datetime, timezone

    starts = datetime.fromisoformat(detail["periods"][0]["starts_at"])
    ends = datetime.fromisoformat(detail["periods"][0]["ends_at"])
    assert starts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") == "2026-12-01T09:00:00"
    assert ends.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") == "2026-12-01T11:00:00"


def test_detail_missing_404(client):
    r = client.get(f"{BASE}/{uuid.uuid4()}", headers=HEADERS_A)
    assert r.status_code == 404


# ---------- AC2 cross-club isolation ----------

def test_cross_club_detail_404_and_list_isolation(client):
    """AC2: other club accounts get 404 for this club's course detail."""
    course = make_course(client, title="A会所专属")
    # club B requests club A's detail -> 404
    r = client.get(f"{BASE}/{course['id']}", headers=HEADERS_B)
    assert r.status_code == 404
    # club B's list contains only B rows (zero here)
    r = client.get(BASE, headers=HEADERS_B)
    assert r.json()["total"] == 0
    # club A still sees it
    r = client.get(BASE, headers=HEADERS_A)
    assert r.json()["total"] == 1


def test_spoofed_site_id_query_param_cannot_widen_scope(client):
    """A site_id in the query string cannot widen scope: the query layer
    filters on the header-resolved scope only, so the spoofed param is
    simply an ignored unknown argument and the row stays invisible."""
    course = make_course(client, title="防越权")
    # spoof via query param while authenticated as club B
    r = client.get(f"{BASE}/{course['id']}", headers=HEADERS_B, params={"site_id": str(SITE_A)})
    assert r.status_code == 404
    r = client.get(BASE, headers=HEADERS_B, params={"site_id": str(SITE_A)})
    assert r.json()["total"] == 0
    # club A (real identity) still sees the row
    r = client.get(BASE, headers=HEADERS_A)
    assert r.json()["total"] == 1


# ---------- R4/AC3 PATCH ----------

def test_patch_published_title_409_and_sort_weight_200(client):
    """AC3: published course PATCH title returns 409."""
    course = make_course(client, title="将发布")
    # move to published via direct DB update (state-flow endpoint is out of scope)
    from src.deps import engine

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE courses SET status='published' WHERE id=:id"),
            {"id": uuid.UUID(course["id"])},
        )
    # failure: published + title -> 409
    r = client.patch(f"{BASE}/{course['id']}", json={"title": "改名"}, headers=HEADERS_A)
    assert r.status_code == 409
    assert "title" in r.json()["detail"]
    # success: published + sort_weight -> 200
    r = client.patch(f"{BASE}/{course['id']}", json={"sort_weight": 5}, headers=HEADERS_A)
    assert r.status_code == 200
    assert r.json()["sort_weight"] == 5
    assert r.json()["title"] == "将发布"  # unchanged


def test_patch_draft_title_200(client):
    course = make_course(client, title="草稿课")
    r = client.patch(f"{BASE}/{course['id']}", json={"title": "改名成功"}, headers=HEADERS_A)
    assert r.status_code == 200
    assert r.json()["title"] == "改名成功"


def test_patch_invalid_enum_422(client):
    course = make_course(client, title="x")
    r = client.patch(f"{BASE}/{course['id']}", json={"category": "nope"}, headers=HEADERS_A)
    assert r.status_code == 422


# ---------- R5 DELETE soft ----------

def test_delete_draft_200_then_hidden(client):
    course = make_course(client, title="待删除")
    r = client.delete(f"{BASE}/{course['id']}", headers=HEADERS_A)
    assert r.status_code == 200
    r = client.get(BASE, headers=HEADERS_A)
    assert r.json()["total"] == 0
    r = client.get(f"{BASE}/{course['id']}", headers=HEADERS_A)
    assert r.status_code == 404


def test_delete_published_409(client):
    course = make_course(client, title="发布不可删")
    from src.deps import engine

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE courses SET status='archived' WHERE id=:id"),
            {"id": uuid.UUID(course["id"])},
        )
    r = client.delete(f"{BASE}/{course['id']}", headers=HEADERS_A)
    assert r.status_code == 200  # archived is allowed
    # published case
    course2 = make_course(client, title="发布不可删2")
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE courses SET status='published' WHERE id=:id"),
            {"id": uuid.UUID(course2["id"])},
        )
    r = client.delete(f"{BASE}/{course2['id']}", headers=HEADERS_A)
    assert r.status_code == 409


def test_delete_missing_404(client):
    r = client.delete(f"{BASE}/{uuid.uuid4()}", headers=HEADERS_A)
    assert r.status_code == 404


# ---------- R6/AC4 duplicate ----------

def test_duplicate_semantics(client):
    """AC4: copy status=draft and no course periods; agenda + lecturers cloned."""
    iid1 = seed_instructor(SITE_A, "主讲")
    iid2 = seed_instructor(SITE_A, "助教")
    course = make_course(client, title="源课程")
    cid = course["id"]
    client.put(
        f"{BASE}/{cid}/instructors",
        json={"lecturers": [
            {"instructor_id": str(iid1), "role": "lead"},
            {"instructor_id": str(iid2), "role": "assistant"},
        ]},
        headers=HEADERS_A,
    )
    # seed agenda + one period + one registration directly (no agenda endpoint in scope)
    from src.deps import engine

    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO course_agenda (id, org_id, site_id, course_id, position, title)"
            " VALUES (:i1, :org, :site, :cid, 1, '第一节'), (:i2, :org, :site, :cid, 2, '第二节')"
        ), {"org": "11111111-1111-1111-1111-111111111111", "site": str(SITE_A), "cid": cid,
            "i1": str(uuid.uuid4()), "i2": str(uuid.uuid4())})
        period_id = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO course_periods (id, org_id, site_id, course_id, period_no, starts_at, ends_at)"
            " VALUES (:pid, :org, :site, :cid, 'P1', now(), now() + interval '1 day')"
        ), {"pid": period_id, "org": "11111111-1111-1111-1111-111111111111", "site": str(SITE_A), "cid": cid})
        conn.execute(text(
            "INSERT INTO course_registrations (id, org_id, site_id, course_id, period_id, member_id)"
            " VALUES (:rid, :org, :site, :cid, :pid, :mid)"
        ), {"rid": str(uuid.uuid4()), "org": "11111111-1111-1111-1111-111111111111",
            "site": str(SITE_A), "cid": cid, "pid": period_id, "mid": str(uuid.uuid4())})

    r = client.post(f"{BASE}/{cid}/duplicate", headers=HEADERS_A)
    assert r.status_code == 201
    dup = r.json()
    assert dup["status"] == "draft"
    assert dup["course_no"] != course["course_no"]

    detail = client.get(f"{BASE}/{dup['id']}", headers=HEADERS_A).json()
    assert detail["status"] == "draft"
    assert len(detail["periods"]) == 0
    assert len(detail["agenda"]) == 2
    assert sorted(i["instructor_id"] for i in detail["instructors"]) == sorted([str(iid1), str(iid2)])

    source = client.get(f"{BASE}/{cid}", headers=HEADERS_A).json()
    assert len(source["periods"]) == 1
    # registrations of the copy: query directly (no registration endpoint in scope)
    with engine.begin() as conn:
        copy_regs = conn.execute(
            text("SELECT count(*) FROM course_registrations WHERE course_id=:id"),
            {"id": uuid.UUID(dup["id"])},
        ).scalar()
        src_regs = conn.execute(
            text("SELECT count(*) FROM course_registrations WHERE course_id=:id"),
            {"id": uuid.UUID(cid)},
        ).scalar()
    assert copy_regs == 0
    assert src_regs == 1


def test_duplicate_missing_404(client):
    r = client.post(f"{BASE}/{uuid.uuid4()}/duplicate", headers=HEADERS_A)
    assert r.status_code == 404


def test_duplicate_cross_club_404(client):
    course = make_course(client, title="A会所")
    r = client.post(f"{BASE}/{course['id']}/duplicate", headers=HEADERS_B)
    assert r.status_code == 404


# ---------- R7 PUT instructors ----------

def test_replace_instructors_valid_swap(client):
    iid1 = seed_instructor(SITE_A, "甲")
    iid2 = seed_instructor(SITE_A, "乙")
    course = make_course(client, title="讲师课")
    cid = course["id"]
    r = client.put(
        f"{BASE}/{cid}/instructors",
        json={"lecturers": [{"instructor_id": str(iid1), "role": "lead"}]},
        headers=HEADERS_A,
    )
    assert r.status_code == 200
    assert [i["instructor_id"] for i in r.json()["instructors"]] == [str(iid1)]
    # swap wholesale: 甲 out, 乙 in as lead
    r = client.put(
        f"{BASE}/{cid}/instructors",
        json={"lecturers": [{"instructor_id": str(iid2), "role": "lead"}]},
        headers=HEADERS_A,
    )
    assert r.status_code == 200
    assert [i["instructor_id"] for i in r.json()["instructors"]] == [str(iid2)]


def test_replace_instructors_empty_422(client):
    course = make_course(client, title="空讲师")
    r = client.put(f"{BASE}/{course['id']}/instructors", json={"lecturers": []}, headers=HEADERS_A)
    assert r.status_code == 422


def test_replace_instructors_no_lead_422(client):
    iid = seed_instructor(SITE_A, "只有助教")
    course = make_course(client, title="无lead")
    r = client.put(
        f"{BASE}/{course['id']}/instructors",
        json={"lecturers": [{"instructor_id": str(iid), "role": "assistant"}]},
        headers=HEADERS_A,
    )
    assert r.status_code == 422


def test_replace_instructors_deactivated_422(client):
    iid = seed_instructor(SITE_A, "停用讲师", status="inactive")
    course = make_course(client, title="停用课")
    r = client.put(
        f"{BASE}/{course['id']}/instructors",
        json={"lecturers": [{"instructor_id": str(iid), "role": "lead"}]},
        headers=HEADERS_A,
    )
    assert r.status_code == 422


def test_replace_instructors_cross_club_422(client):
    iid_b = seed_instructor(uuid.UUID("33333333-3333-3333-3333-333333333333"), "B会所讲师")
    course = make_course(client, title="A会所课")
    r = client.put(
        f"{BASE}/{course['id']}/instructors",
        json={"lecturers": [{"instructor_id": str(iid_b), "role": "lead"}]},
        headers=HEADERS_A,
    )
    assert r.status_code == 422  # not found in this club


# ---------- identity/rbac failure paths ----------

def test_missing_identity_headers_422(client):
    r = client.get(BASE)
    assert r.status_code == 422


def test_bad_role_403(client):
    bad = {"X-Org-Id": "11111111-1111-1111-1111-111111111111",
           "X-Site-Id": "22222222-2222-2222-2222-222222222222",
           "X-User-Id": "44444444-4444-4444-4444-444444444444",
           "X-Role": "member"}
    r = client.get(BASE, headers=bad)
    assert r.status_code == 403


def test_garbage_identity_headers_401(client):
    bad = {"X-Org-Id": "not-a-uuid", "X-Site-Id": "22222222-2222-2222-2222-222222222222",
           "X-User-Id": "44444444-4444-4444-4444-444444444444", "X-Role": "operator"}
    r = client.get(BASE, headers=bad)
    assert r.status_code == 401


def test_missing_user_id_header_422(client):
    bad = {"X-Org-Id": "11111111-1111-1111-1111-111111111111",
           "X-Site-Id": "22222222-2222-2222-2222-222222222222", "X-Role": "operator"}
    r = client.get(BASE, headers=bad)
    assert r.status_code == 422


# ---------- m1 regression: explicit null on published -> 409 ----------

def test_patch_published_explicit_null_title_409(client):
    course = make_course(client, title="发布空改")
    from src.deps import engine

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE courses SET status='published' WHERE id=:id"),
            {"id": uuid.UUID(course["id"])},
        )
    r = client.patch(f"{BASE}/{course['id']}", json={"title": None}, headers=HEADERS_A)
    assert r.status_code == 409


# ---------- M3 regression: created_by records the operator, not the org ----------

def test_create_records_operator_in_created_by(client):
    course = make_course(client, title="created_by 检查")
    from src.deps import engine

    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT created_by FROM courses WHERE id=:id"),
            {"id": uuid.UUID(course["id"])},
        ).scalar()
    assert row is not None
    assert str(row) == "44444444-4444-4444-4444-444444444444"  # USER_1, not ORG_A
