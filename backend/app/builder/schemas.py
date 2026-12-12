"""Stage 11 request schemas. Only known verification presets are accepted."""
from typing import Literal
from pydantic import BaseModel, Field


TestPreset = Literal[
    "python_syntax", "python_run", "pytest", "node_check", "node_run",
    "npm_test", "npm_build", "java_compile", "java_run",
]


class CreateRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    instruction: str = Field(min_length=8, max_length=2400)
    test_preset: TestPreset = "python_syntax"
    test_target: str = Field(default="", max_length=350)


class AuthorizeRequest(BaseModel):
    fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    scope_acknowledged: Literal[True]
