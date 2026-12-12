"""Requests: human-selected repair scope; no arbitrary executable commands."""
from typing import Literal
from pydantic import BaseModel, Field


class CreateRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    instruction: str = Field(min_length=8, max_length=1400)
    allowed_paths: list[str] = Field(min_length=1, max_length=4)
    test_preset: Literal["pytest"] = "pytest"


class AuthorizeRequest(BaseModel):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    scope_acknowledged: Literal[True]
