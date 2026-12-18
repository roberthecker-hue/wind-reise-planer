import importlib
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from app.models import TripAdviceOutput


class _DummyCompletions:

  def __init__(self, parsed: TripAdviceOutput):
    self._parsed = parsed

  def parse(self, **kwargs):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(parsed=self._parsed),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=20,
            total_tokens=30,
        ),
    )


class _DummyChat:

  def __init__(self, parsed: TripAdviceOutput):
    self.completions = _DummyCompletions(parsed)


class _DummyClient:

  def __init__(self, api_key: str, parsed: TripAdviceOutput):
    self.api_key = api_key
    self.chat = _DummyChat(parsed)


@pytest.fixture
def client(tmp_path, monkeypatch):
  db_path = tmp_path / "test_windplaner.db"
  monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
  monkeypatch.setenv("OPENAI_API_KEY", "test-key")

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
          "name": "Speicherkoog Meldorf",
          "region": "nordsee",
          "drive_minutes_from_hh": 75,
          "best_wind_dirs": "S,SW,W",
          "min_knots": 12.0,
          "bus_overnight_ok": True,
      },
  )
  assert created.status_code == 201
  spot_id = created.json()["id"]

  listed = test_client.get("/spots?region=nordsee")
  assert listed.status_code == 200
  assert len(listed.json()) == 1
  assert listed.json()[0]["name"] == "Speicherkoog Meldorf"

  updated = test_client.put(
      f"/spots/{spot_id}",
      json={"best_wind_dirs": "ALL"},
  )
  assert updated.status_code == 200
  assert updated.json()["best_wind_dirs"] == "ALL"

  deleted = test_client.delete(f"/spots/{spot_id}")
  assert deleted.status_code == 204


def test_forecast_and_recommendation_persistence(client):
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
      summary="Nordwest mit 16 Knoten an Altenteil lohnt einen Trip mit einer Übernachtung im Bus.",
      alternative_program="Spaziergang an der Steilküste bei Altenteil.",
  )

  with patch.object(
      advisor_module,
      "OpenAI",
      side_effect=lambda api_key, **kwargs: _DummyClient(api_key, mock_output),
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
      side_effect=lambda api_key, **kwargs: _DummyClient(api_key, mock_output),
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