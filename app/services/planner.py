from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.db import get_connection
from app.models import (
    Forecast,
    LiveTripRecommendationResponse,
    Spot,
    SpotTripEvaluation,
)
from app.services.board import (
    evaluate_day_slots,
    is_hour_in_daylight,
    wind_direction_matches,
)
from app.services.traffic import get_traffic_status

WEEKDAYS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _parse_wind_dirs(raw_dirs: str) -> set[str]:
  return {
      direction.strip().upper()
      for direction in raw_dirs.split(",")
      if direction.strip()
  }


def _extract_date_and_hour(raw: str) -> tuple[str, int | None]:
  cleaned = raw.strip()
  date_part = cleaned[:10]
  hour: int | None = None
  if len(cleaned) >= 13 and cleaned[10] in ("T", " "):
    try:
      hour = int(cleaned[11:13])
    except ValueError:
      hour = None
  return date_part, hour


def _format_short_date(date_str: str) -> str:
  try:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{WEEKDAYS_DE[dt.weekday()]} {dt.day:02d}."
  except ValueError:
    return date_str


def _format_window_label(dates: list[str]) -> str | None:
  if not dates:
    return None
  if len(dates) == 1:
    return _format_short_date(dates[0])
  return f"{_format_short_date(dates[0])} - {_format_short_date(dates[-1])}"


def _format_hhmm_duration(minutes: int) -> str:
  mins = max(0, int(round(minutes)))
  return f"{mins // 60:02d}:{mins % 60:02d}"


def _region_label(region: str) -> str:
  if region == "ostsee":
    return "Ostsee"
  if region == "nordsee":
    return "Nordsee"
  return region


def _find_consecutive_streaks(sorted_dates: list[str]) -> list[list[str]]:
  if not sorted_dates:
    return []
  streaks: list[list[str]] = []
  current: list[str] = [sorted_dates[0]]
  for prev_str, curr_str in zip(sorted_dates, sorted_dates[1:]):
    try:
      prev_dt = datetime.strptime(prev_str, "%Y-%m-%d")
      curr_dt = datetime.strptime(curr_str, "%Y-%m-%d")
      is_next_day = (curr_dt - prev_dt).days == 1
    except ValueError:
      is_next_day = False
    if is_next_day:
      current.append(curr_str)
    else:
      streaks.append(current)
      current = [curr_str]
  streaks.append(current)
  return streaks


def _evaluate_spot_for_trip(
    spot: Spot,
    forecasts: list[Forecast],
    *,
    start_date: str | None = None,
    max_nights: int = 2,
    min_session_hours: int = 2,
    daylight_only: bool = True,
    traffic_delay_minutes: int = 0,
) -> SpotTripEvaluation:
  max_window_days = max(1, max_nights + 1)

  allowed_dates: set[str] | None = None
  if start_date:
    try:
      start_dt = datetime.strptime(start_date[:10], "%Y-%m-%d")
      allowed_dates = {
          (start_dt + timedelta(days=offset)).strftime("%Y-%m-%d")
          for offset in range(max_window_days)
      }
    except ValueError:
      allowed_dates = {start_date[:10]}

  entries_by_day: dict[str, list[tuple[int | None, dict]]] = defaultdict(list)

  for fc in forecasts:
    if fc.spot_id != spot.id:
      continue
    date_part, hour = _extract_date_and_hour(fc.forecast_at)
    if allowed_dates is not None and date_part not in allowed_dates:
      continue
    entries_by_day[date_part].append((
        hour,
        {
            "wind_knots": fc.wind_knots,
            "gust_knots": fc.gust_knots,
            "wind_dir": fc.wind_dir,
            "temp_c": fc.temp_c,
            "sunrise": fc.sunrise,
            "sunset": fc.sunset,
        },
    ))

  good_slots_by_day: dict[str, list[dict]] = {}
  day_wind_hours: dict[str, int] = {}

  for date_part, day_entries in entries_by_day.items():
    day_eval = evaluate_day_slots(
        day_entries,
        min_knots=spot.min_knots,
        best_wind_dirs=spot.best_wind_dirs,
        min_session_hours=min_session_hours,
        daylight_only=daylight_only,
    )
    if day_eval["status"] == "good":
      good_slots_by_day[date_part] = [r for _, r in day_eval["good_entries"]]
      day_wind_hours[date_part] = max(1, int(day_eval["daylight_wind_hours"]))

  good_dates = sorted(good_slots_by_day.keys())
  streaks = _find_consecutive_streaks(good_dates)

  best_window: list[str] = []
  best_window_score = -1.0
  requested_start = start_date[:10] if start_date else None

  for streak in streaks:
    if len(streak) <= max_window_days:
      windows = [streak]
    else:
      windows = [
          streak[i : i + max_window_days]
          for i in range(len(streak) - max_window_days + 1)
      ]

    for win in windows:
      # When user explicitly picked a start day, the trip must actually start on that day
      if requested_start and win[0] != requested_start:
        continue
      win_slots = [r for d in win for r in good_slots_by_day[d]]
      avg_kn = sum(r["wind_knots"] for r in win_slots) / len(win_slots)
      win_hours = sum(day_wind_hours[d] for d in win)
      win_score = len(win) * 100.0 + win_hours * 4.0 + avg_kn
      if win_score > best_window_score:
        best_window_score = win_score
        best_window = win

  consecutive_days = len(best_window)
  if consecutive_days >= 2 and spot.bus_overnight_ok and max_nights >= 1:
    recommended_nights = min(max_nights, consecutive_days - 1)
  else:
    recommended_nights = 0
  stay_overnight = recommended_nights >= 1

  window_slots = [r for d in best_window for r in good_slots_by_day[d]]
  total_wind_hours = sum(day_wind_hours[d] for d in best_window)
  round_trip_minutes = spot.drive_minutes_from_hh * 2 + max(0, traffic_delay_minutes)
  wind_to_drive_ratio = (
      round((total_wind_hours * 60.0) / round_trip_minutes, 2)
      if round_trip_minutes > 0 and total_wind_hours > 0
      else 0.0
  )

  if window_slots:
    max_wind = round(max(r["wind_knots"] for r in window_slots), 1)
    avg_wind = round(
        sum(r["wind_knots"] for r in window_slots) / len(window_slots), 1
    )
    gusts = [r["gust_knots"] for r in window_slots if r["gust_knots"] is not None]
    max_gust = round(max(gusts), 1) if gusts else None
    dir_counts = Counter(r["wind_dir"].strip().upper() for r in window_slots)
    dominant_dir = dir_counts.most_common(1)[0][0]
  else:
    max_wind = None
    avg_wind = None
    max_gust = None
    dominant_dir = None

  # Overall spot score: consecutive wind days > wind quality + session/drive ratio > bus option
  if consecutive_days == 0:
    score = 0.0
  else:
    bus_bonus = 12.0 if stay_overnight else 0.0
    ratio_bonus = min(wind_to_drive_ratio, 3.0) * 6.0
    drive_penalty = spot.drive_minutes_from_hh * 0.06 + max(0, traffic_delay_minutes) * 0.12
    score = round(
        consecutive_days * 40.0
        + (avg_wind or 0.0) * 1.4
        + (max_wind or 0.0) * 0.4
        + ratio_bonus
        + bus_bonus
        - drive_penalty,
        2,
    )

  return SpotTripEvaluation(
      spot_id=spot.id,
      spot_name=spot.name,
      region=spot.region,
      drive_minutes_from_hh=spot.drive_minutes_from_hh,
      bus_overnight_ok=spot.bus_overnight_ok,
      good_days_count=len(good_dates),
      consecutive_wind_days=consecutive_days,
      best_window_dates=best_window,
      best_window_label=_format_window_label(best_window),
      max_wind_knots=max_wind,
      avg_wind_knots=avg_wind,
      max_gust_knots=max_gust,
      dominant_wind_dir=dominant_dir,
      recommended_nights=recommended_nights,
      stay_overnight=stay_overnight,
      total_wind_hours=total_wind_hours,
      round_trip_minutes=round_trip_minutes,
      traffic_delay_minutes=max(0, traffic_delay_minutes),
      wind_to_drive_ratio=wind_to_drive_ratio,
      score=score,
  )


def evaluate_spot(
    spot: Spot,
    forecasts: list[Forecast],
    max_nights: int = 2,
    min_session_hours: int = 2,
    daylight_only: bool = True,
) -> dict:
  trip_eval = _evaluate_spot_for_trip(
      spot,
      forecasts,
      max_nights=max_nights,
      min_session_hours=min_session_hours,
      daylight_only=daylight_only,
  )
  valid_window = set(trip_eval.best_window_dates)
  matching_slots: list[dict] = []

  for fc in forecasts:
    if fc.spot_id != spot.id:
      continue
    date_part, hour = _extract_date_and_hour(fc.forecast_at)
    if date_part not in valid_window:
      continue
    if daylight_only and not is_hour_in_daylight(hour, fc.sunrise, fc.sunset):
      continue
    wind_ok = fc.wind_knots >= spot.min_knots
    dir_ok = wind_direction_matches(fc.wind_dir, spot.best_wind_dirs)
    if wind_ok and dir_ok:
      matching_slots.append({
          "forecast_at": fc.forecast_at,
          "wind_knots": fc.wind_knots,
          "gust_knots": fc.gust_knots,
          "wind_dir": fc.wind_dir,
          "temp_c": fc.temp_c,
      })

  best_knots = trip_eval.max_wind_knots or 0.0

  return {
      "spot_id": spot.id,
      "spot_name": spot.name,
      "region": spot.region,
      "drive_minutes_from_hh": spot.drive_minutes_from_hh,
      "bus_overnight_ok": spot.bus_overnight_ok,
      "matching_slots_count": len(matching_slots),
      "good_days_count": trip_eval.good_days_count,
      "consecutive_wind_days": trip_eval.consecutive_wind_days,
      "best_window_dates": trip_eval.best_window_dates,
      "best_window_label": trip_eval.best_window_label,
      "total_wind_hours": trip_eval.total_wind_hours,
      "wind_to_drive_ratio": trip_eval.wind_to_drive_ratio,
      "best_wind_knots": best_knots,
      "score": trip_eval.score,
      "stay_overnight": trip_eval.stay_overnight,
      "recommended_nights": trip_eval.recommended_nights,
      "matching_slots": matching_slots,
  }


def _load_spots_and_forecasts(
    region: Optional[str] = None,
) -> tuple[list[Spot], list[Forecast]]:
  with get_connection() as conn:
    if region:
      spot_rows = conn.execute(
          "SELECT * FROM spots WHERE region = ? ORDER BY id ASC",
          (region.lower(),),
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
            alert_status=row["alert_status"] or "active",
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
            sunrise=row["sunrise"],
            sunset=row["sunset"],
        )
        for row in forecast_rows
    ]
  return spots, forecasts


def build_planning_context(
    region: Optional[str] = None, max_nights: int = 2
) -> dict:
  spots, forecasts = _load_spots_and_forecasts(region=region)
  active_spots = [spot for spot in spots if spot.alert_status == "active"]
  with get_connection() as conn:
    traffic_status = get_traffic_status(conn)

  evaluations = [
      evaluate_spot(spot, forecasts, max_nights=max_nights) for spot in active_spots
  ]
  evaluations.sort(key=lambda item: item["score"], reverse=True)

  top_spot = evaluations[0] if evaluations else None
  return {
      "origin": "Hamburg",
      "max_nights": max_nights,
      "region_filter": region,
      "top_candidate": top_spot,
      "evaluations": evaluations,
      "traffic": {
          "ostsee": {
              "roads": traffic_status.ostsee.roads,
              "status": traffic_status.ostsee.status,
              "closure_count": traffic_status.ostsee.closure_count,
              "warning_count": traffic_status.ostsee.warning_count,
              "estimated_delay_minutes": traffic_status.ostsee.estimated_delay_minutes,
          },
          "nordsee": {
              "roads": traffic_status.nordsee.roads,
              "status": traffic_status.nordsee.status,
              "closure_count": traffic_status.nordsee.closure_count,
              "warning_count": traffic_status.nordsee.warning_count,
              "estimated_delay_minutes": traffic_status.nordsee.estimated_delay_minutes,
          },
      },
  }


def build_live_trip_recommendation(
    *,
    region: Optional[str] = None,
    start_date: Optional[str] = None,
    max_nights: int = 2,
    min_session_hours: int = 2,
    daylight_only: bool = True,
) -> LiveTripRecommendationResponse:
  spots, forecasts = _load_spots_and_forecasts(region=region)
  active_spots = [spot for spot in spots if spot.alert_status == "active"]
  with get_connection() as conn:
    traffic_status = get_traffic_status(conn)
  traffic_by_region = {
      "ostsee": traffic_status.ostsee,
      "nordsee": traffic_status.nordsee,
  }

  available_dates = sorted({
      _extract_date_and_hour(fc.forecast_at)[0]
      for fc in forecasts
      if fc.forecast_at
  })

  evaluations = [
      _evaluate_spot_for_trip(
          spot,
          forecasts,
          start_date=start_date,
          max_nights=max_nights,
          min_session_hours=min_session_hours,
          daylight_only=daylight_only,
          traffic_delay_minutes=traffic_by_region[spot.region].estimated_delay_minutes,
      )
      for spot in active_spots
  ]
  evaluations.sort(key=lambda ev: ev.score, reverse=True)

  ostsee_candidates = [ev for ev in evaluations if ev.region == "ostsee"]
  nordsee_candidates = [ev for ev in evaluations if ev.region == "nordsee"]
  ostsee_best = ostsee_candidates[0] if ostsee_candidates else None
  nordsee_best = nordsee_candidates[0] if nordsee_candidates else None

  valid_candidates = [ev for ev in evaluations if ev.consecutive_wind_days > 0]
  best_spot = valid_candidates[0] if valid_candidates else None

  now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

  if best_spot is None:
    date_note = (
        f" ab {_format_short_date(start_date)}" if start_date else " im Prognosezeitraum"
    )
    return LiveTripRecommendationResponse(
        generated_at=now_str,
        selected_start_date=start_date,
        max_nights=max_nights,
        min_session_hours=min_session_hours,
        daylight_only=daylight_only,
        worth_going=False,
        trip_type="stay_home",
        recommended_region="keine",
        best_spot=None,
        top_spots=[],
        ostsee_best=ostsee_best,
        nordsee_best=nordsee_best,
        stay_overnight=False,
        recommended_nights=0,
        headline=f"Kein Bus-Trip sinnvoll{date_note}: Zu wenig Tageslicht-Wind",
        reason=(
            f"Weder an der Ostsee noch an der Nordsee erreicht ein Spot{date_note} "
            f"mindestens {min_session_hours} Std. am Stück bei Tageslicht mit passender Richtung."
        ),
        comparison_note=None,
        traffic_note=None,
        traffic_by_region=traffic_by_region,
        available_dates=available_dates,
    )

  best_region_text = _region_label(best_spot.region)
  nights = best_spot.recommended_nights
  nights_word = "Nacht" if nights == 1 else "Nächte"
  days_word = "Tag" if best_spot.consecutive_wind_days == 1 else "Tage"
  window_str = best_spot.best_window_label or ""
  dir_str = f" {best_spot.dominant_wind_dir}" if best_spot.dominant_wind_dir else ""
  wind_str = (
      f"bis {best_spot.max_wind_knots} kn{dir_str}"
      if best_spot.max_wind_knots is not None
      else ""
  )

  if best_spot.stay_overnight:
    trip_type = "bus_trip"
    headline = (
        f"Bus-Trip lohnt sich: {best_region_text} - {best_spot.spot_name} "
        f"({best_spot.consecutive_wind_days} {days_word} am Stück, {nights} {nights_word} im Bus)"
    )
    reason = (
        f"{best_spot.spot_name} bietet {best_spot.consecutive_wind_days} {days_word} am Stück "
        f"mind. {min_session_hours} Std. Tageslicht-Wind — damit lohnt sich 1 Fahrt mit {nights} {nights_word} im Bus."
    )
  else:
    trip_type = "day_trip"
    headline = (
        f"Tagestrip reicht: {best_region_text} - {best_spot.spot_name} ({window_str})"
    )
    if best_spot.consecutive_wind_days == 1:
      efficiency_hint = (
          "Die Anfahrt ist allerdings länger als die nutzbare Windzeit."
          if best_spot.wind_to_drive_ratio < 1.0
          else "Das Verhältnis aus Wasserzeit und Fahrzeit passt für einen Tagestrip."
      )
      reason = (
          f"An {best_spot.spot_name} ist aktuell nur 1 Tag fahrbar. {efficiency_hint}"
      )
    else:
      reason = (
          f"{best_spot.spot_name} bietet passenden Tageslicht-Wind, ist aber für Tagestrips bzw. max_nights=0 konfiguriert."
      )

  # Direct Nordsee vs. Ostsee comparison note
  other_best = nordsee_best if best_spot.region == "ostsee" else ostsee_best
  comparison_note: str | None = None
  if other_best is not None:
    other_region_text = _region_label(other_best.region)
    if other_best.consecutive_wind_days == 0:
      comparison_note = (
          f"Vergleich {other_region_text}: Aktuell kein passender Wingfoil-Tag "
          f"(bester Spot {other_best.spot_name} unter Mindestwind/Richtung)."
      )
    else:
      other_days_word = (
          "Tag" if other_best.consecutive_wind_days == 1 else "Tage"
      )
      other_wind = (
          f"bis {other_best.max_wind_knots} kn"
          if other_best.max_wind_knots is not None
          else ""
      )
      comparison_note = (
          f"Vergleich {other_region_text}: {other_best.spot_name} "
          f"({other_best.consecutive_wind_days} {other_days_word}, "
          f"{other_best.best_window_label}, {other_wind}, "
          f"{_format_hhmm_duration(other_best.drive_minutes_from_hh)} h ab HH)."
      )

  best_traffic = traffic_by_region.get(best_spot.region)
  traffic_note: str | None = None
  if best_traffic and best_traffic.status in ("closure", "warning"):
    roads_str = "/".join(best_traffic.roads)
    parts: list[str] = []
    if best_traffic.closure_count > 0:
      c_word = "Sperrung" if best_traffic.closure_count == 1 else "Sperrungen"
      parts.append(f"{best_traffic.closure_count} {c_word}")
    if best_traffic.warning_count > 0:
      w_word = "Warnung" if best_traffic.warning_count == 1 else "Warnungen"
      parts.append(f"{best_traffic.warning_count} {w_word}")
    traffic_note = (
        f"Verkehr {roads_str}: {', '.join(parts)} "
        f"(ca. +{_format_hhmm_duration(best_traffic.estimated_delay_minutes)} h Puffer berücksichtigt)."
    )

  return LiveTripRecommendationResponse(
      generated_at=now_str,
      selected_start_date=start_date,
      max_nights=max_nights,
      min_session_hours=min_session_hours,
      daylight_only=daylight_only,
      worth_going=True,
      trip_type=trip_type,
      recommended_region=best_spot.region,
      best_spot=best_spot,
      top_spots=valid_candidates[:3],
      ostsee_best=ostsee_best,
      nordsee_best=nordsee_best,
      stay_overnight=best_spot.stay_overnight,
      recommended_nights=nights,
      headline=headline,
      reason=reason,
      comparison_note=comparison_note,
      traffic_note=traffic_note,
      traffic_by_region=traffic_by_region,
      available_dates=available_dates,
  )
