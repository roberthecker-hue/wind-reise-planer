from typing import Literal

from pydantic import BaseModel, Field

AlertStatus = Literal["active", "muted", "off"]
WingfoilStatus = Literal["good", "marginal", "none"]


class SpotCreate(BaseModel):
  name: str = Field(..., min_length=1, max_length=120)
  region: Literal["ostsee", "nordsee"]
  drive_minutes_from_hh: int | None = Field(default=None, ge=10, le=600)
  best_wind_dirs: str = Field(..., min_length=1, max_length=60)
  min_knots: float = Field(..., ge=1.0, le=60.0)
  bus_overnight_ok: bool = True
  alert_status: AlertStatus = "active"
  has_swell: bool = False
  live_station_name: str | None = Field(default=None, max_length=120)
  live_station_distance_km: float | None = Field(default=None, ge=0.0, le=500.0)
  latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
  longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
  overnight_spot_name: str | None = Field(default=None, max_length=140)
  overnight_spot_info: str | None = Field(default=None, max_length=260)
  overnight_spot_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
  overnight_spot_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
  overnight_distance_km: float | None = Field(default=None, ge=0.0, le=200.0)
  overnight_drive_minutes: int | None = Field(default=None, ge=0, le=180)


class SpotUpdate(BaseModel):
  name: str | None = Field(default=None, min_length=1, max_length=120)
  region: Literal["ostsee", "nordsee"] | None = None
  drive_minutes_from_hh: int | None = Field(default=None, ge=10, le=600)
  best_wind_dirs: str | None = Field(default=None, min_length=1, max_length=60)
  min_knots: float | None = Field(default=None, ge=1.0, le=60.0)
  bus_overnight_ok: bool | None = None
  alert_status: AlertStatus | None = None
  has_swell: bool | None = None
  live_station_name: str | None = Field(default=None, max_length=120)
  live_station_distance_km: float | None = Field(default=None, ge=0.0, le=500.0)
  latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
  longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
  overnight_spot_name: str | None = Field(default=None, max_length=140)
  overnight_spot_info: str | None = Field(default=None, max_length=260)
  overnight_spot_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
  overnight_spot_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
  overnight_distance_km: float | None = Field(default=None, ge=0.0, le=200.0)
  overnight_drive_minutes: int | None = Field(default=None, ge=0, le=180)


class SpotResponse(SpotCreate):
  id: int
  drive_minutes_from_hh: int


class Spot(SpotResponse):
  pass


class SpotLookupResponse(BaseModel):
  resolved_name: str
  latitude: float
  longitude: float
  drive_minutes_from_hh: int
  distance_km_from_hh: float
  suggested_region: Literal["ostsee", "nordsee"]
  geocode_source: str
  routing_source: str


class ForecastCreate(BaseModel):
  spot_id: int = Field(..., ge=1)
  forecast_at: str = Field(..., min_length=4, max_length=40)
  wind_knots: float = Field(..., ge=0.0, le=80.0)
  gust_knots: float | None = Field(default=None, ge=0.0, le=100.0)
  wind_dir: str = Field(..., min_length=1, max_length=10)
  temp_c: float | None = Field(default=None, ge=-30.0, le=50.0)
  wave_height_m: float | None = Field(default=None, ge=0.0, le=20.0)
  wave_period_s: float | None = Field(default=None, ge=0.0, le=30.0)
  wave_dir: str | None = Field(default=None, max_length=10)
  weather_code: int | None = Field(default=None, ge=0, le=99)
  temp_min_c: float | None = Field(default=None, ge=-40.0, le=55.0)
  temp_max_c: float | None = Field(default=None, ge=-40.0, le=55.0)
  sunrise: str | None = Field(default=None, max_length=40)
  sunset: str | None = Field(default=None, max_length=40)
  water_temp_c: float | None = Field(default=None, ge=-5.0, le=40.0)


class ForecastResponse(ForecastCreate):
  id: int


class Forecast(ForecastResponse):
  pass


class LiveWindReadingCreate(BaseModel):
  measured_at: str = Field(..., min_length=4, max_length=40)
  wind_knots: float | None = Field(default=None, ge=0.0, le=80.0)
  gust_knots: float | None = Field(default=None, ge=0.0, le=100.0)
  live_knots: float | None = Field(default=None, ge=0.0, le=100.0)
  wind_dir: str | None = Field(default=None, max_length=10)
  temp_c: float | None = Field(default=None, ge=-30.0, le=50.0)


class LiveWindReadingResponse(LiveWindReadingCreate):
  id: int
  spot_id: int


class HourlyForecastSlot(BaseModel):
  hour: int
  label: str
  forecast_at: str | None = None
  wingfoil_status: WingfoilStatus | None = None
  wind_knots: float | None = None
  gust_knots: float | None = None
  wind_dir: str | None = None
  wind_dir_deg: int | None = None
  temp_c: float | None = None
  weather_code: int | None = None
  weather_label: str | None = None
  wave_height_m: float | None = None
  wave_period_s: float | None = None
  wave_dir: str | None = None
  wave_dir_deg: int | None = None
  water_temp_c: float | None = None
  is_daylight: bool = True
  data_status: str = "ok"


class DailyMatrixColumn(BaseModel):
  date: str
  weekday_short: str
  day_number: str
  label: str
  is_active: bool = False
  wingfoil_status: WingfoilStatus
  wind_knots: float | None = None
  gust_knots: float | None = None
  wind_dir: str | None = None
  wind_dir_deg: int | None = None
  temp_c: float | None = None
  temp_max_c: float | None = None
  temp_min_c: float | None = None
  weather_code: int | None = None
  weather_label: str | None = None
  sunrise: str | None = None
  sunset: str | None = None
  daylight_wind_hours: int = 0
  max_consecutive_wind_hours: int = 0
  wave_height_m: float | None = None
  wave_period_s: float | None = None
  wave_dir: str | None = None
  wave_dir_deg: int | None = None
  water_temp_c: float | None = None
  hourly: list[HourlyForecastSlot] = Field(default_factory=list)


class LiveWindPoint(BaseModel):
  time_label: str
  measured_at: str
  wind_knots: float | None = None
  gust_knots: float | None = None
  live_knots: float | None = None
  wind_dir: str | None = None
  wind_dir_deg: int | None = None
  temp_c: float | None = None


class LiveWindSummary(BaseModel):
  available: bool = False
  status: str = "nicht geloggt"
  station_name: str | None = None
  distance_km: float | None = None
  temp_c: float | None = None
  updated_at: str | None = None
  current_wind_knots: float | None = None
  current_gust_knots: float | None = None
  current_live_knots: float | None = None
  current_wind_dir: str | None = None
  current_wind_dir_deg: int | None = None
  series: list[LiveWindPoint] = Field(default_factory=list)


class SpotBoardItem(BaseModel):
  spot: SpotResponse
  alert_status: AlertStatus
  active_date: str | None = None
  swell_available: bool = False
  daily_matrix: list[DailyMatrixColumn] = Field(default_factory=list)
  live_wind: LiveWindSummary
  data_status: str = "ok"


class SpotBoardResponse(BaseModel):
  generated_at: str
  spots: list[SpotBoardItem] = Field(default_factory=list)


class WeatherSyncItemResult(BaseModel):
  spot_id: int
  spot_name: str
  latitude: float
  longitude: float
  forecasts_saved: int = 0
  swell_points_saved: int = 0
  live_readings_saved: int = 0
  station_name: str | None = None
  station_distance_km: float | None = None
  sources_used: list[str] = Field(default_factory=list)
  warnings: list[str] = Field(default_factory=list)


class WeatherSyncBatchResponse(BaseModel):
  synced_at: str
  results: list[WeatherSyncItemResult] = Field(default_factory=list)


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
  latency_s: float | None = None
  input_tokens: int | None = None
  output_tokens: int | None = None
  total_tokens: int | None = None
  usage_status: str = "nicht geloggt"


class SpotTripEvaluation(BaseModel):
  spot_id: int
  spot_name: str
  region: Literal["ostsee", "nordsee"]
  drive_minutes_from_hh: int
  bus_overnight_ok: bool
  good_days_count: int
  consecutive_wind_days: int
  best_window_dates: list[str] = Field(default_factory=list)
  best_window_label: str | None = None
  max_wind_knots: float | None = None
  avg_wind_knots: float | None = None
  max_gust_knots: float | None = None
  dominant_wind_dir: str | None = None
  recommended_nights: int = 0
  stay_overnight: bool = False
  total_wind_hours: int = 0
  round_trip_minutes: int = 0
  traffic_delay_minutes: int = 0
  wind_to_drive_ratio: float = 0.0
  score: float = 0.0


class TrafficAlertItem(BaseModel):
  road_id: str
  category: Literal["warning", "closure"]
  title: str
  subtitle: str | None = None
  description: str | None = None
  is_blocked: bool = False


class RegionTrafficSummary(BaseModel):
  region: Literal["ostsee", "nordsee"]
  roads: list[str] = Field(default_factory=list)
  status: Literal["ok", "warning", "closure", "nicht geloggt"] = "nicht geloggt"
  warning_count: int = 0
  closure_count: int = 0
  estimated_delay_minutes: int = 0
  fetched_at: str | None = None
  alerts: list[TrafficAlertItem] = Field(default_factory=list)


class TrafficStatusResponse(BaseModel):
  ostsee: RegionTrafficSummary
  nordsee: RegionTrafficSummary


class LiveTripRecommendationResponse(BaseModel):
  generated_at: str
  selected_start_date: str | None = None
  max_nights: int
  min_session_hours: int = 2
  daylight_only: bool = True
  worth_going: bool
  trip_type: Literal["bus_trip", "day_trip", "stay_home"]
  recommended_region: Literal["ostsee", "nordsee", "keine"]
  best_spot: SpotTripEvaluation | None = None
  top_spots: list[SpotTripEvaluation] = Field(default_factory=list)
  ostsee_best: SpotTripEvaluation | None = None
  nordsee_best: SpotTripEvaluation | None = None
  stay_overnight: bool
  recommended_nights: int
  headline: str
  reason: str
  comparison_note: str | None = None
  traffic_note: str | None = None
  traffic_by_region: dict[str, RegionTrafficSummary] = Field(default_factory=dict)
  available_dates: list[str] = Field(default_factory=list)


class WindDirCoverageItem(BaseModel):
  direction: str
  total_count: int
  specific_count: int
  status: Literal["gap", "low", "good"]


class SpotCoverageResponse(BaseModel):
  region: Literal["ostsee", "nordsee"] | None = None
  total_spots: int
  wildcard_spots: list[str] = Field(default_factory=list)
  directions: list[WindDirCoverageItem] = Field(default_factory=list)
  underrepresented_dirs: list[str] = Field(default_factory=list)
  gap_summary: str


class SpotSuggestionLLMItem(BaseModel):
  name: str = Field(..., min_length=1, max_length=120)
  region: Literal["ostsee", "nordsee"]
  best_wind_dirs: str = Field(..., min_length=1, max_length=60)
  min_knots: float = Field(default=12.0, ge=8.0, le=25.0)
  bus_overnight_ok: bool = True
  bus_overnight_info: str = Field(default="", max_length=220)
  nearby_campsite_name: str | None = Field(default=None, max_length=120)
  requires_ferry: bool = False
  estimated_drive_minutes_from_hh: int = Field(..., ge=20, le=600)
  spot_character: str = Field(..., min_length=1, max_length=80)
  why_it_fits: str = Field(..., min_length=1, max_length=320)


class SpotSuggestionBatchOutput(BaseModel):
  suggestions: list[SpotSuggestionLLMItem] = Field(default_factory=list)


class SpotSuggestRequest(BaseModel):
  region: Literal["ostsee", "nordsee"] | None = None
  max_drive_minutes: int | None = Field(default=None, ge=30, le=600)
  bus_overnight_only: bool = False
  no_ferry: bool = True
  focus_gaps: bool = True
  preference: str | None = Field(default=None, max_length=240)
  exclude_names: list[str] = Field(default_factory=list, max_length=40)
  count: int = Field(default=4, ge=1, le=6)
  model: str | None = Field(default=None, max_length=120)


class SpotSuggestionItem(SpotSuggestionLLMItem):
  fills_wind_gaps: list[str] = Field(default_factory=list)


class SpotSuggestResponse(BaseModel):
  coverage: SpotCoverageResponse
  suggestions: list[SpotSuggestionItem] = Field(default_factory=list)
  model_name: str
  latency_s: float | None = None
  total_tokens: int | None = None


class OvernightTipLLMOutput(BaseModel):
  overnight_spot_name: str = Field(..., min_length=1, max_length=140)
  overnight_spot_info: str = Field(..., min_length=1, max_length=260)
  estimated_distance_km: float | None = Field(default=None, ge=0.0, le=50.0)
  estimated_drive_minutes: int | None = Field(default=None, ge=0, le=60)


class SpotOvernightTipResponse(BaseModel):
  spot: SpotResponse
  source: Literal["openstreetmap", "ai", "ai+geocoding"]