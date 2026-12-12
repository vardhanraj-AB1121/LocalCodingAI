from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]

    content: str = Field(
        min_length=1,
        max_length=50000
    )


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=30
    )

    @model_validator(mode="after")
    def validate_last_message(self):
        if self.messages[-1].role != "user":
            raise ValueError(
                "The last message must come from the user."
            )

        return self


class ChatResponse(BaseModel):
    model: str
    content: str
    prompt_tokens: int
    generated_tokens: int
    tokens_per_second: float