from datetime import datetime, timezone
import json
import logging
import math
import re
import sqlite3
import ssl
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.models import SpotLookupResponse, WeatherSyncItemResult

logger = logging.getLogger(__name__)

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
OSRM_ROUTE_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
BRIGHT_SKY_WEATHER_URL = "https://api.brightsky.dev/weather"
BRIGHT_SKY_CURRENT_URL = "https://api.brightsky.dev/current_weather"

HAMBURG_LAT = 53.5511
HAMBURG_LON = 9.9937

DEFAULT_TIMEOUT_S = 10.0
KMH_TO_KNOTS = 1.852

COMPASS_SECTORS = [
    "N",
    "NNO",
    "NO",
    "ONO",
    "O",
    "OSO",
    "SO",
    "SSO",
    "S",
    "SSW",
    "SW",
    "WSW",
    "W",
    "WNW",
    "NW",
    "NNW",
]

# Known Northern German wingfoil spots as coordinate fallback when lat/lon are unset
KNOWN_SPOT_COORDINATES: list[tuple[str, float, float]] = [
    ("altenteil", 54.5315, 11.1235),
    ("gold", 54.4268, 11.1128),
    ("strukkamp", 54.4162, 11.1003),
    ("fehmarn", 54.4550, 11.1500),
    ("meldorf", 54.0885, 8.9835),
    ("speicherkoog", 54.0885, 8.9835),
    ("selenter see", 54.3075, 10.4430),
    ("pelzerhaken", 54.0865, 10.8655),
    ("st. peter-ording", 54.3050, 8.6000),
    ("buesum", 54.1290, 8.8590),
    ("heiligendamm", 54.1425, 11.8425),
    ("kalifornien", 54.4210, 10.3710),
    ("schönberger strand", 54.4146, 10.4093),
    ("laboe", 54.4050, 10.2250),
    ("grüner brink", 54.5130, 11.1960),
    ("heiligenhafen", 54.3740, 10.9790),
    ("suhrendorf", 54.5020, 13.1120),
    ("rømø", 55.1410, 8.4920),
    ("romo", 55.1410, 8.4920),
]

JsonFetcher = Callable[[str, dict[str, Any]], dict[str, Any]]


def degrees_to_direction(degrees: float | int | None) -> str | None:
  if degrees is None:
    return None
  index = int((float(degrees) % 360.0) / 22.5 + 0.5) % 16
  return COMPASS_SECTORS[index]


def resolve_spot_coordinates(
    spot_row: sqlite3.Row,
) -> tuple[float | None, float | None]:
  lat = spot_row["latitude"]
  lon = spot_row["longitude"]
  if lat is not None and lon is not None:
    return float(lat), float(lon)

  name_lower = (spot_row["name"] or "").strip().lower()
  for keyword, default_lat, default_lon in KNOWN_SPOT_COORDINATES:
    if keyword in name_lower:
      return default_lat, default_lon
  return None, None


def _build_ssl_context() -> ssl.SSLContext:
  try:
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
  except Exception:
    return ssl.create_default_context()


def default_fetch_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
  query = urlencode(params)
  full_url = f"{url}?{query}" if query else url
  req = Request(
      full_url,
      headers={
          "Accept": "application/json",
          "User-Agent": "Wind-Reise-Planer/1.0",
      },
  )
  ssl_context = _build_ssl_context()
  try:
    with urlopen(req, timeout=DEFAULT_TIMEOUT_S, context=ssl_context) as resp:
      body = resp.read().decode("utf-8")
      return json.loads(body)
  except (HTTPError, URLError, TimeoutError, ValueError) as exc:
    raise RuntimeError(f"Abruf fehlgeschlagen ({url}): {exc}") from exc


def _normalize_hour_key(timestamp: str) -> str:
  cleaned = timestamp.strip()
  if len(cleaned) >= 13:
    return f"{cleaned[:13]}:00"
  return cleaned


def _extract_hour(timestamp: str) -> int | None:
  cleaned = timestamp.strip()
  if len(cleaned) >= 13 and cleaned[10] in ("T", " "):
    try:
      return int(cleaned[11:13])
    except ValueError:
      return None
  return None


def _is_not_in_future(timestamp_str: str, now_utc: datetime) -> bool:
  cleaned = (timestamp_str or "").strip()
  if not cleaned:
    return False
  try:
    dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    return dt <= now_utc
  except ValueError:
    return True


def _kmh_to_knots(value: float | int | None) -> float | None:
  if value is None:
    return None
  return round(float(value) / KMH_TO_KNOTS, 1)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
  r = 6371.0
  phi1 = math.radians(lat1)
  phi2 = math.radians(lat2)
  dphi = math.radians(lat2 - lat1)
  dlambda = math.radians(lon2 - lon1)
  a = (
      math.sin(dphi / 2.0) ** 2
      + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
  )
  return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _build_geocode_candidates(raw_name: str) -> list[str]:
  cleaned = (raw_name or "").strip()
  if not cleaned:
    return []

  candidates: list[str] = []
  seen: set[str] = set()

  def add(value: str) -> None:
    norm = re.sub(r"\s+", " ", value).strip(" ,;/|()-–")
    key = norm.lower()
    if len(norm) >= 2 and key not in seen:
      seen.add(key)
      candidates.append(norm)

  add(cleaned)

  # Variant without slashes or parentheses
  without_parens = re.sub(r"\(([^)]*)\)", r" \1 ", cleaned)
  add(without_parens.replace("/", " ").replace("|", " "))

  # Split on separators like '/', ',', '|', ' - ', ' – '
  parts = re.split(r"[/,|]|\s+[–-]\s+|\(([^)]*)\)", cleaned)
  for part in parts:
    if part is None:
      continue
    add(part)
    # Also split common German location prepositions (e.g. "Gold auf Fehmarn")
    subparts = re.split(r"\s+(?:auf|bei|am|an\s+der|im|in)\s+", part, flags=re.IGNORECASE)
    for sub in subparts:
      add(sub)

  return candidates


def _pick_best_geocode_result(
    results: list[dict[str, Any]],
    *,
    region_hint: str | None = None,
) -> dict[str, Any]:
  if len(results) == 1:
    return results[0]

  norm_region = (region_hint or "").strip().lower() or None

  def score_item(item: dict[str, Any]) -> tuple[int, int, int, float]:
    lat = float(item.get("latitude", 0.0))
    lon = float(item.get("longitude", 0.0))
    country = str(item.get("country_code") or "").upper()
    in_north_box = 1 if (53.0 <= lat <= 58.5 and 7.5 <= lon <= 15.0) else 0
    in_region = 0
    if in_north_box:
      if norm_region == "ostsee" and lon >= 9.4:
        in_region = 1
      elif norm_region == "nordsee" and lon <= 9.6:
        in_region = 1
      elif norm_region is None:
        in_region = 1
    in_de_dk = 1 if country in {"DE", "DK"} else 0
    dist_hh = _haversine_km(HAMBURG_LAT, HAMBURG_LON, lat, lon)
    return (in_north_box, in_region, in_de_dk, -dist_hh)

  scored = [(score_item(item), item) for item in results]
  north_matches = [pair for pair in scored if pair[0][0] == 1]
  pool = north_matches if north_matches else scored
  return max(pool, key=lambda pair: pair[0])[1]


def _geocode_spot_name(
    raw_name: str,
    *,
    region_hint: str | None = None,
    fetcher: JsonFetcher | None = None,
) -> tuple[float, float, str, str]:
  fetch = fetcher or default_fetch_json
  cleaned = (raw_name or "").strip()
  if not cleaned:
    raise ValueError("Bitte Spot-Name oder Koordinaten angeben.")

  name_lower = cleaned.lower()
  for keyword, known_lat, known_lon in KNOWN_SPOT_COORDINATES:
    if keyword in name_lower:
      return known_lat, known_lon, cleaned, "known-spot"

  candidates = _build_geocode_candidates(cleaned)
  for candidate in candidates:
    # First try Germany with multiple hits so northern spots beat southern homonyms
    geo_data = fetch(
        OPEN_METEO_GEOCODING_URL,
        {
            "name": candidate,
            "count": 10,
            "language": "de",
            "countryCode": "DE",
        },
    )
    results = geo_data.get("results") or []
    if not results:
      # Fallback without country filter (e.g. Danish spots like Hvide Sande)
      geo_data = fetch(
          OPEN_METEO_GEOCODING_URL,
          {
              "name": candidate,
              "count": 10,
              "language": "de",
          },
      )
      results = geo_data.get("results") or []
    if results:
      top = _pick_best_geocode_result(results, region_hint=region_hint)
      resolved_lat = round(float(top["latitude"]), 5)
      resolved_lon = round(float(top["longitude"]), 5)
      resolved_name = str(top.get("name") or candidate)
      return resolved_lat, resolved_lon, resolved_name, "open-meteo-geocoding"

  raise ValueError(f"Ort '{cleaned}' konnte nicht gefunden werden.")


def lookup_spot_location_and_drive(
    *,
    query: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    region_hint: str | None = None,
    fetcher: JsonFetcher | None = None,
) -> SpotLookupResponse:
  fetch = fetcher or default_fetch_json
  resolved_lat = latitude
  resolved_lon = longitude
  resolved_name = (query or "").strip() or None
  geocode_source = "manual"

  if resolved_lat is None or resolved_lon is None:
    if not resolved_name:
      raise ValueError("Bitte Spot-Name oder Koordinaten angeben.")
    resolved_lat, resolved_lon, resolved_name, geocode_source = (
        _geocode_spot_name(
            resolved_name,
            region_hint=region_hint,
            fetcher=fetch,
        )
    )

  # Estimate car drive time from Hamburg via OSRM, fallback to Haversine
  drive_minutes: int
  distance_km: float
  routing_source: str
  try:
    route_url = (
        f"{OSRM_ROUTE_BASE_URL}/{HAMBURG_LON},{HAMBURG_LAT};"
        f"{resolved_lon},{resolved_lat}"
    )
    route_data = fetch(route_url, {"overview": "false"})
    routes = route_data.get("routes") or []
    if not routes:
      raise RuntimeError("Keine Route gefunden.")
    duration_s = float(routes[0]["duration"])
    distance_m = float(routes[0]["distance"])
    drive_minutes = max(10, min(600, round(duration_s / 60.0)))
    distance_km = round(distance_m / 1000.0, 1)
    routing_source = "osrm"
  except RuntimeError as exc:
    logger.info("[weather_sync] OSRM unavailable, using Haversine fallback: %s", exc)
    air_km = _haversine_km(HAMBURG_LAT, HAMBURG_LON, resolved_lat, resolved_lon)
    road_km = air_km * 1.25
    distance_km = round(road_km, 1)
    drive_minutes = max(10, min(600, round((road_km / 75.0) * 60.0)))
    routing_source = "haversine-fallback"

  suggested_region = "nordsee" if resolved_lon < 9.5 else "ostsee"
  return SpotLookupResponse(
      resolved_name=resolved_name or "Spot",
      latitude=resolved_lat,
      longitude=resolved_lon,
      drive_minutes_from_hh=drive_minutes,
      distance_km_from_hh=distance_km,
      suggested_region=suggested_region,
      geocode_source=geocode_source,
      routing_source=routing_source,
  )


def sync_spot_weather(
    conn: sqlite3.Connection,
    spot_row: sqlite3.Row,
    *,
    forecast_days: int = 5,
    fetcher: JsonFetcher | None = None,
) -> WeatherSyncItemResult:
  fetch = fetcher or default_fetch_json
  spot_id = int(spot_row["id"])
  spot_name = str(spot_row["name"])
  lat, lon = resolve_spot_coordinates(spot_row)
  if lat is None or lon is None:
    try:
      lat, lon, _, _ = _geocode_spot_name(
          spot_name,
          region_hint=spot_row["region"],
          fetcher=fetch,
      )
    except (ValueError, RuntimeError):
      raise ValueError(
          f"Spot '{spot_name}' hat keine Koordinaten (latitude/longitude)."
      )

  # Persist resolved coordinates on spot if they were previously unset
  if spot_row["latitude"] is None or spot_row["longitude"] is None:
    conn.execute(
        "UPDATE spots SET latitude = ?, longitude = ? WHERE id = ?",
        (lat, lon, spot_id),
    )

  sources_used: list[str] = []
  warnings: list[str] = []

  # 1. Open-Meteo Wind & Weather Forecast (DWD ICON)
  forecast_by_hour: dict[str, dict[str, Any]] = {}
  daily_meta: dict[str, dict[str, Any]] = {}
  try:
    om_data = fetch(
        OPEN_METEO_FORECAST_URL,
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": "wind_speed_10m,wind_gusts_10m,wind_direction_10m,temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code,sunrise,sunset",
            "wind_speed_unit": "kn",
            "timezone": "Europe/Berlin",
            "forecast_days": max(1, min(forecast_days, 7)),
        },
    )
    daily = om_data.get("daily") or {}
    d_times = daily.get("time") or []
    d_max = daily.get("temperature_2m_max") or []
    d_min = daily.get("temperature_2m_min") or []
    d_codes = daily.get("weather_code") or []
    d_sunrise = daily.get("sunrise") or []
    d_sunset = daily.get("sunset") or []
    for idx, day_str in enumerate(d_times):
      daily_meta[str(day_str)[:10]] = {
          "temp_max_c": (
              round(float(d_max[idx]), 1)
              if idx < len(d_max) and d_max[idx] is not None
              else None
          ),
          "temp_min_c": (
              round(float(d_min[idx]), 1)
              if idx < len(d_min) and d_min[idx] is not None
              else None
          ),
          "weather_code": (
              int(d_codes[idx])
              if idx < len(d_codes) and d_codes[idx] is not None
              else None
          ),
          "sunrise": (
              str(d_sunrise[idx])
              if idx < len(d_sunrise) and d_sunrise[idx] is not None
              else None
          ),
          "sunset": (
              str(d_sunset[idx])
              if idx < len(d_sunset) and d_sunset[idx] is not None
              else None
          ),
      }

    hourly = om_data.get("hourly") or {}
    times = hourly.get("time") or []
    winds = hourly.get("wind_speed_10m") or []
    gusts = hourly.get("wind_gusts_10m") or []
    dirs = hourly.get("wind_direction_10m") or []
    temps = hourly.get("temperature_2m") or []
    wcodes = hourly.get("weather_code") or []

    for idx, ts in enumerate(times):
      wind_val = winds[idx] if idx < len(winds) else None
      if wind_val is None:
        continue
      gust_val = gusts[idx] if idx < len(gusts) else None
      dir_val = dirs[idx] if idx < len(dirs) else None
      temp_val = temps[idx] if idx < len(temps) else None
      code_val = wcodes[idx] if idx < len(wcodes) else None
      hour_key = _normalize_hour_key(str(ts))
      day_key = hour_key[:10]
      day_info = daily_meta.get(day_key, {})
      resolved_code = (
          int(code_val)
          if code_val is not None
          else day_info.get("weather_code")
      )
      forecast_by_hour[hour_key] = {
          "forecast_at": f"{hour_key}:00",
          "wind_knots": round(float(wind_val), 1),
          "gust_knots": round(float(gust_val), 1) if gust_val is not None else None,
          "wind_dir": degrees_to_direction(dir_val) or "N",
          "temp_c": round(float(temp_val), 1) if temp_val is not None else None,
          "wave_height_m": None,
          "wave_period_s": None,
          "wave_dir": None,
          "water_temp_c": None,
          "weather_code": resolved_code,
          "temp_min_c": day_info.get("temp_min_c"),
          "temp_max_c": day_info.get("temp_max_c"),
          "sunrise": day_info.get("sunrise"),
          "sunset": day_info.get("sunset"),
      }
    if forecast_by_hour:
      sources_used.append("open-meteo-forecast")
  except RuntimeError as exc:
    logger.warning("[weather_sync] Open-Meteo forecast error: %s", exc)
    warnings.append(f"Open-Meteo Prognose nicht verfügbar: {exc}")

  # 2. Open-Meteo Marine (Swell)
  swell_points = 0
  if forecast_by_hour:
    try:
      marine_data = fetch(
          OPEN_METEO_MARINE_URL,
          {
              "latitude": lat,
              "longitude": lon,
              "hourly": "wave_height,wave_period,wave_direction,sea_surface_temperature",
              "cell_selection": "sea",
              "timezone": "Europe/Berlin",
              "forecast_days": max(1, min(forecast_days, 7)),
          },
      )
      m_hourly = marine_data.get("hourly") or {}
      m_times = m_hourly.get("time") or []
      m_heights = m_hourly.get("wave_height") or []
      m_periods = m_hourly.get("wave_period") or []
      m_dirs = m_hourly.get("wave_direction") or []
      m_water_temps = m_hourly.get("sea_surface_temperature") or []

      for idx, ts in enumerate(m_times):
        hour_key = _normalize_hour_key(str(ts))
        target = forecast_by_hour.get(hour_key)
        if target is None:
          continue
        h_val = m_heights[idx] if idx < len(m_heights) else None
        p_val = m_periods[idx] if idx < len(m_periods) else None
        d_val = m_dirs[idx] if idx < len(m_dirs) else None
        wt_val = m_water_temps[idx] if idx < len(m_water_temps) else None
        if (
            h_val is not None
            or p_val is not None
            or d_val is not None
            or wt_val is not None
        ):
          target["wave_height_m"] = (
              round(float(h_val), 2) if h_val is not None else None
          )
          target["wave_period_s"] = (
              round(float(p_val), 1) if p_val is not None else None
          )
          target["wave_dir"] = degrees_to_direction(d_val)
          target["water_temp_c"] = (
              round(float(wt_val), 1) if wt_val is not None else None
          )
          swell_points += 1
      if swell_points > 0:
        sources_used.append("open-meteo-marine")
        conn.execute("UPDATE spots SET has_swell = 1 WHERE id = ?", (spot_id,))
    except RuntimeError as exc:
      logger.info("[weather_sync] Marine swell unavailable for %s: %s", spot_name, exc)
      warnings.append("Keine Swell-Daten für diese Position verfügbar.")

  # Save daytime (08-20 Uhr) forecasts into SQLite
  forecasts_saved = 0
  if forecast_by_hour:
    daytime_rows = [
        row
        for key, row in sorted(forecast_by_hour.items())
        if (hour := _extract_hour(key)) is not None and 8 <= hour <= 20
    ]
    if daytime_rows:
      conn.execute("DELETE FROM forecasts WHERE spot_id = ?", (spot_id,))
      for row in daytime_rows:
        conn.execute(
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
                spot_id,
                row["forecast_at"],
                row["wind_knots"],
                row["gust_knots"],
                row["wind_dir"],
                row["temp_c"],
                row["wave_height_m"],
                row["wave_period_s"],
                row["wave_dir"],
                row["weather_code"],
                row["temp_min_c"],
                row["temp_max_c"],
                row["sunrise"],
                row["sunset"],
                row["water_temp_c"],
            ),
        )
      forecasts_saved = len(daytime_rows)

  # 3. Bright Sky (DWD Live Station Readings)
  live_readings_saved = 0
  station_name: str | None = spot_row["live_station_name"]
  station_distance_km: float | None = spot_row["live_station_distance_km"]
  today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

  try:
    bs_data = fetch(
        BRIGHT_SKY_WEATHER_URL,
        {
            "lat": lat,
            "lon": lon,
            "date": today_iso,
            "tz": "Europe/Berlin",
            "units": "dwd",
        },
    )
    bs_weather = bs_data.get("weather") or []
    bs_sources = bs_data.get("sources") or []
    sources_by_id = {
        src.get("id"): src for src in bs_sources if isinstance(src, dict)
    }

    now_utc = datetime.now(timezone.utc)
    valid_obs = [
        entry
        for entry in bs_weather
        if isinstance(entry, dict)
        and entry.get("wind_speed") is not None
        and _is_not_in_future(str(entry.get("timestamp") or ""), now_utc)
    ]
    if not valid_obs:
      current_data = fetch(
          BRIGHT_SKY_CURRENT_URL,
          {
              "lat": lat,
              "lon": lon,
              "tz": "Europe/Berlin",
              "units": "dwd",
          },
      )
      current_entry = current_data.get("weather")
      if isinstance(current_entry, dict) and current_entry.get("wind_speed") is not None:
        valid_obs = [current_entry]
      current_sources = current_data.get("sources") or []
      if current_sources:
        bs_sources = current_sources
        sources_by_id = {
            src.get("id"): src for src in bs_sources if isinstance(src, dict)
        }
    recent_obs = valid_obs[-8:]

    if recent_obs:
      primary_source = sources_by_id.get(recent_obs[-1].get("source_id")) or (
          bs_sources[0] if bs_sources else None
      )
      if isinstance(primary_source, dict):
        if primary_source.get("station_name"):
          station_name = str(primary_source["station_name"])
        raw_dist = primary_source.get("distance")
        if isinstance(raw_dist, (int, float)):
          station_distance_km = round(float(raw_dist) / 1000.0, 1)

      conn.execute(
          """
          UPDATE spots
          SET live_station_name = ?, live_station_distance_km = ?
          WHERE id = ?
          """,
          (station_name, station_distance_km, spot_id),
      )
      conn.execute("DELETE FROM live_wind_readings WHERE spot_id = ?", (spot_id,))

      for obs in recent_obs:
        ts_raw = str(obs.get("timestamp") or "")
        hour_key = _normalize_hour_key(ts_raw)
        fc_match = forecast_by_hour.get(hour_key)

        live_kn = _kmh_to_knots(obs.get("wind_speed"))
        gust_kn = _kmh_to_knots(obs.get("wind_gust_speed"))
        fc_wind_kn = fc_match["wind_knots"] if fc_match else live_kn
        fc_gust_kn = (
            fc_match["gust_knots"]
            if fc_match and fc_match.get("gust_knots") is not None
            else gust_kn
        )
        wind_dir = degrees_to_direction(obs.get("wind_direction"))
        temp_val = obs.get("temperature")
        temp_c = round(float(temp_val), 1) if temp_val is not None else None

        conn.execute(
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
                f"{hour_key}:00",
                fc_wind_kn,
                fc_gust_kn,
                live_kn,
                wind_dir,
                temp_c,
            ),
        )
      live_readings_saved = len(recent_obs)
      sources_used.append("bright-sky-dwd")
    else:
      warnings.append("Bright Sky lieferte keine aktuellen Wind-Messwerte.")
  except RuntimeError as exc:
    logger.warning("[weather_sync] Bright Sky error: %s", exc)
    warnings.append(f"Bright Sky DWD Live-Wind nicht verfügbar: {exc}")

  if live_readings_saved == 0 and forecast_by_hour:
    sorted_keys = sorted(forecast_by_hour.keys())
    today_local = datetime.now().strftime("%Y-%m-%d")
    now_local_key = datetime.now().strftime("%Y-%m-%dT%H:%M")
    today_keys = [k for k in sorted_keys if k.startswith(today_local)]
    if today_keys:
      past_today = [k for k in today_keys if k <= now_local_key]
      if len(past_today) >= 2:
        fallback_keys = past_today[-8:]
      else:
        daytime_today = [
            k for k in today_keys if (h := _extract_hour(k)) is not None and 8 <= h <= 20
        ]
        fallback_keys = (daytime_today or today_keys)[:8]
    else:
      daytime_all = [
          k for k in sorted_keys if (h := _extract_hour(k)) is not None and 8 <= h <= 20
      ]
      fallback_keys = (daytime_all or sorted_keys)[:8]

    if fallback_keys:
      station_name = "Open-Meteo Verlauf (Spot)"
      station_distance_km = 0.0
      conn.execute(
          """
          UPDATE spots
          SET live_station_name = ?, live_station_distance_km = ?
          WHERE id = ?
          """,
          (station_name, station_distance_km, spot_id),
      )
      conn.execute("DELETE FROM live_wind_readings WHERE spot_id = ?", (spot_id,))
      for key in fallback_keys:
        fc = forecast_by_hour[key]
        conn.execute(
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
                f"{key}:00",
                fc["wind_knots"],
                fc["gust_knots"],
                None,
                fc["wind_dir"],
                fc["temp_c"],
            ),
        )
      live_readings_saved = len(fallback_keys)
      sources_used.append("open-meteo-wind-curve")

  if not sources_used:
    raise RuntimeError(
        "Keine öffentliche Wetter-API erreichbar: " + "; ".join(warnings)
    )

  conn.commit()
  return WeatherSyncItemResult(
      spot_id=spot_id,
      spot_name=spot_name,
      latitude=lat,
      longitude=lon,
      forecasts_saved=forecasts_saved,
      swell_points_saved=swell_points,
      live_readings_saved=live_readings_saved,
      station_name=station_name,
      station_distance_km=station_distance_km,
      sources_used=sources_used,
      warnings=warnings,
  )
