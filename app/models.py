from typing import Literal, Optional
from pydantic import BaseModel, Field


class SpotCreate(BaseModel):
  name: str = Field(..., min_length=1)
  region: Literal["ostsee", "nordsee"]
  drive_minutes_from_hh: int = Field(..., gt=0)
  best_wind_dirs: str = Field(..., min_length=1)
  min_knots: float = Field(..., gt=0)
  bus_overnight_ok: bool = True


class SpotUpdate(BaseModel):
  name: Optional[str] = Field(default=None, min_length=1)
  region: Optional[Literal["ostsee", "nordsee"]] = None
  drive_minutes_from_hh: Optional[int] = Field(default=None, gt=0)
  best_wind_dirs: Optional[str] = Field(default=None, min_length=1)
  min_knots: Optional[float] = Field(default=None, gt=0)
  bus_overnight_ok: Optional[bool] = None


class Spot(SpotCreate):
  id: int


class ForecastCreate(BaseModel):
  spot_id: int = Field(..., gt=0)
  forecast_at: str = Field(..., min_length=1)
  wind_knots: float = Field(..., ge=0)
  gust_knots: Optional[float] = Field(default=None, ge=0)
  wind_dir: str = Field(..., min_length=1)
  temp_c: Optional[float] = None


class Forecast(ForecastCreate):
  id: int


class TripAdviceOutput(BaseModel):
  recommended_region: Literal["ostsee", "nordsee", "keine"]
  best_spot_name: Optional[str] = None
  stay_overnight: bool
  nights: int = Field(..., ge=0, le=2)
  summary: str = Field(..., min_length=1)
  alternative_program: str = Field(..., min_length=1)


class Recommendation(BaseModel):
  id: int
  spot_id: Optional[int] = None
  created_at: str
  recommended_region: str
  stay_overnight: bool
  nights: int
  summary: str
  alternative_program: Optional[str] = None
  model_name: Optional[str] = None
  prompt_version: Optional[str] = None