from datetime import datetime, timezone
import sqlite3

from fastapi import APIRouter, HTTPException, Query
from openai import LengthFinishReasonError, OpenAIError

from app.ai.advisor import (
    generate_spot_suggestions_with_metrics,
    generate_trip_advice_with_metrics,
    get_default_model,
)
from app.db import get_connection
from app.models import (
    ForecastCreate,
    ForecastResponse,
    LiveTripRecommendationResponse,
    LiveWindReadingCreate,
    LiveWindReadingResponse,
    RecommendationCreateRequest,
    RecommendationResponse,
    SpotBoardItem,
    SpotBoardResponse,
    SpotCoverageResponse,
    SpotCreate,
    SpotLookupResponse,
    SpotOvernightTipResponse,
    SpotResponse,
    SpotSuggestRequest,
    SpotSuggestResponse,
    SpotUpdate,
    TrafficStatusResponse,
    WeatherSyncBatchResponse,
    WeatherSyncItemResult,
)
from app.services.board import build_spot_board
from app.services.overnight import find_and_save_overnight_tip
from app.services.planner import (
    build_live_trip_recommendation,
    build_planning_context,
)
from app.services.spot_discovery import (
    analyze_spot_coverage,
    build_spot_suggestion_context,
    finalize_spot_suggestions,
)
from app.services.traffic import get_traffic_status, sync_autobahn_traffic
from app.services.weather_sync import (
    lookup_spot_location_and_drive,
    sync_spot_weather,
)

router = APIRouter()


def _row_to_spot(row: sqlite3.Row) -> dict:
  data = dict(row)
  data["bus_overnight_ok"] = bool(data["bus_overnight_ok"])
  data["has_swell"] = bool(data.get("has_swell", 0))
  data["alert_status"] = data.get("alert_status") or "active"
  return data


def _row_to_recommendation(row: sqlite3.Row) -> dict:
  data = dict(row)
  data["stay_overnight"] = bool(data["stay_overnight"])
  has_usage = any(
      data.get(field) is not None
      for field in ("latency_s", "input_tokens", "output_tokens", "total_tokens")
  )
  data["usage_status"] = "ok" if has_usage else "nicht geloggt"
  return data


@router.get("/health")
def health_check() -> dict[str, str]:
  return {"status": "ok"}


@router.get("/traffic", response_model=TrafficStatusResponse)
def read_traffic_status():
  with get_connection() as conn:
    return get_traffic_status(conn)


@router.post("/traffic/sync", response_model=TrafficStatusResponse)
def refresh_traffic_status():
  with get_connection() as conn:
    try:
      return sync_autobahn_traffic(conn)
    except RuntimeError as exc:
      raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/spots/board", response_model=SpotBoardResponse)
def get_spots_board(
    region: str | None = Query(default=None),
    active_date: str | None = Query(default=None),
    min_session_hours: int = Query(default=2, ge=1, le=8),
    daylight_only: bool = Query(default=True),
):
  with get_connection() as conn:
    return build_spot_board(
        conn,
        region=region,
        active_date=active_date,
        min_session_hours=min_session_hours,
        daylight_only=daylight_only,
    )


@router.get("/spots/lookup", response_model=SpotLookupResponse)
def lookup_spot(
    query: str | None = Query(default=None),
    latitude: float | None = Query(default=None, ge=-90.0, le=90.0),
    longitude: float | None = Query(default=None, ge=-180.0, le=180.0),
    region: str | None = Query(default=None),
):
  try:
    return lookup_spot_location_and_drive(
        query=query,
        latitude=latitude,
        longitude=longitude,
        region_hint=region,
    )
  except ValueError as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc
  except RuntimeError as exc:
    raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/spots/coverage", response_model=SpotCoverageResponse)
def get_spots_coverage(region: str | None = Query(default=None)):
  with get_connection() as conn:
    try:
      coverage, _ = analyze_spot_coverage(conn, region=region)
    except ValueError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc
  return coverage


@router.post("/spots/suggest", response_model=SpotSuggestResponse)
def suggest_spots(payload: SpotSuggestRequest):
  requested_model = getattr(payload, "model", None)
  active_model = requested_model or get_default_model()

  with get_connection() as conn:
    try:
      coverage, _ = analyze_spot_coverage(conn, region=payload.region)
    except ValueError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc

    all_rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()
    all_spots = [dict(row) for row in all_rows]

  suggestion_context = build_spot_suggestion_context(
      coverage=coverage,
      all_spots=all_spots,
      request=payload,
  )

  try:
    batch, metrics = generate_spot_suggestions_with_metrics(
        suggestion_context,
        model=requested_model,
    )
  except ValueError as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc
  except LengthFinishReasonError as exc:
    raise HTTPException(
        status_code=502,
        detail=(
            "Antwort durch Token-Limit abgebrochen - bitte erneut versuchen."
        ),
    ) from exc
  except (OpenAIError, RuntimeError) as exc:
    raise HTTPException(status_code=502, detail=str(exc)) from exc

  existing_names = {spot["name"] for spot in all_spots}
  suggestions = finalize_spot_suggestions(
      batch.suggestions,
      coverage=coverage,
      existing_names=existing_names,
      exclude_names=payload.exclude_names,
      region_filter=payload.region,
      bus_overnight_only=payload.bus_overnight_only,
      no_ferry=payload.no_ferry,
      max_drive_minutes=payload.max_drive_minutes,
      count=payload.count,
  )

  return SpotSuggestResponse(
      coverage=coverage,
      suggestions=suggestions,
      model_name=metrics.get("model_name") or active_model,
      latency_s=metrics.get("latency_s"),
      total_tokens=metrics.get("total_tokens"),
  )


@router.post("/spots/sync-all", response_model=WeatherSyncBatchResponse)
def sync_all_spots_weather(
    region: str | None = Query(default=None),
    forecast_days: int = Query(default=5, ge=1, le=7),
):
  with get_connection() as conn:
    if region:
      rows = conn.execute(
          "SELECT * FROM spots WHERE region = ? ORDER BY id ASC",
          (region.lower(),),
      ).fetchall()
    else:
      rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()

    results: list[WeatherSyncItemResult] = []
    errors: list[str] = []
    for row in rows:
      try:
        results.append(
            sync_spot_weather(conn, row, forecast_days=forecast_days)
        )
      except (ValueError, RuntimeError) as exc:
        errors.append(f"{row['name']}: {exc}")

    if rows and not results and errors:
      raise HTTPException(status_code=502, detail=" | ".join(errors))

    # Best-effort Autobahn traffic sync alongside weather sync
    try:
      sync_autobahn_traffic(conn)
    except RuntimeError:
      pass

  return WeatherSyncBatchResponse(
      synced_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
      results=results,
  )


@router.post("/spots", response_model=SpotResponse, status_code=201)
def create_spot(payload: SpotCreate):
  drive_minutes = payload.drive_minutes_from_hh
  latitude = payload.latitude
  longitude = payload.longitude

  if drive_minutes is None or latitude is None or longitude is None:
    try:
      lookup = lookup_spot_location_and_drive(
          query=payload.name,
          latitude=latitude,
          longitude=longitude,
          region_hint=payload.region,
      )
      if drive_minutes is None:
        drive_minutes = lookup.drive_minutes_from_hh
      if latitude is None:
        latitude = lookup.latitude
      if longitude is None:
        longitude = lookup.longitude
    except (ValueError, RuntimeError) as exc:
      if drive_minutes is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "Fahrzeit konnte nicht automatisch ermittelt werden - bitte"
                f" manuell angeben ({exc})."
            ),
        ) from exc

  with get_connection() as conn:
    cursor = conn.execute(
        """
            INSERT INTO spots (
                name,
                region,
                drive_minutes_from_hh,
                best_wind_dirs,
                min_knots,
                bus_overnight_ok,
                alert_status,
                has_swell,
                live_station_name,
                live_station_distance_km,
                latitude,
                longitude,
                overnight_spot_name,
                overnight_spot_info,
                overnight_spot_lat,
                overnight_spot_lon,
                overnight_distance_km,
                overnight_drive_minutes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        (
            payload.name,
            payload.region,
            drive_minutes,
            payload.best_wind_dirs.strip().upper(),
            payload.min_knots,
            int(payload.bus_overnight_ok),
            payload.alert_status,
            int(payload.has_swell),
            payload.live_station_name,
            payload.live_station_distance_km,
            latitude,
            longitude,
            payload.overnight_spot_name,
            payload.overnight_spot_info,
            payload.overnight_spot_lat,
            payload.overnight_spot_lon,
            payload.overnight_distance_km,
            payload.overnight_drive_minutes,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM spots WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
  return _row_to_spot(row)


@router.get("/spots", response_model=list[SpotResponse])
def list_spots(region: str | None = Query(default=None)):
  with get_connection() as conn:
    if region:
      rows = conn.execute(
          "SELECT * FROM spots WHERE region = ? ORDER BY id ASC",
          (region.lower(),),
      ).fetchall()
    else:
      rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()
  return [_row_to_spot(row) for row in rows]


@router.get("/spots/{spot_id}", response_model=SpotResponse)
def get_spot(spot_id: int):
  with get_connection() as conn:
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()
  if row is None:
    raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
  return _row_to_spot(row)


@router.get("/spots/{spot_id}/board", response_model=SpotBoardItem)
def get_single_spot_board(
    spot_id: int,
    active_date: str | None = Query(default=None),
    min_session_hours: int = Query(default=2, ge=1, le=8),
    daylight_only: bool = Query(default=True),
):
  with get_connection() as conn:
    board = build_spot_board(
        conn,
        spot_id=spot_id,
        active_date=active_date,
        min_session_hours=min_session_hours,
        daylight_only=daylight_only,
    )
  if not board.spots:
    raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
  return board.spots[0]


@router.post(
    "/spots/{spot_id}/overnight-tip",
    response_model=SpotOvernightTipResponse,
)
def fetch_spot_overnight_tip(spot_id: int):
  with get_connection() as conn:
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()
    if row is None:
      raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
    try:
      updated_spot, source = find_and_save_overnight_tip(conn, row)
    except ValueError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LengthFinishReasonError as exc:
      raise HTTPException(
          status_code=502,
          detail="Antwort durch Token-Limit abgebrochen - bitte erneut versuchen.",
      ) from exc
    except (OpenAIError, RuntimeError) as exc:
      raise HTTPException(status_code=502, detail=str(exc)) from exc
  return SpotOvernightTipResponse(spot=updated_spot, source=source)


@router.post(
    "/spots/{spot_id}/sync-weather", response_model=WeatherSyncItemResult
)
def sync_single_spot_weather(
    spot_id: int,
    forecast_days: int = Query(default=5, ge=1, le=7),
):
  with get_connection() as conn:
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()
    if row is None:
      raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
    try:
      return sync_spot_weather(conn, row, forecast_days=forecast_days)
    except ValueError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
      raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.put("/spots/{spot_id}", response_model=SpotResponse)
def update_spot(spot_id: int, payload: SpotUpdate):
  updates = payload.model_dump(exclude_unset=True)
  if "best_wind_dirs" in updates and updates["best_wind_dirs"] is not None:
    updates["best_wind_dirs"] = updates["best_wind_dirs"].strip().upper()
  if "bus_overnight_ok" in updates and updates["bus_overnight_ok"] is not None:
    updates["bus_overnight_ok"] = int(updates["bus_overnight_ok"])
  if "has_swell" in updates and updates["has_swell"] is not None:
    updates["has_swell"] = int(updates["has_swell"])

  with get_connection() as conn:
    existing = conn.execute(
        "SELECT * FROM spots WHERE id = ?", (spot_id,)
    ).fetchone()
    if existing is None:
      raise HTTPException(status_code=404, detail="Spot nicht gefunden.")

    if updates:
      set_clause = ", ".join(f"{col} = ?" for col in updates)
      values = list(updates.values()) + [spot_id]
      conn.execute(
          f"UPDATE spots SET {set_clause} WHERE id = ?",
          values,
      )
      conn.commit()

    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()
  return _row_to_spot(row)


@router.delete("/spots/{spot_id}", status_code=204)
def delete_spot(spot_id: int):
  with get_connection() as conn:
    existing = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (spot_id,)
    ).fetchone()
    if existing is None:
      raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
    conn.execute("DELETE FROM spots WHERE id = ?", (spot_id,))
    conn.commit()


@router.post(
    "/spots/{spot_id}/live-wind",
    response_model=LiveWindReadingResponse,
    status_code=201,
)
def create_live_wind_reading(spot_id: int, payload: LiveWindReadingCreate):
  with get_connection() as conn:
    spot = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (spot_id,)
    ).fetchone()
    if spot is None:
      raise HTTPException(
          status_code=404, detail="Zugehöriger Spot nicht gefunden."
      )

    wind_dir = payload.wind_dir.strip().upper() if payload.wind_dir else None
    cursor = conn.execute(
        """
            INSERT INTO live_wind_readings (
                spot_id,
                measured_at,
                wind_knots,
                gust_knots,
                live_knots,
                wind_dir,
                temp_c
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
        (
            spot_id,
            payload.measured_at,
            payload.wind_knots,
            payload.gust_knots,
            payload.live_knots,
            wind_dir,
            payload.temp_c,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM live_wind_readings WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
  return dict(row)


@router.get(
    "/spots/{spot_id}/live-wind",
    response_model=list[LiveWindReadingResponse],
)
def list_live_wind_readings(spot_id: int):
  with get_connection() as conn:
    spot = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (spot_id,)
    ).fetchone()
    if spot is None:
      raise HTTPException(status_code=404, detail="Spot nicht gefunden.")
    rows = conn.execute(
        "SELECT * FROM live_wind_readings WHERE spot_id = ?"
        " ORDER BY measured_at ASC, id ASC",
        (spot_id,),
    ).fetchall()
  return [dict(row) for row in rows]


@router.post("/forecasts", response_model=ForecastResponse, status_code=201)
def create_forecast(payload: ForecastCreate):
  with get_connection() as conn:
    spot = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (payload.spot_id,)
    ).fetchone()
    if spot is None:
      raise HTTPException(
          status_code=404, detail="Zugehöriger Spot nicht gefunden."
      )

    wave_dir = payload.wave_dir.strip().upper() if payload.wave_dir else None
    cursor = conn.execute(
        """
            INSERT INTO forecasts (
                spot_id,
                forecast_at,
                wind_knots,
                gust_knots,
                wind_dir,
                temp_c,
                wave_height_m,
                wave_period_s,
                wave_dir,
                weather_code,
                temp_min_c,
                temp_max_c,
                sunrise,
                sunset,
                water_temp_c
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        (
            payload.spot_id,
            payload.forecast_at,
            payload.wind_knots,
            payload.gust_knots,
            payload.wind_dir.strip().upper(),
            payload.temp_c,
            payload.wave_height_m,
            payload.wave_period_s,
            wave_dir,
            payload.weather_code,
            payload.temp_min_c,
            payload.temp_max_c,
            payload.sunrise,
            payload.sunset,
            payload.water_temp_c,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM forecasts WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
  return dict(row)


@router.get("/forecasts", response_model=list[ForecastResponse])
def list_forecasts(spot_id: int | None = Query(default=None)):
  with get_connection() as conn:
    if spot_id is not None:
      rows = conn.execute(
          "SELECT * FROM forecasts WHERE spot_id = ? ORDER BY id ASC",
          (spot_id,),
      ).fetchall()
    else:
      rows = conn.execute("SELECT * FROM forecasts ORDER BY id ASC").fetchall()
  return [dict(row) for row in rows]


@router.post(
    "/recommendations", response_model=RecommendationResponse, status_code=201
)
def create_recommendation(payload: RecommendationCreateRequest):
  requested_model = getattr(payload, "model", None)
  active_model = requested_model or get_default_model()

  try:
    planning_context = build_planning_context(
        payload.region,
        payload.max_nights,
    )
  except ValueError as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc

  with get_connection() as conn:
    try:
      advice, metrics = generate_trip_advice_with_metrics(
          planning_context,
          model=requested_model,
          prompt_version=payload.prompt_version,
          temperature=payload.temperature,
          max_output_tokens=payload.max_output_tokens,
      )
    except ValueError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LengthFinishReasonError as exc:
      raise HTTPException(
          status_code=502,
          detail=(
              "Antwort durch Token-Limit abgebrochen - max_output_tokens"
              " erhöhen."
          ),
      ) from exc
    except (OpenAIError, RuntimeError) as exc:
      raise HTTPException(status_code=502, detail=str(exc)) from exc

    resolved_model_name = metrics.get("model_name") or active_model
    top_candidate = (
        planning_context.get("top_candidate")
        if isinstance(planning_context, dict)
        else None
    )
    best_spot_id = (
        top_candidate.get("spot_id")
        if isinstance(top_candidate, dict)
        else None
    )

    cursor = conn.execute(
        """
            INSERT INTO recommendations (
                spot_id,
                created_at,
                recommended_region,
                stay_overnight,
                nights,
                summary,
                alternative_program,
                model_name,
                prompt_version,
                temperature,
                max_output_tokens,
                latency_s,
                input_tokens,
                output_tokens,
                total_tokens
            )
            VALUES (?, datetime('now'), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        (
            best_spot_id,
            advice.recommended_region,
            int(advice.stay_overnight),
            advice.nights,
            advice.summary,
            advice.alternative_program,
            resolved_model_name,
            payload.prompt_version,
            payload.temperature,
            payload.max_output_tokens,
            metrics.get("latency_s"),
            metrics.get("input_tokens"),
            metrics.get("output_tokens"),
            metrics.get("total_tokens"),
        ),
    )
    conn.commit()
    rec_id = cursor.lastrowid
    row = conn.execute(
        "SELECT * FROM recommendations WHERE id = ?",
        (rec_id,),
    ).fetchone()

  return _row_to_recommendation(row)


@router.get(
    "/recommendations/live", response_model=LiveTripRecommendationResponse
)
def get_live_recommendation(
    region: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    max_nights: int = Query(default=2, ge=0, le=5),
    min_session_hours: int = Query(default=2, ge=1, le=8),
    daylight_only: bool = Query(default=True),
):
  return build_live_trip_recommendation(
      region=region,
      start_date=start_date,
      max_nights=max_nights,
      min_session_hours=min_session_hours,
      daylight_only=daylight_only,
  )


@router.get("/recommendations", response_model=list[RecommendationResponse])
def list_recommendations():
  with get_connection() as conn:
    rows = conn.execute(
        "SELECT * FROM recommendations ORDER BY id DESC"
    ).fetchall()
  return [_row_to_recommendation(row) for row in rows]