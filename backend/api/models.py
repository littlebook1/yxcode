"""Pydantic request/response models for the FastAPI server."""

from typing import Optional, Literal
from pydantic import BaseModel


class ChatRequest(BaseModel):
    session_id: str
    message: str
    current_file: Optional[str] = None
    cwd: str = "/"
    attached_files: list[str] = []
    model_override: Optional[str] = None   # None=混合模式；string=指定模型key
    mode: Literal["auto", "confirm", "plan"] = "auto"


class ResetRequest(BaseModel):
    session_id: str


class ResetMemoryRequest(BaseModel):
    session_id: str


class AbortRequest(BaseModel):
    session_id: str


class ConfirmRequest(BaseModel):
    session_id: str
    confirm_id: str
    approved: bool


class HealthResponse(BaseModel):
    status: str  # "ok"


class SkillInfo(BaseModel):
    name: str
    description: str


class SkillsResponse(BaseModel):
    skills: list[str]


class SessionSummary(BaseModel):
    id: str
    created_at: str
    message_count: int
    preview: str


class SessionsResponse(BaseModel):
    sessions: list[SessionSummary]
