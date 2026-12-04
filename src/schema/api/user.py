from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserProfileResponse(BaseModel):
    user_id: str
    email: str | None
    daily_credits_remaining: int
    credits_reset_at: datetime
    saved_papers_count: int
    saved_projects_count: int


class SavedPaperCreate(BaseModel):
    arxiv_id: str = Field(min_length=1, max_length=100)
    notes: str | None = None


class SavedPaperResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: str
    arxiv_id: str
    notes: str | None
    created_at: datetime


class SavedProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    tech_stack: list[str] = Field(default_factory=list, max_length=20)
    constraints: dict[str, Any] = Field(default_factory=dict)


class SavedProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: str
    name: str
    description: str
    tech_stack: list[str]
    constraints: dict[str, Any]
    created_at: datetime
