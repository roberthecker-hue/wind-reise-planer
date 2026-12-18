from typing import Literal

from pydantic import BaseModel, Field


class SpotCreate(BaseModel):
  name: str = Field(..., min_length=1, max_length=120)
  region: Literal["ostsee", "nordsee"]
  drive_minutes_from_hh: int = Field(..., ge=10, le=600)
  best_wind_dirs: str = Field(..., min_length=1, max_length=60)
  min_knots: float = Field(..., ge=1.0, le=60.0)
  bus_overnight_ok: bool = True


class SpotUpdate(BaseModel):
  name: str | None = Field(default=None, min_length=1, max_length=120)
  region: Literal["ostsee", "nordsee"] | None = None
  drive_minutes_from_hh: int | None = Field(default=None, ge=10, le=600)
  best_wind_dirs: str | None = Field(default=None, min_length=1, max_length=60)
  min_knots: float | None = Field(default=None, ge=1.0, le=60.0)
  bus_overnight_ok: bool | None = None


class SpotResponse(SpotCreate):
  id: int


class Spot(SpotResponse):
  pass


class ForecastCreate(BaseModel):
  spot_id: int = Field(..., ge=1)
  forecast_at: str = Field(..., min_length=4, max_length=40)
  wind_knots: float = Field(..., ge=0.0, le=80.0)
  gust_knots: float | None = Field(default=None, ge=0.0, le=100.0)
  wind_dir: str = Field(..., min_length=1, max_length=10)
  temp_c: float | None = Field(default=None, ge=-30.0, le=50.0)


class ForecastResponse(ForecastCreate):
  id: int


class Forecast(ForecastResponse):
  pass


class TripAdviceOutput(BaseModel):
  recommended_region: Literal["ostsee", "nordsee", "keine"]
  best_spot_name: str | None = None
  stay_overnight: bool
  nights: int = Field(..., ge=0, le=5)
  summary: str
  alternative_program: str


class RecommendationCreateRequest(BaseModel):
  region: Literal["ostsee", "nordsee"] | None = None
  max_nights: int = Field(default=2, ge=0, le=5)
  model: str | None = Field(default=None, max_length=120)
  prompt_version: str = Field(default="w5-v2", min_length=1, max_length=40)
  temperature: float = Field(default=0.2, ge=0.0, le=2.0)
  max_output_tokens: int = Field(default=1500, ge=50, le=4000)


class RecommendationResponse(BaseModel):
  id: int
  spot_id: int | None
  created_at: str
  recommended_region: str
  stay_overnight: bool
  nights: int
  summary: str
  alternative_program: str
  model_name: str
  prompt_version: str
  temperature: float
  max_output_tokens: int