from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class LocationIn(BaseModel):
    location_precision: Literal["point", "area", "text", "unknown"]
    name: str | None = Field(None, max_length=120)
    lng: float | None = Field(None, ge=-180, le=180)
    lat: float | None = Field(None, ge=-90, le=90)
    radius_m: float | None = Field(None, gt=0, le=5000)
    location_note: str | None = Field(None, max_length=1000)

    @model_validator(mode="after")
    def check_location(self):
        if self.location_precision in ("point", "area") and (self.lng is None or self.lat is None):
            raise ValueError("point/area requires both lng and lat")
        if self.location_precision == "area" and self.radius_m is None:
            raise ValueError("area requires positive radius_m")
        if self.location_precision == "text" and not (self.name or self.location_note):
            raise ValueError("text requires a location name or note")
        if self.location_precision == "unknown" and any(v is not None for v in (self.lng, self.lat, self.radius_m)):
            raise ValueError("unknown must not include coordinates or radius")
        if self.location_precision != "area" and self.radius_m is not None:
            raise ValueError("radius_m is only valid for area")
        return self


class ReportIn(BaseModel):
    type: Literal["lost", "found"]
    item_name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=40)
    description: str = Field("", max_length=2000)
    occurred_at: datetime | None = None
    last_seen_at: datetime | None = None
    noticed_missing_at: datetime | None = None
    location: LocationIn

    @model_validator(mode="after")
    def check_report(self):
        for value in (self.occurred_at, self.last_seen_at, self.noticed_missing_at):
            if value is not None and value.utcoffset() is None:
                raise ValueError("times must include a timezone offset")
        if self.type == "found":
            if self.occurred_at is None:
                raise ValueError("found reports require occurred_at")
            if self.location.location_precision == "unknown":
                raise ValueError("found reports require a pickup location")
        if self.last_seen_at and self.noticed_missing_at and self.last_seen_at > self.noticed_missing_at:
            raise ValueError("last_seen_at must precede noticed_missing_at")
        return self
