"""Pydantic request and response schemas."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class SendCodeRequest(BaseModel):
    phone: str = Field(..., min_length=5, max_length=32, description="Phone number with country code, e.g. +85512345678")
    api_id: int = Field(..., gt=0)
    api_hash: str = Field(..., min_length=8, max_length=128)


class VerifyCodeRequest(BaseModel):
    phone: str = Field(..., min_length=5, max_length=32)
    code: str = Field(..., min_length=3, max_length=16)
    password: Optional[str] = Field(default=None, description="2FA password if enabled")


class ScrapeRequest(BaseModel):
    account_id: int = Field(..., gt=0)
    source_group: str = Field(..., min_length=1, description="Group @username, t.me link, or numeric chat ID")
    limit: int = Field(default=500, ge=0, le=50000, description="Max members to extract (0 = all available)")
    mode: Literal["fast", "deep", "recent"] = Field(
        default="deep",
        description="fast=single paginated pass, deep=paginated + a-z/0-9 search shards, recent=recently active first",
    )
    skip_bots: bool = True
    skip_deleted: bool = True
    require_username: bool = False
    active_only: bool = False
    auto_flood_wait: bool = True
    max_flood_wait: int = Field(default=120, ge=10, le=600)
    max_retries: int = Field(default=5, ge=1, le=15)


class InviteStartRequest(BaseModel):
    account_id: int = Field(..., gt=0)
    target_group: str = Field(..., min_length=1, description="Target Group or Channel @username, link, or numeric ID")
    source_group: Optional[str] = Field(default=None, description="Filter scraped members by source group")
    member_ids: Optional[List[int]] = Field(default=None, description="Specific member row IDs to invite")
    max_invites: int = Field(default=20, ge=1, le=1000)
    daily_limit: int = Field(default=40, ge=1, le=200, description="Safety cap on invites per account per 24h")
    delay_min: float = Field(default=25.0, ge=2.0, le=300.0)
    delay_max: float = Field(default=45.0, ge=2.0, le=600.0)
    batch_rest_every: int = Field(default=10, ge=0, le=100, description="Extra cooling break every N added members (0=off)")
    skip_already_added: bool = True
    safe_mode: bool = True


class ImportMembersRequest(BaseModel):
    filename: Optional[str] = Field(default=None, description="Uploaded filename (.xlsx, .csv, or .txt)")
    content_base64: Optional[str] = Field(default=None, description="Base64-encoded file bytes")
    raw_ids: Optional[str] = Field(default=None, description="Pasted User IDs separated by newline, comma, or space")
    source_group: Optional[str] = Field(default=None, max_length=120, description="Label to save imported members under")
