from typing import Literal
from pydantic import BaseModel, Field

TestPreset = Literal[
    "python_syntax", "python_run", "pytest", "node_check", "node_run",
    "npm_test", "npm_build", "java_compile", "java_run"
]

class CreateRun(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    instruction: str = Field(min_length=8, max_length=3000)
    test_preset: TestPreset = "pytest"
    test_target: str = Field(default="", max_length=350)

class AuthorizeRun(BaseModel):
    reviewed_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    scope_acknowledged: Literal[True]
