from pydantic import BaseModel, Field, model_validator
from app.schemas import ChatMessage


class ProjectRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    semantic: bool = False


class SearchRequest(ProjectRequest):
    query: str = Field(min_length=1, max_length=250)


class ProjectChatRequest(ProjectRequest):
    messages: list[ChatMessage] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def require_user(self):
        if self.messages[-1].role != "user":
            raise ValueError("Last message must come from user")
        return self
