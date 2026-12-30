from typing import Optional

from pydantic import BaseModel, Field


class LoginBody(BaseModel):
    username: str
    password: str


class MonitorBody(BaseModel):
    name: str
    enabled: bool = True
    tag_strategy: str = Field("auto", pattern="^(auto|newest)$")


class MonitorPatch(BaseModel):
    enabled: Optional[bool] = None
    tag_strategy: Optional[str] = Field(None, pattern="^(auto|newest)$")


class CheckBody(BaseModel):
    name: Optional[str] = None
    auto_update: bool = True
    tag_strategy: Optional[str] = Field(None, pattern="^(auto|newest)$")


class UpdateBody(CheckBody):
    target_tag: Optional[str] = Field(
        None, pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$"
    )


class SettingsBody(BaseModel):
    schedule_mode: Optional[str] = Field(None, pattern="^(interval|cron)$")
    interval_hours: Optional[int] = Field(None, ge=1, le=168)
    cron: Optional[str] = None
    telegram_enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    prune_dangling: Optional[bool] = None
    upgrade_version_tags: Optional[bool] = None
    new_password: Optional[str] = None
