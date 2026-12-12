from typing import Literal
from pydantic import BaseModel, Field


class PreviewRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    path: str = Field(min_length=1, max_length=350)
    operation: Literal["create", "replace", "delete", "mkdir"]
    content: str = Field(default="", max_length=260000)


class ApplyRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
