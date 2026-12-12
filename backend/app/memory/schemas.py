"""Validation and API shapes for Stage 3 memory."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class MemoryMessage(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=50000)
    createdAt: int = Field(ge=0)


class ConversationData(BaseModel):
    id: UUID
    title: str = Field(min_length=1, max_length=120)
    updatedAt: int = Field(ge=0)
    messages: list[MemoryMessage] = Field(max_length=300)

    @model_validator(mode="after")
    def check_message_ids(self):
        ids = [message.id for message in self.messages]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate message IDs")
        return self


class UserPreferences(BaseModel):
    language: str = Field(default="", max_length=100)
    framework: str = Field(default="", max_length=100)
    code_style: str = Field(default="", max_length=500)


class ProjectNoteCreate(BaseModel):
    project_key: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=10000)
