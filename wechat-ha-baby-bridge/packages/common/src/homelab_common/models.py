from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str


class ErrorResponse(BaseModel):
    error: str
    message: str
    request_id: str = Field(description="Correlation identifier for safe support lookup")
