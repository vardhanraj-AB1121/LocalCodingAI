from pydantic import BaseModel, Field
from typing import Literal

PresetName = Literal[
    "python_syntax", "python_run", "pytest", "node_check", "node_run",
    "npm_test", "npm_build", "java_compile", "java_run"
]

class PreviewRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    preset: PresetName
    target: str = Field(default="", max_length=350)

class ApplyRequest(BaseModel):
    token: str = Field(min_length=24, max_length=120)
