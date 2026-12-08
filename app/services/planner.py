from typing import Optional

from app.db import get_connection
from app.models import Forecast, Spot


def _parse_wind_dirs(raw_dirs: str) -> set[str]:
  return {
      direction.strip().upper()
      for direction in raw_dirs.split(",")
      if direction.strip()
  }


def evaluate_spot(
    spot: Spot, forecasts: list[Forecast], max_nights: int = 2
) -> dict:
  matching_slots: list[dict] = []
  allowed_dirs = _parse_wind_dirs(spot.best_wind_dirs)

  for fc in forecasts:
    if fc.spot_id != spot.id:
      continue
    wind_ok = fc.wind_knots >= spot.min_knots
    dir_ok = (
        not allowed_dirs
        or "ALL" in allowed_dirs
        or fc.wind_dir.strip().upper() in allowed_dirs
    )
    if wind_ok and dir_ok:
      matching_slots.append({
          "forecast_at": fc.forecast_at,
          "wind_knots": fc.wind_knots,
          "gust_knots": fc.gust_knots,
          "wind_dir": fc.wind_dir,
          "temp_c": fc.temp_c,
      })

  best_knots = max(
      (slot["wind_knots"] for slot in matching_slots), default=0.0
  )
  score = round(best_knots * (1.1 if matching_slots else 0.2), 2)
  stay_overnight = bool(spot.bus_overnight_ok and len(matching_slots) >= 2)
  recommended_nights = min(max_nights, 2 if len(matching_slots) >= 4 else 1)

  return {
      "spot_id": spot.id,
      "spot_name": spot.name,
      "region": spot.region,
      "drive_minutes_from_hh": spot.drive_minutes_from_hh,
      "bus_overnight_ok": spot.bus_overnight_ok,
      "matching_slots_count": len(matching_slots),
      "best_wind_knots": best_knots,
      "score": score,
      "stay_overnight": stay_overnight,
      "recommended_nights": recommended_nights,
      "matching_slots": matching_slots,
  }


def build_planning_context(
    region: Optional[str] = None, max_nights: int = 2
) -> dict:
  with get_connection() as conn:
    if region:
      spot_rows = conn.execute(
          "SELECT * FROM spots WHERE region = ? ORDER BY id ASC", (region,)
      ).fetchall()
    else:
      spot_rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()

    spots = [
        Spot(
            id=row["id"],
            name=row["name"],
            region=row["region"],
            drive_minutes_from_hh=row["drive_minutes_from_hh"],
            best_wind_dirs=row["best_wind_dirs"],
            min_knots=row["min_knots"],
            bus_overnight_ok=bool(row["bus_overnight_ok"]),
        )
        for row in spot_rows
    ]

    forecast_rows = conn.execute(
        "SELECT * FROM forecasts ORDER BY forecast_at ASC"
    ).fetchall()
    forecasts = [
        Forecast(
            id=row["id"],
            spot_id=row["spot_id"],
            forecast_at=row["forecast_at"],
            wind_knots=row["wind_knots"],
            gust_knots=row["gust_knots"],
            wind_dir=row["wind_dir"],
            temp_c=row["temp_c"],
        )
        for row in forecast_rows
    ]

  evaluations = [
      evaluate_spot(spot, forecasts, max_nights=max_nights) for spot in spots
  ]
  evaluations.sort(key=lambda item: item["score"], reverse=True)

  top_spot = evaluations[0] if evaluations else None
  return {
      "origin": "Hamburg",
      "max_nights": max_nights,
      "region_filter": region,
      "top_candidate": top_spot,
      "evaluations": evaluations,
  }