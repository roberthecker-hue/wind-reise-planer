import sqlite3

from fastapi import APIRouter, HTTPException, Query
from openai import LengthFinishReasonError, OpenAIError

from app.ai.advisor import generate_trip_advice, get_default_model
from app.db import get_connection
from app.models import (
    ForecastCreate,
    ForecastResponse,
    RecommendationCreateRequest,
    RecommendationResponse,
    SpotCreate,
    SpotResponse,
    SpotUpdate,
)
from app.services.planner import build_planning_context

router = APIRouter()


def _row_to_spot(row: sqlite3.Row) -> dict:
  data = dict(row)
  data["bus_overnight_ok"] = bool(data["bus_overnight_ok"])
  return data


def _row_to_recommendation(row: sqlite3.Row) -> dict:
  data = dict(row)
  data["stay_overnight"] = bool(data["stay_overnight"])
  return data


@router.get("/health")
def health_check() -> dict[str, str]:
  return {"status": "ok"}


@router.post("/spots", response_model=SpotResponse, status_code=201)
def create_spot(payload: SpotCreate):
  with get_connection() as conn:
    cursor = conn.execute(
        """
            INSERT INTO spots (
                name,
                region,
                drive_minutes_from_hh,
                best_wind_dirs,
                min_knots,
                bus_overnight_ok
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
        (
            payload.name,
            payload.region,
            payload.drive_minutes_from_hh,
            payload.best_wind_dirs.strip().upper(),
            payload.min_knots,
            int(payload.bus_overnight_ok),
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


@router.put("/spots/{spot_id}", response_model=SpotResponse)
def update_spot(spot_id: int, payload: SpotUpdate):
  updates = payload.model_dump(exclude_unset=True)
  if "best_wind_dirs" in updates and updates["best_wind_dirs"] is not None:
    updates["best_wind_dirs"] = updates["best_wind_dirs"].strip().upper()
  if "bus_overnight_ok" in updates and updates["bus_overnight_ok"] is not None:
    updates["bus_overnight_ok"] = int(updates["bus_overnight_ok"])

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

    cursor = conn.execute(
        """
            INSERT INTO forecasts (
                spot_id,
                forecast_at,
                wind_knots,
                gust_knots,
                wind_dir,
                temp_c
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
        (
            payload.spot_id,
            payload.forecast_at,
            payload.wind_knots,
            payload.gust_knots,
            payload.wind_dir.strip().upper(),
            payload.temp_c,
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
      advice = generate_trip_advice(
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
          detail="Antwort durch Token-Limit abgebrochen - max_output_tokens erhöhen.",
      ) from exc
    except (OpenAIError, RuntimeError) as exc:
      raise HTTPException(status_code=502, detail=str(exc)) from exc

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
                max_output_tokens
            )
            VALUES (?, datetime('now'), ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        (
            best_spot_id,
            advice.recommended_region,
            int(advice.stay_overnight),
            advice.nights,
            advice.summary,
            advice.alternative_program,
            active_model,
            payload.prompt_version,
            payload.temperature,
            payload.max_output_tokens,
        ),
    )
    conn.commit()
    rec_id = cursor.lastrowid
    row = conn.execute(
        "SELECT * FROM recommendations WHERE id = ?",
        (rec_id,),
    ).fetchone()

  return _row_to_recommendation(row)


@router.get("/recommendations", response_model=list[RecommendationResponse])
def list_recommendations():
  with get_connection() as conn:
    rows = conn.execute(
        "SELECT * FROM recommendations ORDER BY id DESC"
    ).fetchall()
  return [_row_to_recommendation(row) for row in rows]