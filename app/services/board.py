from collections import defaultdict
from datetime import datetime, timezone
import sqlite3
from typing import Any

from app.models import (
    DailyMatrixColumn,
    HourlyForecastSlot,
    LiveWindPoint,
    LiveWindSummary,
    SpotBoardItem,
    SpotBoardResponse,
    SpotResponse,
    WingfoilStatus,
)

DIRECTION_DEGREES: dict[str, int] = {
    "N": 0,
    "NNO": 22,
    "NNE": 22,
    "NO": 45,
    "NE": 45,
    "ONO": 68,
    "ENE": 68,
    "O": 90,
    "E": 90,
    "OSO": 112,
    "ESE": 112,
    "SO": 135,
    "SE": 135,
    "SSO": 158,
    "SSE": 158,
    "S": 180,
    "SSW": 202,
    "SW": 225,
    "WSW": 248,
    "W": 270,
    "WNW": 292,
    "NW": 315,
    "NNW": 338,
}

WEEKDAYS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
HOURLY_RANGE = range(10, 21)


def weather_code_to_label(code: int | None) -> str | None:
  if code is None:
    return None
  if code == 0:
    return "Sonnig"
  if code in (1, 2):
    return "Heiter"
  if code == 3:
    return "Bewölkt"
  if code in (45, 48):
    return "Nebel"
  if code in (51, 53, 55, 56, 57):
    return "Niesel"
  if code in (61, 63, 65, 66, 67):
    return "Regen"
  if code in (71, 73, 75, 77, 85, 86):
    return "Schnee"
  if code in (80, 81, 82):
    return "Schauer"
  if code in (95, 96, 99):
    return "Gewitter"
  return "Wechselhaft"


def direction_to_degrees(direction: str | None) -> int | None:
  if not direction:
    return None
  return DIRECTION_DEGREES.get(direction.strip().upper())


def _parse_wind_dirs(raw_dirs: str) -> set[str]:
  return {
      part.strip().upper()
      for part in raw_dirs.split(",")
      if part.strip()
  }


def wind_direction_matches(
    wind_dir: str | None,
    best_wind_dirs: str,
    tolerance_deg: int = 23,
) -> bool:
  allowed_dirs = _parse_wind_dirs(best_wind_dirs)
  if not allowed_dirs or "ALL" in allowed_dirs:
    return True
  normalized_dir = (wind_dir or "").strip().upper()
  if not normalized_dir:
    return False
  if normalized_dir in allowed_dirs:
    return True

  actual_deg = direction_to_degrees(normalized_dir)
  if actual_deg is None:
    return False

  for allowed in allowed_dirs:
    allowed_deg = direction_to_degrees(allowed)
    if allowed_deg is None:
      continue
    diff = abs(actual_deg - allowed_deg) % 360
    angular_diff = min(diff, 360 - diff)
    if angular_diff <= tolerance_deg:
      return True
  return False


def evaluate_wingfoil_status(
    wind_knots: float | None,
    gust_knots: float | None,
    wind_dir: str | None,
    min_knots: float,
    best_wind_dirs: str,
) -> WingfoilStatus:
  if wind_knots is None:
    return "none"

  dir_ok = wind_direction_matches(wind_dir, best_wind_dirs)
  wind_ok = wind_knots >= min_knots

  if wind_ok and dir_ok:
    return "good"

  near_threshold = wind_knots >= max(min_knots - 2.5, min_knots * 0.8)
  gust_reaches = gust_knots is not None and gust_knots >= min_knots
  if (dir_ok and (near_threshold or gust_reaches)) or (wind_ok and not dir_ok):
    return "marginal"

  return "none"


def _parse_forecast_timestamp(raw: str) -> tuple[str, int | None]:
  cleaned = raw.strip()
  date_part = cleaned[:10]
  hour: int | None = None
  if len(cleaned) >= 13 and cleaned[10] in ("T", " "):
    try:
      hour = int(cleaned[11:13])
    except ValueError:
      hour = None
  return date_part, hour


def _format_day_header(date_str: str) -> tuple[str, str, str]:
  try:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    weekday = WEEKDAYS_DE[dt.weekday()]
    day_num = f"{dt.day:02d}"
    return weekday, day_num, f"{weekday} {day_num}"
  except ValueError:
    return "--", date_str[-2:], date_str


def _format_time_label(measured_at: str) -> str:
  cleaned = measured_at.strip()
  if len(cleaned) >= 16 and cleaned[10] in ("T", " "):
    return cleaned[11:16]
  return cleaned


def _is_hourly_forecast_row(row: sqlite3.Row) -> bool:
  raw = str(row["forecast_at"] or "").strip()
  return len(raw) >= 16 and raw[10] in ("T", " ") and ":" in raw[11:16]


def _build_live_wind_summary(
    spot: SpotResponse,
    reading_rows: list[sqlite3.Row],
    forecast_rows: list[sqlite3.Row] | None = None,
    active_date: str | None = None,
) -> LiveWindSummary:
  if not reading_rows:
    hourly_rows = [r for r in (forecast_rows or []) if _is_hourly_forecast_row(r)]
    if not hourly_rows:
      return LiveWindSummary(
          available=False,
          status="nicht geloggt",
          station_name=spot.live_station_name,
          distance_km=spot.live_station_distance_km,
      )

    by_day: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in hourly_rows:
      by_day[str(row["forecast_at"])[:10]].append(row)

    today_str = datetime.now().strftime("%Y-%m-%d")
    now_hhmm = datetime.now().strftime("%H:%M")
    target_day: str | None = None
    if today_str in by_day:
      target_day = today_str
    elif active_date and active_date in by_day:
      target_day = active_date
    else:
      target_day = sorted(by_day.keys())[0]

    day_rows = sorted(by_day[target_day], key=lambda r: str(r["forecast_at"]))
    if target_day == today_str:
      up_to_now = [r for r in day_rows if str(r["forecast_at"])[11:16] <= now_hhmm]
      if len(up_to_now) >= 2:
        selected_rows = up_to_now[-8:]
      else:
        daytime = [
            r for r in day_rows if "08:00" <= str(r["forecast_at"])[11:16] <= "20:00"
        ]
        selected_rows = (daytime or day_rows)[:8]
    else:
      daytime = [
          r for r in day_rows if "08:00" <= str(r["forecast_at"])[11:16] <= "20:00"
      ]
      selected_rows = (daytime or day_rows)[:8]

    fallback_series: list[LiveWindPoint] = []
    for row in selected_rows:
      wind_dir = row["wind_dir"].strip().upper() if row["wind_dir"] else None
      fallback_series.append(
          LiveWindPoint(
              time_label=_format_time_label(row["forecast_at"]),
              measured_at=row["forecast_at"],
              wind_knots=row["wind_knots"],
              gust_knots=row["gust_knots"],
              live_knots=None,
              wind_dir=wind_dir,
              wind_dir_deg=direction_to_degrees(wind_dir),
              temp_c=row["temp_c"],
          )
      )

    latest = fallback_series[-1]
    return LiveWindSummary(
        available=True,
        status="ok",
        station_name=spot.live_station_name or "Open-Meteo Verlauf (Spot)",
        distance_km=0.0 if not spot.live_station_name else spot.live_station_distance_km,
        temp_c=latest.temp_c,
        updated_at=latest.measured_at,
        current_wind_knots=latest.wind_knots,
        current_gust_knots=latest.gust_knots,
        current_live_knots=None,
        current_wind_dir=latest.wind_dir,
        current_wind_dir_deg=latest.wind_dir_deg,
        series=fallback_series,
    )

  series: list[LiveWindPoint] = []
  for row in reading_rows:
    wind_dir = row["wind_dir"].strip().upper() if row["wind_dir"] else None
    series.append(
        LiveWindPoint(
            time_label=_format_time_label(row["measured_at"]),
            measured_at=row["measured_at"],
            wind_knots=row["wind_knots"],
            gust_knots=row["gust_knots"],
            live_knots=row["live_knots"],
            wind_dir=wind_dir,
            wind_dir_deg=direction_to_degrees(wind_dir),
            temp_c=row["temp_c"],
        )
    )

  latest = series[-1]
  return LiveWindSummary(
      available=True,
      status="ok",
      station_name=spot.live_station_name or f"Station {spot.name}",
      distance_km=spot.live_station_distance_km,
      temp_c=latest.temp_c,
      updated_at=latest.measured_at,
      current_wind_knots=latest.wind_knots,
      current_gust_knots=latest.gust_knots,
      current_live_knots=latest.live_knots,
      current_wind_dir=latest.wind_dir,
      current_wind_dir_deg=latest.wind_dir_deg,
      series=series,
  )


def _parse_hhmm_minutes(raw: str | None) -> int | None:
  if not raw:
    return None
  cleaned = raw.strip()
  if len(cleaned) >= 16 and cleaned[10] in ("T", " "):
    cleaned = cleaned[11:16]
  if len(cleaned) >= 5 and cleaned[2] == ":":
    try:
      return int(cleaned[:2]) * 60 + int(cleaned[3:5])
    except ValueError:
      return None
  return None


def _format_hhmm(raw: str | None) -> str | None:
  if not raw:
    return None
  cleaned = raw.strip()
  if len(cleaned) >= 16 and cleaned[10] in ("T", " "):
    return cleaned[11:16]
  if len(cleaned) >= 5 and cleaned[2] == ":":
    return cleaned[:5]
  return None


def is_hour_in_daylight(
    hour: int | None,
    sunrise: str | None,
    sunset: str | None,
) -> bool:
  if hour is None:
    return True
  sr_min = _parse_hhmm_minutes(sunrise)
  ss_min = _parse_hhmm_minutes(sunset)
  if sr_min is not None and ss_min is not None:
    return (hour * 60 + 30) >= sr_min and (hour * 60) <= ss_min
  return 8 <= hour <= 20


def longest_consecutive_hours(hours: list[int]) -> int:
  if not hours:
    return 0
  sorted_h = sorted(set(hours))
  best = 1
  curr = 1
  for prev_h, curr_h in zip(sorted_h, sorted_h[1:]):
    if curr_h == prev_h + 1:
      curr += 1
      if curr > best:
        best = curr
    else:
      curr = 1
  return best


def evaluate_day_slots(
    entries: list[tuple[int | None, Any]],
    *,
    min_knots: float,
    best_wind_dirs: str,
    min_session_hours: int = 2,
    daylight_only: bool = True,
) -> dict[str, Any]:
  sunrise_raw = next(
      (r["sunrise"] for _, r in entries if r["sunrise"]), None
  )
  sunset_raw = next(
      (r["sunset"] for _, r in entries if r["sunset"]), None
  )

  hourly_entries = [(h, r) for h, r in entries if h is not None]
  is_hourly_series = len(hourly_entries) >= 3

  daylight_entries = [
      (h, r)
      for h, r in entries
      if not daylight_only or is_hour_in_daylight(h, sunrise_raw, sunset_raw)
  ]
  eval_entries = daylight_entries if daylight_entries else entries

  good_entries: list[tuple[int | None, Any]] = []
  marginal_entries: list[tuple[int | None, Any]] = []

  for h, r in eval_entries:
    w_dir = r["wind_dir"].strip().upper() if r["wind_dir"] else None
    st = evaluate_wingfoil_status(
        r["wind_knots"],
        r["gust_knots"],
        w_dir,
        min_knots,
        best_wind_dirs,
    )
    if st == "good":
      good_entries.append((h, r))
    elif st == "marginal":
      marginal_entries.append((h, r))

  good_hours = [h for h, _ in good_entries if h is not None]
  max_consec = longest_consecutive_hours(good_hours)
  if not is_hourly_series and good_entries and max_consec == 0:
    max_consec = min_session_hours

  if is_hourly_series:
    if max_consec >= min_session_hours:
      day_status: WingfoilStatus = "good"
    elif good_entries or marginal_entries:
      day_status = "marginal"
    else:
      day_status = "none"
  else:
    if good_entries:
      day_status = "good"
    elif marginal_entries:
      day_status = "marginal"
    else:
      day_status = "none"

  # Representative slot: if day is good, pick strongest good daylight slot so
  # matrix direction/speed always aligns with the green checkmark
  if day_status == "good" and good_entries:
    rep_pool = [r for _, r in good_entries]
  elif marginal_entries:
    rep_pool = [r for _, r in marginal_entries]
  else:
    rep_pool = [r for _, r in eval_entries]

  rep = max(rep_pool, key=lambda r: (r["wind_knots"], r["gust_knots"] or 0.0))

  return {
      "status": day_status,
      "rep": rep,
      "good_entries": good_entries,
      "daylight_wind_hours": len(good_hours) if good_hours else (len(good_entries) if day_status == "good" else 0),
      "max_consecutive_wind_hours": max_consec,
      "sunrise": _format_hhmm(sunrise_raw),
      "sunset": _format_hhmm(sunset_raw),
      "sunrise_raw": sunrise_raw,
      "sunset_raw": sunset_raw,
  }


def build_spot_board_item(
    spot_row: sqlite3.Row,
    forecast_rows: list[sqlite3.Row],
    live_rows: list[sqlite3.Row],
    active_date_override: str | None = None,
    min_session_hours: int = 2,
    daylight_only: bool = True,
) -> SpotBoardItem:
  spot_keys = set(spot_row.keys())
  spot = SpotResponse(
      id=spot_row["id"],
      name=spot_row["name"],
      region=spot_row["region"],
      drive_minutes_from_hh=spot_row["drive_minutes_from_hh"],
      best_wind_dirs=spot_row["best_wind_dirs"],
      min_knots=spot_row["min_knots"],
      bus_overnight_ok=bool(spot_row["bus_overnight_ok"]),
      alert_status=spot_row["alert_status"] or "active",
      has_swell=bool(spot_row["has_swell"]),
      live_station_name=spot_row["live_station_name"],
      live_station_distance_km=spot_row["live_station_distance_km"],
      latitude=spot_row["latitude"],
      longitude=spot_row["longitude"],
      overnight_spot_name=(
          spot_row["overnight_spot_name"]
          if "overnight_spot_name" in spot_keys
          else None
      ),
      overnight_spot_info=(
          spot_row["overnight_spot_info"]
          if "overnight_spot_info" in spot_keys
          else None
      ),
      overnight_spot_lat=(
          spot_row["overnight_spot_lat"]
          if "overnight_spot_lat" in spot_keys
          else None
      ),
      overnight_spot_lon=(
          spot_row["overnight_spot_lon"]
          if "overnight_spot_lon" in spot_keys
          else None
      ),
      overnight_distance_km=(
          spot_row["overnight_distance_km"]
          if "overnight_distance_km" in spot_keys
          else None
      ),
      overnight_drive_minutes=(
          spot_row["overnight_drive_minutes"]
          if "overnight_drive_minutes" in spot_keys
          else None
      ),
  )

  grouped_by_date: dict[str, list[tuple[int | None, sqlite3.Row]]] = defaultdict(
      list
  )
  has_any_swell_value = False

  for fc in forecast_rows:
    date_part, hour = _parse_forecast_timestamp(fc["forecast_at"])
    grouped_by_date[date_part].append((hour, fc))
    if (
        fc["wave_height_m"] is not None
        or fc["wave_period_s"] is not None
        or fc["wave_dir"] is not None
    ):
      has_any_swell_value = True

  daily_columns: list[DailyMatrixColumn] = []
  sorted_dates = sorted(grouped_by_date.keys())

  for date_str in sorted_dates:
    entries = grouped_by_date[date_str]
    hourly_map: dict[int, sqlite3.Row] = {}
    for hour, fc in entries:
      if hour is not None:
        hourly_map[hour] = fc

    day_eval = evaluate_day_slots(
        entries,
        min_knots=spot.min_knots,
        best_wind_dirs=spot.best_wind_dirs,
        min_session_hours=min_session_hours,
        daylight_only=daylight_only,
    )
    rep = day_eval["rep"]
    day_status = day_eval["status"]
    sunrise_raw = day_eval["sunrise_raw"]
    sunset_raw = day_eval["sunset_raw"]

    rep_dir = rep["wind_dir"].strip().upper() if rep["wind_dir"] else None
    rep_wave_dir = rep["wave_dir"].strip().upper() if rep["wave_dir"] else None

    hourly_slots: list[HourlyForecastSlot] = []
    for h in HOURLY_RANGE:
      fc = hourly_map.get(h)
      slot_daylight = is_hour_in_daylight(h, sunrise_raw, sunset_raw)
      if fc is None:
        hourly_slots.append(
            HourlyForecastSlot(
                hour=h,
                label=f"{h:02d}:00",
                is_daylight=slot_daylight,
                data_status="nicht geloggt",
            )
        )
      else:
        fc_dir = fc["wind_dir"].strip().upper() if fc["wind_dir"] else None
        fc_wave_dir = fc["wave_dir"].strip().upper() if fc["wave_dir"] else None
        hourly_slots.append(
            HourlyForecastSlot(
                hour=h,
                label=f"{h:02d}:00",
                forecast_at=fc["forecast_at"],
                wingfoil_status=evaluate_wingfoil_status(
                    fc["wind_knots"],
                    fc["gust_knots"],
                    fc_dir,
                    spot.min_knots,
                    spot.best_wind_dirs,
                ),
                wind_knots=fc["wind_knots"],
                gust_knots=fc["gust_knots"],
                wind_dir=fc_dir,
                wind_dir_deg=direction_to_degrees(fc_dir),
                temp_c=fc["temp_c"],
                weather_code=fc["weather_code"],
                weather_label=weather_code_to_label(fc["weather_code"]),
                wave_height_m=fc["wave_height_m"],
                wave_period_s=fc["wave_period_s"],
                wave_dir=fc_wave_dir,
                wave_dir_deg=direction_to_degrees(fc_wave_dir),
                water_temp_c=fc["water_temp_c"],
                is_daylight=slot_daylight,
                data_status="ok",
            )
        )

    all_day_rows = [fc for _, fc in entries]
    stored_max = [
        float(r["temp_max_c"]) for r in all_day_rows if r["temp_max_c"] is not None
    ]
    stored_min = [
        float(r["temp_min_c"]) for r in all_day_rows if r["temp_min_c"] is not None
    ]
    hourly_temps = [
        float(r["temp_c"]) for r in all_day_rows if r["temp_c"] is not None
    ]
    day_temp_max = (
        round(max(stored_max), 1)
        if stored_max
        else (round(max(hourly_temps), 1) if hourly_temps else None)
    )
    day_temp_min = (
        round(min(stored_min), 1)
        if stored_min
        else (round(min(hourly_temps), 1) if hourly_temps else None)
    )

    day_codes = [
        int(r["weather_code"]) for r in all_day_rows if r["weather_code"] is not None
    ]
    day_weather_code = (
        int(rep["weather_code"])
        if rep["weather_code"] is not None
        else (max(day_codes) if day_codes else None)
    )

    weekday_short, day_number, label = _format_day_header(date_str)
    daily_columns.append(
        DailyMatrixColumn(
            date=date_str,
            weekday_short=weekday_short,
            day_number=day_number,
            label=label,
            is_active=False,
            wingfoil_status=day_status,
            wind_knots=rep["wind_knots"],
            gust_knots=rep["gust_knots"],
            wind_dir=rep_dir,
            wind_dir_deg=direction_to_degrees(rep_dir),
            temp_c=rep["temp_c"],
            temp_max_c=day_temp_max,
            temp_min_c=day_temp_min,
            weather_code=day_weather_code,
            weather_label=weather_code_to_label(day_weather_code),
            sunrise=day_eval["sunrise"],
            sunset=day_eval["sunset"],
            daylight_wind_hours=day_eval["daylight_wind_hours"],
            max_consecutive_wind_hours=day_eval["max_consecutive_wind_hours"],
            wave_height_m=rep["wave_height_m"],
            wave_period_s=rep["wave_period_s"],
            wave_dir=rep_wave_dir,
            wave_dir_deg=direction_to_degrees(rep_wave_dir),
            water_temp_c=rep["water_temp_c"],
            hourly=hourly_slots,
        )
    )

  active_date: str | None = None
  if daily_columns:
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if active_date_override and any(
        col.date == active_date_override for col in daily_columns
    ):
      active_date = active_date_override
    elif any(col.date == today_str for col in daily_columns):
      active_date = today_str
    else:
      first_good = next(
          (col.date for col in daily_columns if col.wingfoil_status == "good"),
          None,
      )
      active_date = first_good or daily_columns[0].date

    for col in daily_columns:
      col.is_active = col.date == active_date

  live_wind = _build_live_wind_summary(
      spot,
      live_rows,
      forecast_rows=forecast_rows,
      active_date=active_date,
  )
  swell_available = bool(spot.has_swell or has_any_swell_value)
  data_status = "ok" if daily_columns else "nicht geloggt"

  return SpotBoardItem(
      spot=spot,
      alert_status=spot.alert_status,
      active_date=active_date,
      swell_available=swell_available,
      daily_matrix=daily_columns,
      live_wind=live_wind,
      data_status=data_status,
  )


def build_spot_board(
    conn: sqlite3.Connection,
    region: str | None = None,
    spot_id: int | None = None,
    active_date: str | None = None,
    min_session_hours: int = 2,
    daylight_only: bool = True,
) -> SpotBoardResponse:
  if spot_id is not None:
    spot_rows = conn.execute(
        "SELECT * FROM spots WHERE id = ?", (spot_id,)
    ).fetchall()
  elif region:
    spot_rows = conn.execute(
        "SELECT * FROM spots WHERE region = ? ORDER BY id ASC",
        (region.lower(),),
    ).fetchall()
  else:
    spot_rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()

  forecast_rows = conn.execute(
      "SELECT * FROM forecasts ORDER BY forecast_at ASC, id ASC"
  ).fetchall()
  live_rows = conn.execute(
      "SELECT * FROM live_wind_readings ORDER BY measured_at ASC, id ASC"
  ).fetchall()

  forecasts_by_spot: dict[int, list[sqlite3.Row]] = defaultdict(list)
  for row in forecast_rows:
    forecasts_by_spot[row["spot_id"]].append(row)

  live_by_spot: dict[int, list[sqlite3.Row]] = defaultdict(list)
  for row in live_rows:
    live_by_spot[row["spot_id"]].append(row)

  items = [
      build_spot_board_item(
          spot_row=row,
          forecast_rows=forecasts_by_spot.get(row["id"], []),
          live_rows=live_by_spot.get(row["id"], []),
          active_date_override=active_date,
          min_session_hours=min_session_hours,
          daylight_only=daylight_only,
      )
      for row in spot_rows
  ]
  return SpotBoardResponse(
      generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
      spots=items,
  )
