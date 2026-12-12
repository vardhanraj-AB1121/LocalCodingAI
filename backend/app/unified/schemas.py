from typing import Literal
from pydantic import BaseModel, Field

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)

class GrantRequest(BaseModel):
    project: str = Field(min_length=1, max_length=80)
    acknowledged: Literal[True]

class ConversationCreate(BaseModel):
    project: str = Field(min_length=1, max_length=80)

class AttachedText(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    content: str = Field(max_length=40000)

class SendRequest(BaseModel):
    conversation_id: str = Field(min_length=32, max_length=32)
    text: str = Field(min_length=2, max_length=6000)
    mode: Literal['auto','ask','build'] = 'auto'
    grant_token: str = Field(default='', max_length=150)
    attachments: list[AttachedText] = Field(default_factory=list, max_length=3)

class CancelRequest(BaseModel):
    grant_token: str = Field(min_length=10, max_length=150)
