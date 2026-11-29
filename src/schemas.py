"""Pydantic request/response schemas with length and enum validation."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .models import COURSE_AUDIENCES, COURSE_CATEGORIES, COURSE_STATUSES, INSTRUCTOR_ROLES

CourseStatus = Literal["draft", "published", "archived"]
CourseCategory = Literal["general", "management", "compliance", "skills"]
CourseAudience = Literal["all", "operators", "members", "managers"]
InstructorRole = Literal["lead", "assistant"]


class CourseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: CourseCategory
    audience: CourseAudience
    sort_weight: int = Field(default=0, ge=-10000, le=10000)


class CoursePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: CourseCategory | None = None
    audience: CourseAudience | None = None
    sort_weight: int | None = Field(default=None, ge=-10000, le=10000)


class AgendaItemIn(BaseModel):
    position: int = Field(ge=1, le=999)
    title: str = Field(min_length=1, max_length=200)
    content: str | None = Field(default=None, max_length=5000)


class AgendaItemOut(AgendaItemIn):
    id: uuid.UUID


class InstructorRefIn(BaseModel):
    instructor_id: uuid.UUID
    role: InstructorRole


class InstructorRefOut(BaseModel):
    instructor_id: uuid.UUID
    name: str
    role: str
    status: str


class PeriodSummary(BaseModel):
    id: uuid.UUID
    period_no: str
    starts_at: datetime
    ends_at: datetime


class CourseOut(BaseModel):
    id: uuid.UUID
    course_no: str
    title: str
    description: str | None
    category: str
    audience: str
    status: str
    sort_weight: int
    created_at: datetime
    updated_at: datetime


class CourseDetailOut(CourseOut):
    agenda: list[AgendaItemOut]
    instructors: list[InstructorRefOut]
    periods: list[PeriodSummary]


class CourseListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CourseOut]


class LecturersReplaceIn(BaseModel):
    lecturers: list[InstructorRefIn] = Field(min_length=1, max_length=20)


class DuplicateOut(BaseModel):
    id: uuid.UUID
    course_no: str
    title: str
    status: str


def patch_forbidden_fields(patch: CoursePatch) -> list[str]:
    """Fields explicitly present in the PATCH body other than sort_weight.

    model_fields_set (not exclude_none): an explicit null on a published
    course is still a modification attempt -> must trigger 409.
    """
    return sorted(k for k in patch.model_fields_set if k != "sort_weight")
