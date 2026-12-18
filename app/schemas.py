from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def to_naive_utc(value: datetime) -> datetime:
    """Store every time as naive UTC so SQLite and Postgres behave the same."""
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class DistrictIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class DistrictOut(DistrictIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ReadingIn(BaseModel):
    district_id: int
    observed_at: datetime
    pm25: float = Field(ge=0, le=2000)
    source: str = Field(default="manual", max_length=50)

    @field_validator("observed_at")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return to_naive_utc(v)


class ReadingUpdate(BaseModel):
    pm25: float | None = Field(default=None, ge=0, le=2000)
    source: str | None = Field(default=None, max_length=50)


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    district_id: int
    observed_at: datetime
    pm25: float
    source: str


class WeatherIn(BaseModel):
    district_id: int
    observed_at: datetime
    wind_speed: float = Field(ge=0, le=100)
    temperature: float = Field(ge=-60, le=60)

    @field_validator("observed_at")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return to_naive_utc(v)


class WeatherUpdate(BaseModel):
    wind_speed: float | None = Field(default=None, ge=0, le=100)
    temperature: float | None = Field(default=None, ge=-60, le=60)


class WeatherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    district_id: int
    observed_at: datetime
    wind_speed: float
    temperature: float


Profile = Literal["general", "child", "asthma", "runner"]
