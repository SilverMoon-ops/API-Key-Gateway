import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class PlanCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    rate_per_sec: float = Field(gt=0)
    burst: int = Field(ge=1)
    monthly_quota: int = Field(ge=0)


class PlanOut(BaseModel):
    id: int
    name: str
    rate_per_sec: float
    burst: int
    monthly_quota: int


class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    plan: str


class PlanChange(BaseModel):
    plan: str


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str
    plan: str
    created_at: datetime


class KeyCreated(BaseModel):
    """The only response that ever contains a full key. It cannot be retrieved later."""

    key_id: uuid.UUID
    org_id: uuid.UUID
    prefix: str
    key: str
    created_at: datetime
    expires_at: datetime | None
