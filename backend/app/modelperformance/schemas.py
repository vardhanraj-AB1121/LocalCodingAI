"""Safe, closed set of benchmarking controls."""
from typing import Literal
from pydantic import BaseModel, Field


class BenchmarkRequest(BaseModel):
    profile: Literal["fast", "balanced", "extended"] = "balanced"
    repeats: int = Field(default=2, ge=1, le=3)
