import importlib
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from openai import LengthFinishReasonError, OpenAIError
import pytest

from app.models import (
    OvernightTipLLMOutput,
    SpotSuggestionBatchOutput,
    SpotSuggestionLLMItem,
    TripAdviceOutput,
)


class _DummyUsage:

  def __init__(self, prompt_tokens=120, completion_tokens=45, total_tokens=165):
    self.prompt_tokens = prompt_tokens
    self.completion_tokens = completion_tokens
    self.total_tokens = total_tokens


class _DummyCompletion:

  def __init__(self, parsed: TripAdviceOutput, usage=None):
    self.choices = [SimpleNamespace(message=SimpleNamespace(parsed=parsed))]
    self.usage = usage


class _DummyCompletions:

  def __init__(self, parsed: TripAdviceOutput, usage=None, error=None):
    self._parsed = parsed
    self._usage = usage
    self._error = error

  def parse(self, **kwargs):
    if self._error is not None:
      raise self._error
    return _DummyCompletion(self._parsed, usage=self._usage)


class _DummyClient:

  def __init__(
      self,
      api_key: str,
      parsed: TripAdviceOutput | None = None,
      usage=None,
      error=None,
      **kwargs,
  ):
    self.api_key = api_key
    self.chat = SimpleNamespace(
        completions=_DummyCompletions(parsed, usage=usage, error=error)
    )


@pytest.fixture
def client(tmp_path, monkeypatch):
  db_path = tmp_path / "test_windplaner.db"
  monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
  monkeypatch.setenv("OPENAI_API_KEY", "test-key")
  monkeypatch.setenv("USE_OPENROUTER", "false")

  import app.ai.advisor as advisor_module
  import app.db as db_module
  import app.main as main_module
  import app.routes as routes_module
  import app.services.planner as planner_module

  importlib.reload(db_module)
  importlib.reload(planner_module)
  importlib.reload(advisor_module)
  importlib.reload(routes_module)
  importlib.reload(main_module)

  with TestClient(main_module.app) as test_client:
    yield test_client, advisor_module


def test_health_and_spots_crud(client):
  test_client, _ = client

  health = test_client.get("/health")
  assert health.status_code == 200
  assert health.json() == {"status": "ok"}

  created = test_client.post(
      "/spots",
      json={
          "name": "Meldorfer Hafen",
          "region": "nordsee",
          "drive_minutes_from_hh": 75,
          "best_wind_dirs": "S,SW,W",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
          "alert_status": "active",
          "has_swell": True,
          "live_station_name": "Buesum Molenkopf",
          "live_station_distance_km": 11.4,
      },
  )
  assert created.status_code == 201
  created_data = created.json()
  spot_id = created_data["id"]
  assert created_data["alert_status"] == "active"
  assert created_data["has_swell"] is True
  assert created_data["live_station_name"] == "Buesum Molenkopf"

  listed = test_client.get("/spots?region=nordsee")
  assert listed.status_code == 200
  assert len(listed.json()) == 1
  assert listed.json()[0]["name"] == "Meldorfer Hafen"

  updated = test_client.put(
      f"/spots/{spot_id}",
      json={"best_wind_dirs": "ALL", "alert_status": "muted"},
  )
  assert updated.status_code == 200
  assert updated.json()["best_wind_dirs"] == "ALL"
  assert updated.json()["alert_status"] == "muted"

  deleted = test_client.delete(f"/spots/{spot_id}")
  assert deleted.status_code == 204


def test_spot_board_matrix_hourly_swell_and_live_wind(client):
  test_client, _ = client

  # Spot with swell and live wind
  spot_res = test_client.post(
      "/spots",
      json={
          "name": "Strukkamp / Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 115,
          "best_wind_dirs": "W,NW,SW",
          "min_knots": 14.0,
          "bus_overnight_ok": True,
          "has_swell": True,
          "live_station_name": "Fehmarnsund",
          "live_station_distance_km": 4.2,
      },
  )
  assert spot_res.status_code == 201
  spot_id = spot_res.json()["id"]

  # Spot without forecasts or live data (fallback check)
  empty_spot_res = test_client.post(
      "/spots",
      json={
          "name": "Selenter See",
          "region": "ostsee",
          "drive_minutes_from_hh": 85,
          "best_wind_dirs": "ALL",
          "min_knots": 12.0,
          "bus_overnight_ok": False,
      },
  )
  assert empty_spot_res.status_code == 201
  empty_spot_id = empty_spot_res.json()["id"]

  forecasts = [
      {
          "spot_id": spot_id,
          "forecast_at": "2026-12-19T10:00:00",
          "wind_knots": 15.0,
          "gust_knots": 20.0,
          "wind_dir": "NW",
          "temp_c": 6.0,
          "wave_height_m": 0.9,
          "wave_period_s": 5.0,
          "wave_dir": "NW",
      },
      {
          "spot_id": spot_id,
          "forecast_at": "2026-12-19T14:00:00",
          "wind_knots": 18.0,
          "gust_knots": 24.0,
          "wind_dir": "W",
          "temp_c": 6.5,
          "wave_height_m": 1.1,
          "wave_period_s": 6.0,
          "wave_dir": "W",
      },
      {
          "spot_id": spot_id,
          "forecast_at": "2026-12-20T12:00:00",
          "wind_knots": 8.0,
          "gust_knots": 10.0,
          "wind_dir": "O",
          "temp_c": 4.0,
      },
  ]
  for fc in forecasts:
    res = test_client.post("/forecasts", json=fc)
    assert res.status_code == 201

  live_points = [
      {
          "measured_at": "2026-12-19T10:00:00",
          "wind_knots": 14.5,
          "gust_knots": 19.0,
          "live_knots": 15.2,
          "wind_dir": "NW",
          "temp_c": 5.8,
      },
      {
          "measured_at": "2026-12-19T11:00:00",
          "wind_knots": 16.0,
          "gust_knots": 21.5,
          "live_knots": 16.8,
          "wind_dir": "W",
          "temp_c": 6.1,
      },
  ]
  for pt in live_points:
    res = test_client.post(f"/spots/{spot_id}/live-wind", json=pt)
    assert res.status_code == 201

  board_res = test_client.get("/spots/board")
  assert board_res.status_code == 200
  board = board_res.json()
  assert len(board["spots"]) == 2

  strukkamp = next(item for item in board["spots"] if item["spot"]["id"] == spot_id)
  assert strukkamp["swell_available"] is True
  assert len(strukkamp["daily_matrix"]) == 2
  day1 = strukkamp["daily_matrix"][0]
  assert day1["date"] == "2026-12-19"
  assert day1["wingfoil_status"] == "good"
  assert day1["wind_knots"] == 18.0
  assert day1["wave_height_m"] == 1.1
  assert len(day1["hourly"]) == 11  # 10:00 through 20:00
  hour_10 = next(h for h in day1["hourly"] if h["hour"] == 10)
  hour_11 = next(h for h in day1["hourly"] if h["hour"] == 11)
  assert hour_10["data_status"] == "ok"
  assert hour_10["wind_knots"] == 15.0
  assert hour_11["data_status"] == "nicht geloggt"
  assert hour_11["wind_knots"] is None

  day2 = strukkamp["daily_matrix"][1]
  assert day2["wingfoil_status"] == "none"

  assert strukkamp["live_wind"]["available"] is True
  assert strukkamp["live_wind"]["station_name"] == "Fehmarnsund"
  assert strukkamp["live_wind"]["distance_km"] == 4.2
  assert strukkamp["live_wind"]["current_live_knots"] == 16.8
  assert len(strukkamp["live_wind"]["series"]) == 2

  selent = next(item for item in board["spots"] if item["spot"]["id"] == empty_spot_id)
  assert selent["data_status"] == "nicht geloggt"
  assert selent["swell_available"] is False
  assert selent["live_wind"]["available"] is False
  assert selent["live_wind"]["status"] == "nicht geloggt"


def test_forecast_and_recommendation_persistence_with_metrics(client):
  test_client, advisor_module = client

  spot_res = test_client.post(
      "/spots",
      json={
          "name": "Altenteil auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 120,
          "best_wind_dirs": "N,NW,NO",
          "min_knots": 13.0,
          "bus_overnight_ok": True,
      },
  )
  assert spot_res.status_code == 201
  spot_id = spot_res.json()["id"]

  for day in ("2026-12-10", "2026-12-11"):
    fc_res = test_client.post(
        "/forecasts",
        json={
            "spot_id": spot_id,
            "forecast_at": day,
            "wind_knots": 16.0,
            "gust_knots": 22.0,
            "wind_dir": "NW",
            "temp_c": 6.0,
        },
    )
    assert fc_res.status_code == 201

  mock_output = TripAdviceOutput(
      recommended_region="ostsee",
      best_spot_name="Altenteil auf Fehmarn",
      stay_overnight=True,
      nights=1,
      summary=(
          "Nordwest mit 16 Knoten an Altenteil lohnt einen Trip mit einer"
          " Übernachtung im Bus."
      ),
      alternative_program="Spaziergang an der Steilküste bei Altenteil.",
  )
  mock_usage = _DummyUsage(prompt_tokens=210, completion_tokens=64, total_tokens=274)

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(
          api_key, mock_output, usage=mock_usage
      ),
  ):
    rec_res = test_client.post(
        "/recommendations",
        json={
            "region": "ostsee",
            "max_nights": 2,
            "prompt_version": "w5-v1",
            "temperature": 0.2,
            "max_output_tokens": 350,
        },
    )

  assert rec_res.status_code == 201
  rec_data = rec_res.json()
  assert rec_data["recommended_region"] == "ostsee"
  assert rec_data["stay_overnight"] is True
  assert rec_data["nights"] == 1
  assert rec_data["prompt_version"] == "w5-v1"
  assert rec_data["temperature"] == 0.2
  assert rec_data["latency_s"] is not None
  assert rec_data["input_tokens"] == 210
  assert rec_data["output_tokens"] == 64
  assert rec_data["total_tokens"] == 274
  assert rec_data["usage_status"] == "ok"

  rec_list = test_client.get("/recommendations")
  assert rec_list.status_code == 200
  assert len(rec_list.json()) == 1


def test_recommendation_no_matching_wind_slots_sets_keine(client):
  test_client, advisor_module = client

  spot_res = test_client.post(
      "/spots",
      json={
          "name": "Pelzerhaken",
          "region": "ostsee",
          "drive_minutes_from_hh": 90,
          "best_wind_dirs": "O,SO,S",
          "min_knots": 14.0,
          "bus_overnight_ok": True,
      },
  )
  assert spot_res.status_code == 201
  spot_id = spot_res.json()["id"]

  fc_res = test_client.post(
      "/forecasts",
      json={
          "spot_id": spot_id,
          "forecast_at": "2026-12-12",
          "wind_knots": 6.0,
          "gust_knots": 9.0,
          "wind_dir": "O",
          "temp_c": 5.0,
      },
  )
  assert fc_res.status_code == 201

  mock_output = TripAdviceOutput(
      recommended_region="ostsee",
      best_spot_name="Pelzerhaken",
      stay_overnight=True,
      nights=1,
      summary="Wenig Wind an der Ostsee.",
      alternative_program="Ausflug in Hamburg ohne Wingfoil.",
  )

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(api_key, mock_output),
  ):
    rec_res = test_client.post(
        "/recommendations",
        json={
            "region": "ostsee",
            "max_nights": 2,
            "prompt_version": "w4-v2",
            "temperature": 0.1,
            "max_output_tokens": 300,
        },
    )

  assert rec_res.status_code == 201
  rec_data = rec_res.json()
  assert rec_data["recommended_region"] == "keine"
  assert rec_data["stay_overnight"] is False
  assert rec_data["nights"] == 0
  assert rec_data["prompt_version"] == "w4-v2"


def test_recommendation_error_paths(client):
  test_client, advisor_module = client

  # 400 bei unbekannter prompt_version
  bad_prompt = test_client.post(
      "/recommendations",
      json={
          "region": "ostsee",
          "prompt_version": "w99-unknown",
      },
  )
  assert bad_prompt.status_code == 400
  assert "Unbekannte prompt_version" in bad_prompt.json()["detail"]

  # 422 bei ungueltiger Temperatur / max_nights
  bad_validation = test_client.post(
      "/recommendations",
      json={
          "region": "ostsee",
          "max_nights": 99,
          "temperature": 5.0,
      },
  )
  assert bad_validation.status_code == 422

  # 502 bei LengthFinishReasonError
  length_err = LengthFinishReasonError(
      completion=SimpleNamespace(choices=[], usage=None)
  )
  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(api_key, error=length_err),
  ):
    res_length = test_client.post(
        "/recommendations",
        json={"region": "ostsee", "prompt_version": "w5-v2"},
    )
  assert res_length.status_code == 502
  assert "Token-Limit" in res_length.json()["detail"]

  # 502 bei Provider-Fehler (OpenAIError)
  provider_err = OpenAIError("Upstream timeout")
  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(api_key, error=provider_err),
  ):
    res_provider = test_client.post(
        "/recommendations",
        json={"region": "ostsee", "prompt_version": "w5-v2"},
    )
  assert res_provider.status_code == 502
  assert "Provider-Fehler" in res_provider.json()["detail"]


def test_frontend_static_assets_served(client):
  test_client, _ = client

  root_res = test_client.get("/")
  assert root_res.status_code == 200
  assert "Wind &amp; Travel Buddy" in root_res.text
  assert "/assets/brand/logo-primary.png" in root_res.text
  assert "/assets/brand/logo-mark.png" in root_res.text
  assert "/assets/brand/apple-touch-icon.png" in root_res.text
  assert "/assets/brand/favicon.png" in root_res.text
  assert 'id="toggle-layout-mode-btn"' in root_res.text
  assert 'id="layout-modules-root"' in root_res.text
  assert 'id="workbench-form"' in root_res.text

  for asset in (
      "/static/styles.css",
      "/static/js/app.js",
      "/static/js/components/SpotCard.js",
      "/static/js/components/ForecastMatrix.js",
      "/static/js/components/HourlyDrawer.js",
      "/static/js/components/SwellRows.js",
      "/static/js/components/LiveWindChart.js",
      "/assets/brand/logo-primary.png",
      "/assets/brand/logo-mark.png",
      "/assets/brand/apple-touch-icon.png",
      "/assets/brand/favicon.png",
  ):
    res = test_client.get(asset)
    assert res.status_code == 200, f"Asset nicht erreichbar: {asset}"


def test_weather_sync_bright_sky_and_open_meteo(client):
  test_client, _ = client
  import app.services.weather_sync as weather_sync_module

  spot_res = test_client.post(
      "/spots",
      json={
          "name": "Altenteil Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 120,
          "best_wind_dirs": "NW,W,N",
          "min_knots": 14.0,
          "bus_overnight_ok": True,
      },
  )
  assert spot_res.status_code == 201
  spot_id = spot_res.json()["id"]

  def fake_fetcher(url, params):
    if "marine-api.open-meteo.com" in url:
      return {
          "hourly": {
              "time": ["2026-12-18T10:00", "2026-12-18T12:00"],
              "wave_height": [0.85, 1.05],
              "wave_period": [5.0, 5.5],
              "wave_direction": [310, 300],
              "sea_surface_temperature": [5.4, 5.6],
          }
      }
    if "api.open-meteo.com" in url:
      return {
          "daily": {
              "time": ["2026-12-18"],
              "temperature_2m_max": [12.0],
              "temperature_2m_min": [4.0],
              "weather_code": [2],
          },
          "hourly": {
              "time": ["2026-12-18T10:00", "2026-12-18T12:00", "2026-12-18T14:00"],
              "wind_speed_10m": [15.2, 17.5, 16.0],
              "wind_gusts_10m": [20.1, 23.0, 21.2],
              "wind_direction_10m": [315, 305, 290],
              "temperature_2m": [8.5, 11.8, 10.2],
              "weather_code": [2, 2, 3],
          },
      }
    if "api.brightsky.dev" in url:
      return {
          "weather": [
              {
                  "timestamp": "2026-12-18T10:00:00+01:00",
                  "wind_speed": 29.6,  # ~16.0 kn
                  "wind_gust_speed": 40.7,  # ~22.0 kn
                  "wind_direction": 315,
                  "temperature": 5.8,
                  "source_id": 101,
              },
              {
                  "timestamp": "2026-12-18T12:00:00+01:00",
                  "wind_speed": 33.3,  # ~18.0 kn
                  "wind_gust_speed": 44.4,  # ~24.0 kn
                  "wind_direction": 310,
                  "temperature": 6.1,
                  "source_id": 101,
              },
              {
                  "timestamp": "2099-12-18T23:00:00+01:00",
                  "wind_speed": 50.0,
                  "wind_gust_speed": 60.0,
                  "wind_direction": 270,
                  "temperature": 4.0,
                  "source_id": 101,
              },
          ],
          "sources": [
              {
                  "id": 101,
                  "station_name": "Fehmarn",
                  "distance": 4800,
              }
          ],
      }
    raise AssertionError(f"Unerwartete URL: {url}")

  with patch.object(weather_sync_module, "default_fetch_json", side_effect=fake_fetcher):
    sync_res = test_client.post(f"/spots/{spot_id}/sync-weather")

  assert sync_res.status_code == 200
  data = sync_res.json()
  assert data["forecasts_saved"] == 3
  assert data["swell_points_saved"] == 2
  assert data["live_readings_saved"] == 2
  assert data["station_name"] == "Fehmarn"
  assert data["station_distance_km"] == 4.8
  assert "open-meteo-forecast" in data["sources_used"]
  assert "open-meteo-marine" in data["sources_used"]
  assert "bright-sky-dwd" in data["sources_used"]

  board_res = test_client.get(f"/spots/{spot_id}/board")
  assert board_res.status_code == 200
  board_item = board_res.json()
  assert board_item["swell_available"] is True
  assert board_item["live_wind"]["available"] is True
  assert board_item["live_wind"]["station_name"] == "Fehmarn"
  assert board_item["live_wind"]["current_live_knots"] == 18.0
  day0 = board_item["daily_matrix"][0]
  assert day0["temp_max_c"] == 12.0
  assert day0["temp_min_c"] == 4.0
  assert day0["weather_code"] == 2
  assert day0["weather_label"] == "Heiter"
  assert day0["water_temp_c"] == 5.6


def test_weather_sync_error_paths(client):
  test_client, _ = client
  import app.services.weather_sync as weather_sync_module

  # Spot ohne Koordinaten und ohne bekannten Namen -> 400
  unknown_spot = test_client.post(
      "/spots",
      json={
          "name": "Unbekannte Bucht",
          "region": "ostsee",
          "drive_minutes_from_hh": 100,
          "best_wind_dirs": "W",
          "min_knots": 12.0,
      },
  )
  assert unknown_spot.status_code == 201
  unknown_id = unknown_spot.json()["id"]

  res_400 = test_client.post(f"/spots/{unknown_id}/sync-weather")
  assert res_400.status_code == 400
  assert "Koordinaten" in res_400.json()["detail"]

  # Alle externen APIs nicht erreichbar -> 502
  known_spot = test_client.post(
      "/spots",
      json={
          "name": "Speicherkoog Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 75,
          "best_wind_dirs": "W,SW",
          "min_knots": 12.0,
          "latitude": 54.0885,
          "longitude": 8.9835,
      },
  )
  known_id = known_spot.json()["id"]

  with patch.object(
      weather_sync_module,
      "default_fetch_json",
      side_effect=RuntimeError("Netzwerk blockiert"),
  ):
    res_502 = test_client.post(f"/spots/{known_id}/sync-weather")
  assert res_502.status_code == 502
  assert "Wetter-API" in res_502.json()["detail"]


def test_live_bus_trip_recommendation_ostsee_vs_nordsee(client):
  test_client, _ = client

  ostsee_spot = test_client.post(
      "/spots",
      json={
          "name": "Altenteil auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 120,
          "best_wind_dirs": "NW,N,W",
          "min_knots": 14.0,
          "bus_overnight_ok": True,
      },
  ).json()

  nordsee_spot = test_client.post(
      "/spots",
      json={
          "name": "Speicherkoog bei Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 75,
          "best_wind_dirs": "ALL",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ).json()

  # Ostsee hat 2 Tage am Stueck Wind (Sa 19 + So 20) -> Bus-Trip (1 Nacht)
  for ts in ("2026-12-19T12:00:00", "2026-12-20T12:00:00"):
    assert test_client.post(
        "/forecasts",
        json={
            "spot_id": ostsee_spot["id"],
            "forecast_at": ts,
            "wind_knots": 17.0,
            "gust_knots": 22.0,
            "wind_dir": "NW",
            "temp_c": 6.0,
        },
    ).status_code == 201

  # Nordsee hat nur am Fr 18 Wind (1 Tag -> Tagestrip)
  assert test_client.post(
      "/forecasts",
      json={
          "spot_id": nordsee_spot["id"],
          "forecast_at": "2026-12-18T13:00:00",
          "wind_knots": 16.0,
          "gust_knots": 21.0,
          "wind_dir": "SW",
          "temp_c": 7.0,
      },
  ).status_code == 201

  # Ohne Startdatum gewinnt Ostsee wegen 2 Tagen am Stueck (Bus-Trip, 1 Nacht)
  best_res = test_client.get("/recommendations/live?max_nights=2")
  assert best_res.status_code == 200
  best = best_res.json()
  assert best["worth_going"] is True
  assert best["trip_type"] == "bus_trip"
  assert best["recommended_region"] == "ostsee"
  assert best["stay_overnight"] is True
  assert best["recommended_nights"] == 1
  assert best["best_spot"]["spot_name"] == "Altenteil auf Fehmarn"
  assert best["best_spot"]["consecutive_wind_days"] == 2
  assert len(best["top_spots"]) == 2
  assert best["top_spots"][0]["spot_name"] == "Altenteil auf Fehmarn"
  assert best["top_spots"][1]["spot_name"] == "Speicherkoog bei Meldorf"
  assert best["nordsee_best"]["spot_name"] == "Speicherkoog bei Meldorf"
  assert best["nordsee_best"]["consecutive_wind_days"] == 1

  # Mit Startdatum Fr 18 und max_nights=0 (nur Tagestrip am Fr) gewinnt Nordsee
  fri_res = test_client.get(
      "/recommendations/live?start_date=2026-12-18&max_nights=0"
  )
  assert fri_res.status_code == 200
  fri = fri_res.json()
  assert fri["worth_going"] is True
  assert fri["trip_type"] == "day_trip"
  assert fri["recommended_region"] == "nordsee"
  assert fri["stay_overnight"] is False
  assert fri["recommended_nights"] == 0

  # Mit Datum ohne Wind (2026-12-22) -> Flaute / stay_home
  calm_res = test_client.get(
      "/recommendations/live?start_date=2026-12-22&max_nights=2"
  )
  assert calm_res.status_code == 200
  calm = calm_res.json()
  assert calm["worth_going"] is False
  assert calm["trip_type"] == "stay_home"
  assert calm["recommended_region"] == "keine"

  # Startdatum 1 Tag VOR dem Windfenster (Fr 18, Ostsee hat erst ab Sa 19 Wind):
  # Ostsee darf bei start_date=2026-12-18 nicht als 2-Tage-Bus-Trip ab Fr zaehlen!
  fri_full = test_client.get(
      "/recommendations/live?start_date=2026-12-18&max_nights=2"
  ).json()
  assert fri_full["recommended_region"] == "nordsee"
  assert fri_full["trip_type"] == "day_trip"

  # Erst ab Sa 19 startet der 2-Tage-Bus-Trip an der Ostsee
  sat_full = test_client.get(
      "/recommendations/live?start_date=2026-12-19&max_nights=2"
  ).json()
  assert sat_full["recommended_region"] == "ostsee"
  assert sat_full["trip_type"] == "bus_trip"
  assert sat_full["recommended_nights"] == 1


def test_wind_direction_22_5_deg_tolerance_and_spot_lookup(client):
  test_client, _ = client
  import app.services.weather_sync as weather_sync_module

  # Spot mit 8er-Richtung "SW, S" und automatischer Fahrzeit (drive_minutes_from_hh weggelassen)
  def fake_lookup_fetcher(url, params):
    if "router.project-osrm.org" in url:
      return {"routes": [{"duration": 6900.0, "distance": 136400.0}]}
    raise AssertionError(f"Unerwartete URL: {url}")

  with patch.object(
      weather_sync_module, "default_fetch_json", side_effect=fake_lookup_fetcher
  ):
    lookup_res = test_client.get("/spots/lookup?query=Gold%20auf%20Fehmarn")
    assert lookup_res.status_code == 200
    lookup = lookup_res.json()
    assert lookup["drive_minutes_from_hh"] == 115
    assert lookup["distance_km_from_hh"] == 136.4
    assert lookup["routing_source"] == "osrm"
    assert lookup["suggested_region"] == "ostsee"

    spot_res = test_client.post(
        "/spots",
        json={
            "name": "Gold auf Fehmarn",
            "region": "ostsee",
            "best_wind_dirs": "SW, S",
            "min_knots": 12.0,
            "bus_overnight_ok": True,
        },
    )
    assert spot_res.status_code == 201
    spot = spot_res.json()
    assert spot["drive_minutes_from_hh"] == 115
    assert spot["latitude"] is not None

  # SSO (158 Grad) ist 22 Grad von S (180 Grad) entfernt -> muss als "good" zaehlen
  assert test_client.post(
      "/forecasts",
      json={
          "spot_id": spot["id"],
          "forecast_at": "2026-12-19T12:00:00",
          "wind_knots": 15.5,
          "gust_knots": 24.3,
          "wind_dir": "SSO",
          "temp_c": 7.0,
      },
  ).status_code == 201

  board = test_client.get(f"/spots/{spot['id']}/board").json()
  assert board["daily_matrix"][0]["wingfoil_status"] == "good"

  rec = test_client.get("/recommendations/live").json()
  assert rec["worth_going"] is True
  assert rec["recommended_region"] == "ostsee"
  assert rec["best_spot"]["spot_name"] == "Gold auf Fehmarn"


def test_daylight_and_min_session_hours_sync_board_and_recommendation(client):
  test_client, _ = client

  spot = test_client.post(
      "/spots",
      json={
          "name": "Gold auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 102,
          "best_wind_dirs": "S,SW",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ).json()

  # Tageslicht 08:34 - 15:52:
  # 10:00 + 11:00 -> 2 Std. am Stueck guter Wind bei Tageslicht
  # 12:00 + 13:00 -> Flaute
  # 18:00 + 19:00 -> starker Wind, aber NACH Sonnenuntergang (Nacht)
  slots = [
      ("2026-12-18T10:00:00", 15.0, "S"),
      ("2026-12-18T11:00:00", 16.0, "SSO"),
      ("2026-12-18T12:00:00", 7.0, "S"),
      ("2026-12-18T13:00:00", 6.0, "S"),
      ("2026-12-18T18:00:00", 20.0, "S"),
      ("2026-12-18T19:00:00", 21.0, "S"),
  ]
  for ts, kn, wdir in slots:
    assert test_client.post(
        "/forecasts",
        json={
            "spot_id": spot["id"],
            "forecast_at": ts,
            "wind_knots": kn,
            "gust_knots": kn + 4.0,
            "wind_dir": wdir,
            "temp_c": 6.0,
            "sunrise": "2026-12-18T08:34",
            "sunset": "2026-12-18T15:52",
        },
    ).status_code == 201

  # Mit min_session_hours=2 -> gruener Haken und Empfehlung aktiv (Nachtstunden ignoriert)
  board_2h = test_client.get(
      f"/spots/{spot['id']}/board?min_session_hours=2&daylight_only=true"
  ).json()
  day_2h = board_2h["daily_matrix"][0]
  assert day_2h["wingfoil_status"] == "good"
  assert day_2h["max_consecutive_wind_hours"] == 2
  assert day_2h["daylight_wind_hours"] == 2
  assert day_2h["sunrise"] == "08:34"
  assert day_2h["sunset"] == "15:52"
  hour_18 = next(h for h in day_2h["hourly"] if h["hour"] == 18)
  assert hour_18["is_daylight"] is False

  rec_2h = test_client.get(
      "/recommendations/live?min_session_hours=2&daylight_only=true"
  ).json()
  assert rec_2h["worth_going"] is True
  assert rec_2h["best_spot"]["total_wind_hours"] == 2
  assert rec_2h["best_spot"]["round_trip_minutes"] == 204
  assert rec_2h["best_spot"]["wind_to_drive_ratio"] > 0

  # Mit min_session_hours=3 -> sowohl Matrix als auch Empfehlung synchron NICHT mehr "good"
  board_3h = test_client.get(
      f"/spots/{spot['id']}/board?min_session_hours=3&daylight_only=true"
  ).json()
  assert board_3h["daily_matrix"][0]["wingfoil_status"] == "marginal"

  rec_3h = test_client.get(
      "/recommendations/live?min_session_hours=3&daylight_only=true"
  ).json()
  assert rec_3h["worth_going"] is False
  assert rec_3h["trip_type"] == "stay_home"


def test_ai_recommendation_guardrail_blocks_overnight_without_consecutive_days(client):
  test_client, advisor_module = client

  spot = test_client.post(
      "/spots",
      json={
          "name": "Speicherkoog bei Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 85,
          "best_wind_dirs": "ALL",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ).json()

  # Zwei NICHT aufeinanderfolgende Tage (Sa 19 und Mi 23) -> keine Bus-Uebernachtung
  for ts in ("2026-12-19T13:00:00", "2026-12-23T13:00:00"):
    assert test_client.post(
        "/forecasts",
        json={
            "spot_id": spot["id"],
            "forecast_at": ts,
            "wind_knots": 14.0,
            "gust_knots": 20.0,
            "wind_dir": "SW",
            "temp_c": 7.0,
        },
    ).status_code == 201

  # Selbst wenn das Modell faelschlich stay_overnight=True, nights=1 liefert,
  # muss der Guardrail auf Tagestrip (False, 0) korrigieren.
  hallucinated_output = TripAdviceOutput(
      recommended_region="nordsee",
      best_spot_name="Speicherkoog bei Meldorf",
      stay_overnight=True,
      nights=1,
      summary="Tagestrip am Speicherkoog.",
      alternative_program="Spaziergang am Deich.",
  )
  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(api_key, hallucinated_output),
  ):
    res = test_client.post(
        "/recommendations",
        json={"region": "nordsee", "max_nights": 2, "prompt_version": "w5-v2"},
    )

  assert res.status_code == 201
  data = res.json()
  assert data["stay_overnight"] is False
  assert data["nights"] == 0


def test_autobahn_traffic_sync_geofilter_and_recommendation_impact(client):
  test_client, _ = client
  import app.services.traffic as traffic_module

  spot = test_client.post(
      "/spots",
      json={
          "name": "Speicherkoog bei Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 85,
          "best_wind_dirs": "ALL",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ).json()

  assert test_client.post(
      "/forecasts",
      json={
          "spot_id": spot["id"],
          "forecast_at": "2026-12-23T12:00:00",
          "wind_knots": 15.0,
          "gust_knots": 21.0,
          "wind_dir": "SW",
          "temp_c": 7.0,
      },
  ).status_code == 201

  def fake_autobahn_fetcher(url, params):
    if "/A7/services/closure" in url:
      return {
          "closure": [
              {
                  "identifier": "elbtunnel-1",
                  "title": "A7 Elbtunnel Vollsperrung",
                  "subtitle": "Hamburg-Bahrenfeld bis Waltershof",
                  "description": ["Vollsperrung wegen Wartung"],
                  "isBlocked": "true",
                  "coordinate": {"lat": "53.5450", "long": "9.9100"},
              },
              {
                  "identifier": "bayern-ignored",
                  "title": "A7 Ulm Sperrung (zu weit suedlich)",
                  "subtitle": "Bayern",
                  "description": ["Soll herausgefiltert werden"],
                  "isBlocked": "true",
                  "coordinate": {"lat": "48.4000", "long": "10.0000"},
              },
          ]
      }
    if "/A23/services/warning" in url:
      return {
          "warning": [
              {
                  "identifier": "a23-stau",
                  "title": "A23 Pinneberg 4 km Stau",
                  "subtitle": "Richtung Heide",
                  "description": ["Stockender Verkehr"],
                  "isBlocked": "false",
                  "coordinate": {"lat": "53.6600", "long": "9.7900"},
              }
          ]
      }
    if "/services/closure" in url:
      return {"closure": []}
    return {"warning": []}

  with patch.object(
      traffic_module, "default_fetch_json", side_effect=fake_autobahn_fetcher
  ):
    sync_res = test_client.post("/traffic/sync")

  assert sync_res.status_code == 200
  traffic = sync_res.json()
  assert traffic["ostsee"]["status"] == "ok"
  assert traffic["ostsee"]["closure_count"] == 0
  assert traffic["nordsee"]["status"] == "closure"
  assert traffic["nordsee"]["closure_count"] == 1  # Bayern-Sperrung herausgefiltert
  assert traffic["nordsee"]["warning_count"] == 1
  assert traffic["nordsee"]["estimated_delay_minutes"] == 25

  rec = test_client.get("/recommendations/live").json()
  assert rec["best_spot"]["traffic_delay_minutes"] == 25
  assert rec["best_spot"]["round_trip_minutes"] == 85 * 2 + 25
  assert "A7/A23" in rec["traffic_note"]
  assert "1 Sperrung" in rec["traffic_note"]

  # Pausierter Spot (alert_status='off') wird aus Empfehlungen ausgeklammert
  pause_res = test_client.put(
      f"/spots/{spot['id']}", json={"alert_status": "off"}
  )
  assert pause_res.status_code == 200
  rec_paused = test_client.get("/recommendations/live").json()
  assert rec_paused["worth_going"] is False
  assert rec_paused["top_spots"] == []


def test_board_live_wind_falls_back_to_hourly_forecast_curve(client):
  test_client, _ = client

  spot = test_client.post(
      "/spots",
      json={
          "name": "Hvide Sande Test",
          "region": "nordsee",
          "drive_minutes_from_hh": 252,
          "best_wind_dirs": "W,WNW,NW",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ).json()

  for ts, w, g in (
      ("2026-12-23T10:00:00", 14.0, 20.0),
      ("2026-12-23T12:00:00", 16.5, 23.0),
      ("2026-12-23T14:00:00", 18.0, 25.0),
  ):
    assert (
        test_client.post(
            "/forecasts",
            json={
                "spot_id": spot["id"],
                "forecast_at": ts,
                "wind_knots": w,
                "gust_knots": g,
                "wind_dir": "WNW",
                "temp_c": 6.5,
            },
        ).status_code
        == 201
    )

  board_res = test_client.get(f"/spots/{spot['id']}/board")
  assert board_res.status_code == 200
  live = board_res.json()["live_wind"]
  assert live["available"] is True
  assert live["status"] == "ok"
  assert live["current_live_knots"] is None
  assert live["station_name"] == "Open-Meteo Verlauf (Spot)"
  assert len(live["series"]) == 3
  assert live["series"][-1]["wind_knots"] == 18.0
  assert live["series"][-1]["gust_knots"] == 25.0


def test_spot_coverage_identifies_wind_direction_gaps(client):
  test_client, _ = client

  for payload in (
      {
          "name": "Hvide Sande",
          "region": "nordsee",
          "drive_minutes_from_hh": 252,
          "best_wind_dirs": "SW, S, W",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
      {
          "name": "Speicherkoog bei Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 85,
          "best_wind_dirs": "ALL",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
      {
          "name": "Gold auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 102,
          "best_wind_dirs": "SW, S",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ):
    assert test_client.post("/spots", json=payload).status_code == 201

  bad_res = test_client.get("/spots/coverage?region=mittelmeer")
  assert bad_res.status_code == 400

  nordsee_res = test_client.get("/spots/coverage?region=nordsee")
  assert nordsee_res.status_code == 200
  nordsee = nordsee_res.json()
  assert nordsee["total_spots"] == 2
  assert nordsee["wildcard_spots"] == ["Speicherkoog bei Meldorf"]
  nord_by_dir = {d["direction"]: d for d in nordsee["directions"]}
  assert nord_by_dir["O"]["specific_count"] == 0
  assert nord_by_dir["O"]["total_count"] == 1
  assert nord_by_dir["O"]["status"] == "gap"
  assert "O" in nordsee["underrepresented_dirs"]
  assert "SO" in nordsee["underrepresented_dirs"]
  assert "SW" not in nordsee["underrepresented_dirs"]
  assert "ALL-Spot" in nordsee["gap_summary"]

  ostsee_res = test_client.get("/spots/coverage?region=ostsee")
  assert ostsee_res.status_code == 200
  ostsee = ostsee_res.json()
  assert ostsee["total_spots"] == 1
  assert ostsee["wildcard_spots"] == []
  assert "NO" in ostsee["underrepresented_dirs"]
  assert "O" in ostsee["underrepresented_dirs"]
  assert "SO" in ostsee["underrepresented_dirs"]

  all_res = test_client.get("/spots/coverage")
  assert all_res.status_code == 200
  assert all_res.json()["total_spots"] == 3


def test_spot_suggestions_with_filters_gaps_dedup_and_errors(client):
  test_client, advisor_module = client

  for payload in (
      {
          "name": "Gold auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 102,
          "best_wind_dirs": "SW, S",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
      {
          "name": "Großenbrode",
          "region": "ostsee",
          "drive_minutes_from_hh": 91,
          "best_wind_dirs": "SW, S, W",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  ):
    assert test_client.post("/spots", json=payload).status_code == 201

  fake_batch = SpotSuggestionBatchOutput(
      suggestions=[
          SpotSuggestionLLMItem(
              name="Gold auf Fehmarn",
              region="ostsee",
              best_wind_dirs="SW, S",
              min_knots=12.0,
              bus_overnight_ok=True,
              estimated_drive_minutes_from_hh=100,
              spot_character="Flachwasser · Ostsee",
              why_it_fits="Duplikat sollte gefiltert werden.",
          ),
          SpotSuggestionLLMItem(
              name="Heiligenhafen",
              region="ostsee",
              best_wind_dirs="W, NW",
              min_knots=12.0,
              bus_overnight_ok=True,
              estimated_drive_minutes_from_hh=95,
              spot_character="Binnensee · Stehrevier",
              why_it_fits="Ausgeschlossener Name sollte gefiltert werden.",
          ),
          SpotSuggestionLLMItem(
              name="Rømø / Lakolk",
              region="nordsee",
              best_wind_dirs="W, NW",
              min_knots=12.0,
              bus_overnight_ok=True,
              estimated_drive_minutes_from_hh=185,
              spot_character="Strand · Nordsee",
              why_it_fits="Falsche Region sollte gefiltert werden.",
          ),
          SpotSuggestionLLMItem(
              name="Pelzerhaken",
              region="ostsee",
              best_wind_dirs="E, SE",
              min_knots=12.0,
              bus_overnight_ok=True,
              estimated_drive_minutes_from_hh=75,
              spot_character="Stehrevier · Ostsee",
              why_it_fits="Deckt Ost- und Südostwind kurz hinter Hamburg ab.",
          ),
          SpotSuggestionLLMItem(
              name="Dahme",
              region="ostsee",
              best_wind_dirs="NO, O, SO",
              min_knots=13.0,
              bus_overnight_ok=False,
              estimated_drive_minutes_from_hh=95,
              spot_character="Welle · Ostsee",
              why_it_fits="Kein Bus-Overnight sollte gefiltert werden.",
          ),
      ]
  )

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(
          api_key,
          parsed=fake_batch,
          usage=_DummyUsage(210, 95, 305),
      ),
  ):
    res = test_client.post(
        "/spots/suggest",
        json={
            "region": "ostsee",
            "max_drive_minutes": 180,
            "bus_overnight_only": True,
            "focus_gaps": True,
            "preference": "Stehrevier",
            "exclude_names": ["Heiligenhafen"],
            "count": 4,
        },
    )

  assert res.status_code == 200
  data = res.json()
  assert data["model_name"] == "gpt-4o-mini"
  assert data["total_tokens"] == 305
  assert data["latency_s"] is not None
  assert len(data["suggestions"]) == 1
  item = data["suggestions"][0]
  assert item["name"] == "Pelzerhaken"
  assert item["best_wind_dirs"] == "O, SO"
  assert "O" in item["fills_wind_gaps"]
  assert "SO" in item["fills_wind_gaps"]

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(
          api_key,
          error=OpenAIError("upstream down"),
      ),
  ):
    err_res = test_client.post("/spots/suggest", json={"region": "ostsee"})
  assert err_res.status_code == 502


def test_compound_spot_name_geocoding_and_north_disambiguation(client):
  test_client, _ = client
  import app.services.weather_sync as weather_sync_module

  # 1. Known coastal compound spot ("Kieler Förde / Laboe") resolves without external call
  def fake_osrm_only(url, params):
    if "router.project-osrm.org" in url:
      return {"routes": [{"duration": 5400.0, "distance": 108000.0}]}
    raise AssertionError(f"Unerwartete URL: {url}")

  with patch.object(
      weather_sync_module, "default_fetch_json", side_effect=fake_osrm_only
  ):
    lookup_res = test_client.get(
        "/spots/lookup?query=Kieler%20F%C3%B6rde%20/%20Laboe&region=ostsee"
    )
    assert lookup_res.status_code == 200
    assert lookup_res.json()["latitude"] == 54.405
    assert lookup_res.json()["longitude"] == 10.225

  # 2. Ambiguous compound spot name: full string returns no hit, subpart returns Bavaria + Ostsee
  def fake_geo_disambiguation(url, params):
    if "geocoding-api.open-meteo.com" in url:
      query = params.get("name", "")
      if query == "Neustadt":
        return {
            "results": [
                {
                    "name": "Neustadt an der Aisch",
                    "latitude": 49.58,
                    "longitude": 10.61,
                    "country_code": "DE",
                },
                {
                    "name": "Neustadt in Holstein",
                    "latitude": 54.11,
                    "longitude": 10.82,
                    "country_code": "DE",
                },
            ]
        }
      return {"results": []}
    if "router.project-osrm.org" in url:
      return {"routes": [{"duration": 4200.0, "distance": 95000.0}]}
    if "api.open-meteo.com/v1/forecast" in url:
      return {
          "hourly": {
              "time": ["2026-12-23T12:00"],
              "wind_speed_10m": [15.0],
              "wind_gusts_10m": [20.0],
              "wind_direction_10m": [225],
              "temperature_2m": [6.0],
          }
      }
    if "marine-api.open-meteo.com" in url:
      return {"hourly": {"time": []}}
    if "api.brightsky.dev" in url:
      return {"weather": []}
    raise AssertionError(f"Unerwartete URL: {url}")

  with patch.object(
      weather_sync_module,
      "default_fetch_json",
      side_effect=fake_geo_disambiguation,
  ):
    # POST /spots WITH drive_minutes_from_hh set but NO lat/lon -> auto-fills coordinates!
    created = test_client.post(
        "/spots",
        json={
            "name": "Geheimstrand / Neustadt",
            "region": "ostsee",
            "drive_minutes_from_hh": 95,
            "best_wind_dirs": "SO, O",
            "min_knots": 12.0,
        },
    )
    assert created.status_code == 201
    created_data = created.json()
    assert created_data["latitude"] == 54.11
    assert created_data["longitude"] == 10.82

    # 3. Spot saved earlier with NULL coordinates gets geocoded & persisted during sync-weather
    with weather_sync_module.sqlite3.connect(
        test_client.app.router.routes[0].endpoint.__module__ and __import__("app.db").db.get_db_path()
    ) as raw_conn:
      cur = raw_conn.execute(
          """
          INSERT INTO spots (name, region, drive_minutes_from_hh, best_wind_dirs, min_knots, bus_overnight_ok)
          VALUES (?, ?, ?, ?, ?, ?)
          """,
          ("Nordufer / Neustadt", "ostsee", 90, "O, SO", 12.0, 1),
      )
      null_spot_id = cur.lastrowid
      raw_conn.commit()

    sync_res = test_client.post(f"/spots/{null_spot_id}/sync-weather")
    assert sync_res.status_code == 200
    sync_data = sync_res.json()
    assert sync_data["latitude"] == 54.11
    assert sync_data["longitude"] == 10.82

    spot_after = test_client.get(f"/spots/{null_spot_id}").json()
    assert spot_after["latitude"] == 54.11
    assert spot_after["longitude"] == 10.82


def test_spot_suggestions_no_ferry_filter_and_bus_overnight_info(client):
  test_client, advisor_module = client

  fake_batch = SpotSuggestionBatchOutput(
      suggestions=[
          SpotSuggestionLLMItem(
              name="Borkum",
              region="nordsee",
              best_wind_dirs="NW, W",
              min_knots=12.0,
              bus_overnight_ok=True,
              bus_overnight_info="Campingplatz auf der Insel vorhanden.",
              requires_ferry=False,  # absichtlich falsch, muss per Keyword gefiltert werden
              estimated_drive_minutes_from_hh=260,
              spot_character="Welle · Nordsee",
              why_it_fits="Fähr-Insel sollte trotz false-Flag ausgeschlossen werden.",
          ),
          SpotSuggestionLLMItem(
              name="Amrum / Wittdün",
              region="nordsee",
              best_wind_dirs="NW, SW",
              min_knots=12.0,
              bus_overnight_ok=True,
              bus_overnight_info="Stellplatz in der Nähe des Hafens.",
              requires_ferry=True,
              estimated_drive_minutes_from_hh=230,
              spot_character="Strand · Nordsee",
              why_it_fits="Explizites requires_ferry=True.",
          ),
          SpotSuggestionLLMItem(
              name="Grüner Brink / Fehmarn",
              region="ostsee",
              best_wind_dirs="N, NW, O",
              min_knots=12.0,
              bus_overnight_ok=True,
              bus_overnight_info="Wohnmobilstellplatz und Campingplatz direkt hinter dem Deich.",
              nearby_campsite_name="Campingplatz Grüner Brink",
              requires_ferry=False,
              estimated_drive_minutes_from_hh=120,
              spot_character="Stehrevier · Ostsee · Brücke",
              why_it_fits="Ohne Fähre über die Fehmarnsundbrücke erreichbar.",
          ),
          SpotSuggestionLLMItem(
              name="Pelzerhaken",
              region="ostsee",
              best_wind_dirs="O, SO",
              min_knots=12.0,
              bus_overnight_ok=True,
              bus_overnight_info="Stellplatz in der Nähe vorhanden.",
              nearby_campsite_name="unbekannt",
              requires_ferry=False,
              estimated_drive_minutes_from_hh=75,
              spot_character="Stehrevier · Ostsee",
              why_it_fits="Kurze Anfahrt ab Hamburg.",
          ),
      ]
  )

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(
          api_key,
          parsed=fake_batch,
          usage=_DummyUsage(180, 90, 270),
      ),
  ):
    res_no_ferry = test_client.post("/spots/suggest", json={"count": 4})
  assert res_no_ferry.status_code == 200
  names_no_ferry = [s["name"] for s in res_no_ferry.json()["suggestions"]]
  assert names_no_ferry == ["Grüner Brink / Fehmarn", "Pelzerhaken"]
  assert (
      res_no_ferry.json()["suggestions"][0]["bus_overnight_info"]
      == "Wohnmobilstellplatz und Campingplatz direkt hinter dem Deich."
  )
  assert (
      res_no_ferry.json()["suggestions"][0]["nearby_campsite_name"]
      == "Campingplatz Grüner Brink"
  )
  assert res_no_ferry.json()["suggestions"][0]["requires_ferry"] is False
  assert res_no_ferry.json()["suggestions"][1]["nearby_campsite_name"] is None

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kw: _DummyClient(
          api_key,
          parsed=fake_batch,
          usage=_DummyUsage(180, 90, 270),
      ),
  ):
    res_with_ferry = test_client.post(
        "/spots/suggest",
        json={"no_ferry": False, "count": 4},
    )
  assert res_with_ferry.status_code == 200
  by_name = {s["name"]: s for s in res_with_ferry.json()["suggestions"]}
  assert set(by_name.keys()) == {
      "Borkum",
      "Amrum / Wittdün",
      "Grüner Brink / Fehmarn",
      "Pelzerhaken",
  }
  assert by_name["Borkum"]["requires_ferry"] is True
  assert by_name["Amrum / Wittdün"]["requires_ferry"] is True
  assert by_name["Grüner Brink / Fehmarn"]["requires_ferry"] is False


def test_spot_overnight_tip_from_openstreetmap_and_persistence(client):
  test_client, _ = client
  import app.services.weather_sync as weather_sync_module

  spot = test_client.post(
      "/spots",
      json={
          "name": "Gold auf Fehmarn",
          "region": "ostsee",
          "drive_minutes_from_hh": 102,
          "best_wind_dirs": "SW, S",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
          "latitude": 54.4268,
          "longitude": 11.1128,
      },
  ).json()

  def fake_osm_and_osrm(url, params):
    if "overpass-api.de" in url:
      return {
          "elements": [
              {
                  "type": "node",
                  "id": 1,
                  "lat": 54.4420,
                  "lon": 11.1450,
                  "tags": {
                      "name": "Wohnmobilstellplatz Strukkamp",
                      "tourism": "caravan_site",
                      "addr:city": "Fehmarn",
                  },
              },
              {
                  "type": "way",
                  "id": 2,
                  "center": {"lat": 54.4200, "lon": 11.1050},
                  "tags": {
                      "name": "Großer Campingplatz Süd",
                      "tourism": "camp_site",
                  },
              },
          ]
      }
    if "router.project-osrm.org" in url:
      return {"routes": [{"distance": 3400.0, "duration": 360.0}]}
    raise AssertionError(f"Unerwartete URL: {url}")

  with patch.object(
      weather_sync_module, "default_fetch_json", side_effect=fake_osm_and_osrm
  ):
    res = test_client.post(f"/spots/{spot['id']}/overnight-tip")

  assert res.status_code == 200
  data = res.json()
  assert data["source"] == "openstreetmap"
  updated = data["spot"]
  assert updated["overnight_spot_name"] == "Wohnmobilstellplatz Strukkamp"
  assert updated["overnight_distance_km"] == 3.4
  assert updated["overnight_drive_minutes"] == 6
  assert updated["overnight_spot_lat"] == 54.442
  assert updated["overnight_spot_lon"] == 11.145
  assert "OpenStreetMap" in updated["overnight_spot_info"]

  # Persisted in GET /spots/{id} and GET /spots/{id}/board
  persisted = test_client.get(f"/spots/{spot['id']}").json()
  assert persisted["overnight_spot_name"] == "Wohnmobilstellplatz Strukkamp"
  board_item = test_client.get(f"/spots/{spot['id']}/board").json()
  assert board_item["spot"]["overnight_distance_km"] == 3.4


def test_spot_overnight_tip_ai_fallback_and_manual_overnight_fields(client):
  test_client, advisor_module = client
  import app.services.weather_sync as weather_sync_module

  # Manuelle Felder beim Anlegen und Bearbeiten
  manual = test_client.post(
      "/spots",
      json={
          "name": "Pelzerhaken",
          "region": "ostsee",
          "drive_minutes_from_hh": 75,
          "best_wind_dirs": "O, SO",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
          "latitude": 54.0865,
          "longitude": 10.8655,
          "overnight_spot_name": "Stellplatz Pelzerhaken",
          "overnight_spot_info": "Direkt hinter dem Strand.",
      },
  )
  assert manual.status_code == 201
  manual_spot = manual.json()
  assert manual_spot["overnight_spot_name"] == "Stellplatz Pelzerhaken"
  assert manual_spot["overnight_spot_info"] == "Direkt hinter dem Strand."

  updated_manual = test_client.put(
      f"/spots/{manual_spot['id']}",
      json={"overnight_spot_info": "Aktualisierter Stellplatz-Hinweis."},
  )
  assert updated_manual.status_code == 200
  assert (
      updated_manual.json()["overnight_spot_info"]
      == "Aktualisierter Stellplatz-Hinweis."
  )

  # KI-Fallback, wenn Overpass einen Fehler liefert
  def fake_overpass_down(url, params):
    if "overpass-api.de" in url:
      raise RuntimeError("Overpass timeout")
    if "geocoding-api.open-meteo.com" in url:
      return {"results": []}
    raise AssertionError(f"Unerwartete URL: {url}")

  fake_tip = OvernightTipLLMOutput(
      overnight_spot_name="Wohnmobilhafen Neustadt",
      overnight_spot_info="Ruhiger Stellplatz im Nachbarort, ca. 10 Min. entfernt.",
      estimated_distance_km=5.5,
      estimated_drive_minutes=10,
  )

  with (
      patch.object(
          weather_sync_module,
          "default_fetch_json",
          side_effect=fake_overpass_down,
      ),
      patch.object(
          advisor_module,
          "OpenAI",
          side_effect=lambda api_key, **kw: _DummyClient(
              api_key,
              parsed=fake_tip,
              usage=_DummyUsage(90, 40, 130),
          ),
      ),
  ):
    res = test_client.post(f"/spots/{manual_spot['id']}/overnight-tip")

  assert res.status_code == 200
  data = res.json()
  assert data["source"] == "ai"
  assert data["spot"]["overnight_spot_name"] == "Wohnmobilhafen Neustadt"
  assert data["spot"]["overnight_distance_km"] == 5.5
  assert data["spot"]["overnight_drive_minutes"] == 10
