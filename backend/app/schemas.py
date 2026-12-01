from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Priority = Literal["low", "medium", "high"]
Status = Literal["todo", "in_progress", "completed"]


# ---------- Auth ----------
class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Name must be at least 2 characters")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str
    role: str = "user"
    is_active: bool = True
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


# ---------- Tasks ----------
class TaskBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    priority: Priority = "medium"
    status: Status = "todo"
    deadline: date | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Title cannot be empty")
        return v


class TaskCreate(TaskBase):
    parent_id: int | None = None
    goal_id: int | None = None
    estimated_hours: float | None = Field(default=None, ge=0, le=500)
    actual_hours: float | None = Field(default=None, ge=0, le=1000)
    depends_on: list[int] | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    priority: Priority | None = None
    status: Status | None = None
    deadline: date | None = None
    goal_id: int | None = None
    estimated_hours: float | None = Field(default=None, ge=0, le=500)
    actual_hours: float | None = Field(default=None, ge=0, le=1000)
    depends_on: list[int] | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    parent_id: int | None
    goal_id: int | None = None
    goal_title: str | None = None
    title: str
    description: str
    priority: str
    status: str
    deadline: date | None
    ai_generated: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    is_overdue: bool = False
    subtasks: list["TaskOut"] = []
    # v3
    estimated_hours: float | None = None
    actual_hours: float | None = None
    started_at: datetime | None = None
    depends_on: list[int] = []
    blocks: list[int] = []
    is_blocked: bool = False


class BreakdownIn(BaseModel):
    goal: str = Field(min_length=5, max_length=2000)
    deadline: date | None = None
    max_subtasks: int = Field(default=6, ge=2, le=12)


class SubtaskSuggestion(BaseModel):
    title: str
    description: str = ""
    priority: Priority = "medium"
    estimated_hours: float | None = None


class BreakdownOut(BaseModel):
    goal: str
    summary: str
    subtasks: list[SubtaskSuggestion]


class BreakdownSaveIn(BaseModel):
    goal: str = Field(min_length=1, max_length=200)
    goal_id: int | None = None
    description: str = Field(default="", max_length=5000)
    priority: Priority = "medium"
    deadline: date | None = None
    subtasks: list[SubtaskSuggestion] = Field(min_length=1, max_length=20)


# ---------- Goals ----------
class GoalIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    target_date: date | None = None
    status: Literal["active", "completed"] = "active"

    @field_validator("title")
    @classmethod
    def strip_title(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Title must be at least 2 characters")
        return v


class GoalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    target_date: date | None = None
    status: Literal["active", "completed"] | None = None


class GoalOut(BaseModel):
    id: int
    title: str
    description: str
    target_date: date | None
    status: str
    created_at: datetime
    total_tasks: int
    completed_tasks: int
    overdue_tasks: int
    progress: float
    days_left: int | None
    forecast: str  # on_track | at_risk | behind | done | no_data


# ---------- Admin ----------
class AdminUserUpdate(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


# ---------- Documents / RAG ----------
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    file_type: str
    size_bytes: int
    num_chunks: int
    num_chars: int
    status: str
    created_at: datetime


class ChunkOut(BaseModel):
    chunk_index: int
    text: str


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    document_ids: list[int] | None = None
    top_k: int | None = Field(default=None, ge=1, le=10)


class SourceOut(BaseModel):
    document_id: int
    filename: str
    chunk_index: int
    score: float
    text: str


class AskOut(BaseModel):
    question: str
    answer: str
    sources: list[SourceOut]
    llm_used: bool
    query_id: int


# ---------- Agent ----------
class AgentRunIn(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    session_id: int | None = None


class AgentStep(BaseModel):
    step: int
    action: str
    title: str
    detail: str = ""
    output: str = ""
    status: str = "done"


class AgentMessageOut(BaseModel):
    id: int
    role: str
    content: str
    trace: list[dict] = []
    created_at: datetime


class AgentSessionOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    context: dict = {}
    messages: list[AgentMessageOut] = []


class AgentRunOut(BaseModel):
    session_id: int
    reply: AgentMessageOut
    suggested_tasks: list[SubtaskSuggestion] = []
    sources: list[SourceOut] = []
    proposal: dict | None = None  # v3: changes awaiting the user's approval


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: str
    entity_type: str
    description: str
    created_at: datetime
