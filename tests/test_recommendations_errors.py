from types import SimpleNamespace

from fastapi.testclient import TestClient
from openai import LengthFinishReasonError

import app.routes as routes_module
from app.main import app


def test_recommendation_invalid_region_returns_400(monkeypatch):
    client = TestClient(app)

    def _fail_context(region, max_nights):
        raise ValueError(f"Ungültige Region: {region}")

    def _fail_advice(*args, **kwargs):
        raise AssertionError("generate_trip_advice darf nicht laufen.")

    monkeypatch.setattr(routes_module, "build_planning_context", _fail_context)
    monkeypatch.setattr(routes_module, "generate_trip_advice_with_metrics", _fail_advice)

    response = client.post(
        "/recommendations",
        json={
            "region": "nordsee",
            "max_nights": 2,
            "prompt_version": "w5-v2",
            "temperature": 0.2,
            "max_output_tokens": 1500,
        },
    )

    assert response.status_code == 400
    assert "Ungültige Region" in response.json()["detail"]


def test_recommendation_unknown_prompt_version_returns_400(monkeypatch):
    client = TestClient(app)

    monkeypatch.setattr(
        routes_module,
        "build_planning_context",
        lambda region, max_nights: {"top_candidate": {"spot_id": 1}},
    )

    def _fail_prompt(*args, **kwargs):
        raise ValueError("Unbekannte prompt_version: w5-v3-strict")

    monkeypatch.setattr(routes_module, "generate_trip_advice_with_metrics", _fail_prompt)

    response = client.post(
        "/recommendations",
        json={
            "region": "ostsee",
            "max_nights": 2,
            "prompt_version": "w5-v3-strict",
            "temperature": 0.2,
            "max_output_tokens": 1500,
        },
    )

    assert response.status_code == 400
    assert "prompt_version" in response.json()["detail"]


def test_recommendation_length_limit_returns_502(monkeypatch):
    client = TestClient(app)

    monkeypatch.setattr(
        routes_module,
        "build_planning_context",
        lambda region, max_nights: {"top_candidate": {"spot_id": 1}},
    )

    def _fail_length(*args, **kwargs):
        dummy_completion = SimpleNamespace(usage=None)
        raise LengthFinishReasonError(completion=dummy_completion)

    monkeypatch.setattr(routes_module, "generate_trip_advice_with_metrics", _fail_length)

    response = client.post(
        "/recommendations",
        json={
            "region": "ostsee",
            "max_nights": 2,
            "prompt_version": "w5-v2",
            "temperature": 0.2,
            "max_output_tokens": 350,
        },
    )

    assert response.status_code == 502
    assert "Token-Limit" in response.json()["detail"]


def test_recommendation_provider_error_returns_502(monkeypatch):
    client = TestClient(app)

    monkeypatch.setattr(
        routes_module,
        "build_planning_context",
        lambda region, max_nights: {"top_candidate": {"spot_id": 1}},
    )

    def _fail_provider(*args, **kwargs):
        raise RuntimeError("Provider nicht erreichbar.")

    monkeypatch.setattr(routes_module, "generate_trip_advice_with_metrics", _fail_provider)

    response = client.post(
        "/recommendations",
        json={
            "region": "ostsee",
            "max_nights": 2,
            "prompt_version": "w5-v2",
            "temperature": 0.2,
            "max_output_tokens": 1500,
        },
    )

    assert response.status_code == 502
    assert "Provider" in response.json()["detail"]


def test_recommendation_invalid_region_schema_returns_422(monkeypatch):
    client = TestClient(app)

    def _fail_if_called(*args, **kwargs):
        raise AssertionError("Endpoint-Logik darf bei 422 nicht laufen.")

    monkeypatch.setattr(routes_module, "build_planning_context", _fail_if_called)
    monkeypatch.setattr(routes_module, "generate_trip_advice_with_metrics", _fail_if_called)

    response = client.post(
        "/recommendations",
        json={
            "region": "atlantis",
            "max_nights": 2,
            "prompt_version": "w5-v2",
            "temperature": 0.2,
            "max_output_tokens": 1500,
        },
    )

    assert response.status_code == 422
    assert any(
        err.get("loc", [])[-1] == "region" for err in response.json()["detail"]
    )
