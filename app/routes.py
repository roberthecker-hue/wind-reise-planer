import sqlite3
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status

from app.ai.advisor import generate_and_save_recommendation
from app.db import get_connection
from app.models import Forecast, ForecastCreate, Recommendation, Spot, SpotCreate, SpotUpdate

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
  return {"status": "ok"}


@router.post("/spots", response_model=Spot, status_code=status.HTTP_201_CREATED)
def create_spot(spot: SpotCreate) -> Spot:
  with get_connection() as conn:
    cursor = conn.execute(
        """
            INSERT INTO spots (
                name, region, drive_minutes_from_hh, best_wind_dirs, min_knots, bus_overnight_ok
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
        (
            spot.name,
            spot.region,
            spot.drive_minutes_from_hh,
            spot.best_wind_dirs,
            spot.min_knots,
            int(spot.bus_overnight_ok),
        ),
    )
    conn.commit()
    spot_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()

  return Spot(
      id=row["id"],
      name=row["name"],
      region=row["region"],
      drive_minutes_from_hh=row["drive_minutes_from_hh"],
      best_wind_dirs=row["best_wind_dirs"],
      min_knots=row["min_knots"],
      bus_overnight_ok=bool(row["bus_overnight_ok"]),
  )


@router.get("/spots", response_model=list[Spot])
def list_spots(
    region: Optional[str] = Query(default=None, pattern="^(ostsee|nordsee)$")
) -> list[Spot]:
  with get_connection() as conn:
    if region:
      rows = conn.execute(
          "SELECT * FROM spots WHERE region = ? ORDER BY id ASC", (region,)
      ).fetchall()
    else:
      rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()

  return [
      Spot(
          id=row["id"],
          name=row["name"],
          region=row["region"],
          drive_minutes_from_hh=row["drive_minutes_from_hh"],
          best_wind_dirs=row["best_wind_dirs"],
          min_knots=row["min_knots"],
          bus_overnight_ok=bool(row["bus_overnight_ok"]),
      )
      for row in rows
  ]


@router.get("/spots/{spot_id}", response_model=Spot)
def get_spot(spot_id: int) -> Spot:
  with get_connection() as conn:
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()

  if not row:
    raise HTTPException(status_code=404, detail="Spot not found")

  return Spot(
      id=row["id"],
      name=row["name"],
      region=row["region"],
      drive_minutes_from_hh=row["drive_minutes_from_hh"],
      best_wind_dirs=row["best_wind_dirs"],
      min_knots=row["min_knots"],
      bus_overnight_ok=bool(row["bus_overnight_ok"]),
  )


@router.put("/spots/{spot_id}", response_model=Spot)
def update_spot(spot_id: int, spot_update: SpotUpdate) -> Spot:
  updates = spot_update.model_dump(exclude_unset=True)
  if not updates:
    raise HTTPException(status_code=400, detail="No fields provided for update")

  if "bus_overnight_ok" in updates:
    updates["bus_overnight_ok"] = int(updates["bus_overnight_ok"])

  set_clause = ", ".join(f"{field} = ?" for field in updates)
  values = list(updates.values()) + [spot_id]

  with get_connection() as conn:
    existing = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (spot_id,)
    ).fetchone()
    if not existing:
      raise HTTPException(status_code=404, detail="Spot not found")

    conn.execute(f"UPDATE spots SET {set_clause} WHERE id = ?", values)
    conn.commit()
    row = conn.execute("SELECT * FROM spots WHERE id = ?", (spot_id,)).fetchone()

  return Spot(
      id=row["id"],
      name=row["name"],
      region=row["region"],
      drive_minutes_from_hh=row["drive_minutes_from_hh"],
      best_wind_dirs=row["best_wind_dirs"],
      min_knots=row["min_knots"],
      bus_overnight_ok=bool(row["bus_overnight_ok"]),
  )


@router.delete("/spots/{spot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_spot(spot_id: int) -> None:
  with get_connection() as conn:
    cursor = conn.execute("DELETE FROM spots WHERE id = ?", (spot_id,))
    conn.commit()

  if cursor.rowcount == 0:
    raise HTTPException(status_code=404, detail="Spot not found")


@router.post(
    "/forecasts", response_model=Forecast, status_code=status.HTTP_201_CREATED
)
def create_forecast(forecast: ForecastCreate) -> Forecast:
  with get_connection() as conn:
    spot_row = conn.execute(
        "SELECT id FROM spots WHERE id = ?", (forecast.spot_id,)
    ).fetchone()
    if not spot_row:
      raise HTTPException(status_code=404, detail="Referenced spot not found")

    try:
      cursor = conn.execute(
          """
                INSERT INTO forecasts (
                    spot_id, forecast_at, wind_knots, gust_knots, wind_dir, temp_c
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
          (
              forecast.spot_id,
              forecast.forecast_at,
              forecast.wind_knots,
              forecast.gust_knots,
              forecast.wind_dir,
              forecast.temp_c,
          ),
      )
      conn.commit()
    except sqlite3.IntegrityError as exc:
      raise HTTPException(status_code=400, detail=str(exc)) from exc

    row = conn.execute(
        "SELECT * FROM forecasts WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()

  return Forecast(
      id=row["id"],
      spot_id=row["spot_id"],
      forecast_at=row["forecast_at"],
      wind_knots=row["wind_knots"],
      gust_knots=row["gust_knots"],
      wind_dir=row["wind_dir"],
      temp_c=row["temp_c"],
  )


@router.get("/forecasts", response_model=list[Forecast])
def list_forecasts(
    spot_id: Optional[int] = Query(default=None, gt=0)
) -> list[Forecast]:
  with get_connection() as conn:
    if spot_id is not None:
      rows = conn.execute(
          "SELECT * FROM forecasts WHERE spot_id = ? ORDER BY forecast_at ASC",
          (spot_id,),
      ).fetchall()
    else:
      rows = conn.execute(
          "SELECT * FROM forecasts ORDER BY forecast_at ASC"
      ).fetchall()

  return [
      Forecast(
          id=row["id"],
          spot_id=row["spot_id"],
          forecast_at=row["forecast_at"],
          wind_knots=row["wind_knots"],
          gust_knots=row["gust_knots"],
          wind_dir=row["wind_dir"],
          temp_c=row["temp_c"],
      )
      for row in rows
  ]


@router.post(
    "/recommendations",
    response_model=Recommendation,
    status_code=status.HTTP_201_CREATED,
)
def create_recommendation(
    region: Optional[str] = Query(default=None, pattern="^(ostsee|nordsee)$"),
    max_nights: int = Query(default=2, ge=1, le=2),
) -> Recommendation:
  try:
    return generate_and_save_recommendation(
        region=region, max_nights=max_nights
    )
  except RuntimeError as exc:
    raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/recommendations", response_model=list[Recommendation])
def list_recommendations() -> list[Recommendation]:
  with get_connection() as conn:
    rows = conn.execute(
        "SELECT * FROM recommendations ORDER BY id DESC"
    ).fetchall()

  return [
      Recommendation(
          id=row["id"],
          spot_id=row["spot_id"],
          created_at=row["created_at"],
          recommended_region=row["recommended_region"],
          stay_overnight=bool(row["stay_overnight"]),
          nights=row["nights"],
          summary=row["summary"],
          alternative_program=row["alternative_program"],
          model_name=row["model_name"],
          prompt_version=row["prompt_version"],
      )
      for row in rows
  ]