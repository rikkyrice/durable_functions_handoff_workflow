from pydantic import BaseModel

class UserContext(BaseModel):
    user_id: str
    input: str
    timestamp: str

class TopicSessionId(BaseModel):
    name: str
    key: str

class TopicEntity(BaseModel):
    active: str
    sessions: dict[str, TopicSessionId | None] = {}
    iteration: int = 0

class OperatorResponse(BaseModel):
    handoff_agent: str | None = None
    message: str
