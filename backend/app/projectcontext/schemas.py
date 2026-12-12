"""Bounded API inputs for project-scoped intelligence; source files remain read-only."""
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class IndexRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)


class NoteRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    kind: Literal["decision", "requirement", "convention", "finding"]
    title: str = Field(min_length=3, max_length=120)
    content: str = Field(min_length=3, max_length=2000)

    @field_validator("title", "content")
    @classmethod
    def ensure_content(cls, value: str):
        if not value.strip():
            raise ValueError("Cannot be blank")
        return value.strip()


class AskRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=3, max_length=850)
