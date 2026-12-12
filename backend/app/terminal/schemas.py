from typing import Literal
from pydantic import BaseModel, Field

Preset = Literal[
    "python_syntax", "python_run", "pytest", "npm_test",
    "npm_lint", "npm_typecheck", "npm_build", "java_compile",
]

class PreviewRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    preset: Preset
    target: str = Field(default="", max_length=350)

class ApplyRequest(BaseModel):
    token: str = Field(min_length=24, max_length=120)
