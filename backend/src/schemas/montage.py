from typing import Any

from pydantic import BaseModel, Field


class MontageForm(BaseModel):
    payload: dict[str, Any]


class CutForm(BaseModel):
    segments: list[dict[str, Any]]


class RightsForm(BaseModel):
    rights: list[dict[str, Any]]


class ApprovalForm(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class ReleaseForm(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=80)
