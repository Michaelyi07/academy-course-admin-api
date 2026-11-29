"""Admin academy course management router.

Prefix: /api/admin/academy/courses
Scope: every query is filtered by the caller's site_id (S2-IAM dependency);
a course of another club is simply not found -> 404 (no existence leak).
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, func, or_, select, update
from sqlalchemy.orm import Session

from .config import COURSE_NO_PREFIX
from .deps import SiteScope, get_db, get_site_scope
from .models import (
    COURSE_STATUSES,
    Course,
    CourseAgenda,
    CourseInstructor,
    CoursePeriod,
    CourseRegistration,
    Instructor,
)
from .schemas import (
    CourseCreate,
    CourseDetailOut,
    CourseListOut,
    CourseOut,
    CoursePatch,
    CourseStatus,
    DuplicateOut,
    LecturersReplaceIn,
    PeriodSummary,
    AgendaItemOut,
    InstructorRefOut,
    patch_forbidden_fields,
)

router = APIRouter(prefix="/api/admin/academy/courses", tags=["admin-academy-courses"])


def _scoped_query(db: Session, scope: SiteScope):
    """Base query: soft-delete filter + hard site_id filter (never from client)."""
    return select(Course).where(
        Course.deleted_at.is_(None),
        Course.site_id == scope.site_id,
        Course.org_id == scope.org_id,
    )


def _get_scoped(db: Session, scope: SiteScope, course_id: uuid.UUID) -> Course:
    course = db.scalar(_scoped_query(db, scope).where(Course.id == course_id))
    if course is None:
        raise HTTPException(status_code=404, detail="course not found")
    return course


def _next_course_no(db: Session, org_id: uuid.UUID) -> str:
    """Course number: prefix + yymm + 4-digit sequence. Uniqueness is
    guaranteed by the DB unique constraint; callers retry on collision."""
    from datetime import datetime

    yymm = datetime.now().strftime("%y%m")
    base = f"{COURSE_NO_PREFIX}{yymm}"
    max_seq = db.scalar(select(func.max(Course.course_no)).where(Course.course_no.like(f"{base}%")))
    start = int(max_seq[-4:]) + 1 if max_seq else 1
    for seq in range(start, 10000):
        candidate = f"{base}{seq:04d}"
        exists = db.scalar(
            select(func.count()).select_from(Course).where(Course.course_no == candidate)
        )
        if not exists:
            return candidate
    raise HTTPException(status_code=409, detail="course_no sequence exhausted")


@router.get("")
def list_courses(
    status: CourseStatus | None = Query(default=None),
    category: str | None = Query(default=None, max_length=30),
    audience: str | None = Query(default=None, max_length=30),
    keyword: str | None = Query(default=None, max_length=100),
    sort: str | None = Query(default=None, pattern="^(updated_at|sort_weight)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> CourseListOut:
    q = _scoped_query(db, scope)
    if status is not None:
        q = q.where(Course.status == status)
    if category is not None:
        q = q.where(Course.category == category)
    if audience is not None:
        q = q.where(Course.audience == audience)
    if keyword:
        like = f"%{keyword}%"
        q = q.where(or_(Course.title.ilike(like), Course.course_no.ilike(like)))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    order_col = Course.sort_weight.desc() if sort == "sort_weight" else Course.updated_at.desc()
    rows = db.scalars(q.order_by(order_col, Course.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return CourseListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[
            CourseOut(
                id=r.id, course_no=r.course_no, title=r.title, description=r.description,
                category=r.category, audience=r.audience, status=r.status,
                sort_weight=r.sort_weight, created_at=r.created_at, updated_at=r.updated_at,
            )
            for r in rows
        ],
    )


@router.post("", status_code=201)
def create_course(
    body: CourseCreate,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> CourseDetailOut:
    course = Course(
        org_id=scope.org_id,
        site_id=scope.site_id,
        course_no=_next_course_no(db, scope.org_id),
        title=body.title,
        description=body.description,
        category=body.category,
        audience=body.audience,
        status="draft",
        sort_weight=body.sort_weight,
        created_by=scope.user_id,
    )
    db.add(course)
    db.flush()
    db.commit()
    return _detail_out(db, course)


@router.get("/{course_id}")
def get_course(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> CourseDetailOut:
    course = _get_scoped(db, scope, course_id)
    return _detail_out(db, course)


@router.patch("/{course_id}")
def patch_course(
    course_id: uuid.UUID,
    body: CoursePatch,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> CourseDetailOut:
    course = _get_scoped(db, scope, course_id)
    forbidden = patch_forbidden_fields(body)
    if course.status == "published" and forbidden:
        raise HTTPException(
            status_code=409,
            detail=f"published course only allows sort_weight; forbidden fields: {', '.join(forbidden)}",
        )
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if data:
        for key, value in data.items():
            setattr(course, key, value)
        db.commit()
    return _detail_out(db, course)


@router.delete("/{course_id}")
def delete_course(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> dict:
    course = _get_scoped(db, scope, course_id)
    if course.status not in ("draft", "archived"):
        raise HTTPException(
            status_code=409,
            detail=f"only draft or archived courses can be deleted; current status: {course.status}",
        )
    from datetime import datetime, timezone

    course.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return {"deleted": True, "id": str(course.id)}


@router.post("/{course_id}/duplicate", status_code=201)
def duplicate_course(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> DuplicateOut:
    source = _get_scoped(db, scope, course_id)
    copy = Course(
        org_id=source.org_id,
        site_id=source.site_id,  # scope.site_id is identical by definition
        course_no=_next_course_no(db, scope.org_id),
        title=source.title,
        description=source.description,
        category=source.category,
        audience=source.audience,
        status="draft",
        sort_weight=source.sort_weight,
        created_by=scope.user_id,
    )
    db.add(copy)
    db.flush()

    # clone agenda rows; do NOT clone periods or registrations (order scope)
    for item in db.scalars(
        select(CourseAgenda).where(
            CourseAgenda.course_id == source.id, CourseAgenda.deleted_at.is_(None)
        ).order_by(CourseAgenda.position)
    ):
        db.add(
            CourseAgenda(
                org_id=item.org_id,
                site_id=item.site_id,
                course_id=copy.id,
                position=item.position,
                title=item.title,
                content=item.content,
            )
        )
    for link in db.scalars(
        select(CourseInstructor).where(
            CourseInstructor.course_id == source.id, CourseInstructor.deleted_at.is_(None)
        )
    ):
        db.add(
            CourseInstructor(
                org_id=link.org_id,
                site_id=link.site_id,
                course_id=copy.id,
                instructor_id=link.instructor_id,
                role=link.role,
            )
        )
    db.commit()
    return DuplicateOut(id=copy.id, course_no=copy.course_no, title=copy.title, status=copy.status)


@router.put("/{course_id}/instructors")
def replace_instructors(
    course_id: uuid.UUID,
    body: LecturersReplaceIn,
    db: Session = Depends(get_db),
    scope: SiteScope = Depends(get_site_scope),
) -> CourseDetailOut:
    course = _get_scoped(db, scope, course_id)

    leads = sum(1 for ref in body.lecturers if ref.role == "lead")
    if leads < 1:
        raise HTTPException(status_code=422, detail="at least one lead instructor is required")

    ref_ids = [ref.instructor_id for ref in body.lecturers]
    instructors = {
        i.id: i
        for i in db.scalars(
            select(Instructor).where(
                Instructor.id.in_(ref_ids),
                Instructor.site_id == scope.site_id,
                Instructor.deleted_at.is_(None),
            )
        )
    }
    for ref in body.lecturers:
        instructor = instructors.get(ref.instructor_id)
        if instructor is None:
            raise HTTPException(status_code=422, detail="instructor not found in this club")
        if instructor.status != "active":
            raise HTTPException(
                status_code=422,
                detail=f"deactivated instructor cannot be linked: {instructor.name}",
            )

    # wholesale replacement: soft-delete existing links, insert the new set
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    for link in db.scalars(
        select(CourseInstructor).where(
            CourseInstructor.course_id == course.id, CourseInstructor.deleted_at.is_(None)
        )
    ):
        link.deleted_at = now
    for ref in body.lecturers:
        db.add(
            CourseInstructor(
                org_id=scope.org_id,
                site_id=scope.site_id,
                course_id=course.id,
                instructor_id=ref.instructor_id,
                role=ref.role,
            )
        )
    db.commit()
    return _detail_out(db, course)


def _detail_out(db: Session, course: Course) -> CourseDetailOut:
    agenda = db.scalars(
        select(CourseAgenda)
        .where(CourseAgenda.course_id == course.id, CourseAgenda.deleted_at.is_(None))
        .order_by(CourseAgenda.position)
    ).all()
    links = db.scalars(
        select(CourseInstructor).where(
            CourseInstructor.course_id == course.id, CourseInstructor.deleted_at.is_(None)
        )
    ).all()
    instructors_map = {}
    link_ids = [l.instructor_id for l in links]
    if link_ids:
        instructors_map = {
            i.id: i
            for i in db.scalars(
                select(Instructor).where(
                    Instructor.id.in_(link_ids),
                    Instructor.deleted_at.is_(None),
                )
            )
        }
    periods = db.scalars(
        select(CoursePeriod)
        .where(CoursePeriod.course_id == course.id, CoursePeriod.deleted_at.is_(None))
        .order_by(CoursePeriod.starts_at)
    ).all()
    return CourseDetailOut(
        id=course.id, course_no=course.course_no, title=course.title,
        description=course.description, category=course.category, audience=course.audience,
        status=course.status, sort_weight=course.sort_weight,
        created_at=course.created_at, updated_at=course.updated_at,
        agenda=[
            AgendaItemOut(id=a.id, position=a.position, title=a.title, content=a.content)
            for a in agenda
        ],
        instructors=[
            InstructorRefOut(
                instructor_id=l.instructor_id,
                name=instructors_map[l.instructor_id].name if l.instructor_id in instructors_map else "",
                role=l.role,
                status=instructors_map[l.instructor_id].status if l.instructor_id in instructors_map else "",
            )
            for l in links
        ],
        periods=[
            PeriodSummary(id=p.id, period_no=p.period_no, starts_at=p.starts_at, ends_at=p.ends_at)
            for p in periods
        ],
    )
