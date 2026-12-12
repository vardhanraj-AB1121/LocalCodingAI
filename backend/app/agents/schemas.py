"""Requests are deliberately narrow. Only an existing workspace is eligible."""
from typing import Literal
from pydantic import BaseModel, Field


class StartRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    instruction: str = Field(min_length=8, max_length=3000)


class TestRequest(BaseModel):
    preset: Literal[
        "python_syntax", "python_run", "pytest", "node_check", "node_run",
        "npm_test", "npm_build", "java_compile", "java_run"
    ]
    target: str = Field(default="", max_length=350)
