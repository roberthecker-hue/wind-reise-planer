import logging
import sqlite3
from typing import Any

import app.ai.advisor as advisor_module
import app.services.weather_sync as weather_sync_module

logger = logging.getLogger(__name__)

OVERPASS_API_URL = "https://overpass-api.de/api/interpreter"
OSM_SEARCH_RADIUS_M = 15000
MAX_AI_GEOCODE_DISTANCE_KM = 35.0
CARAVAN_SITE_BONUS_KM = 2.5


def _calculate_spot_to_site_route(
    spot_lat: float,
    spot_lon: float,
    site_lat: float,
    site_lon: float,
    fetcher: weather_sync_module.JsonFetcher,
) -> tuple[float, int]:
  try:
    route_url = (
        f"{weather_sync_module.OSRM_ROUTE_BASE_URL}/{spot_lon},{spot_lat};"
        f"{site_lon},{site_lat}"
    )
    route_data = fetcher(route_url, {"overview": "false"})
    routes = route_data.get("routes") or []
    if not routes:
      raise RuntimeError("Keine Route gefunden.")
    distance_km = round(float(routes[0]["distance"]) / 1000.0, 1)
    drive_minutes = max(1, round(float(routes[0]["duration"]) / 60.0))
    return distance_km, drive_minutes
  except RuntimeError as exc:
    logger.info(
        "[overnight] OSRM unavailable, using Haversine fallback: %s", exc
    )
    air_km = weather_sync_module._haversine_km(
        spot_lat, spot_lon, site_lat, site_lon
    )
    road_km = round(air_km * 1.25, 1)
    drive_minutes = max(1, round((road_km / 50.0) * 60.0))
    return road_km, drive_minutes


def _find_osm_campsite(
    lat: float,
    lon: float,
    fetcher: weather_sync_module.JsonFetcher,
) -> dict[str, Any] | None:
  query = (
      "[out:json][timeout:8];"
      "("
      f'node["tourism"~"^(caravan_site|camp_site)$"]["name"](around:{OSM_SEARCH_RADIUS_M},{lat},{lon});'
      f'way["tourism"~"^(caravan_site|camp_site)$"]["name"](around:{OSM_SEARCH_RADIUS_M},{lat},{lon});'
      ");"
      "out center 25;"
  )
  payload = fetcher(OVERPASS_API_URL, {"data": query})
  elements = payload.get("elements") or []
  if not isinstance(elements, list):
    return None

  best_score = float("inf")
  best_site: dict[str, Any] | None = None

  for elem in elements:
    if not isinstance(elem, dict):
      continue
    tags = elem.get("tags") or {}
    if not isinstance(tags, dict):
      continue
    name = str(tags.get("name") or "").strip()
    tourism = str(tags.get("tourism") or "").strip()
    if not name or tourism not in {"caravan_site", "camp_site"}:
      continue

    site_lat = elem.get("lat")
    site_lon = elem.get("lon")
    if site_lat is None or site_lon is None:
      center = elem.get("center") or {}
      if isinstance(center, dict):
        site_lat = center.get("lat")
        site_lon = center.get("lon")
    if site_lat is None or site_lon is None:
      continue

    try:
      site_lat_f = float(site_lat)
      site_lon_f = float(site_lon)
    except (TypeError, ValueError):
      continue

    air_km = weather_sync_module._haversine_km(lat, lon, site_lat_f, site_lon_f)
    if air_km > (OSM_SEARCH_RADIUS_M / 1000.0):
      continue

    effective_km = air_km - (
        CARAVAN_SITE_BONUS_KM if tourism == "caravan_site" else 0.0
    )
    if effective_km < best_score:
      best_score = effective_km
      city = str(tags.get("addr:city") or tags.get("addr:place") or "").strip()
      best_site = {
          "name": name[:140],
          "tourism": tourism,
          "city": city or None,
          "lat": round(site_lat_f, 5),
          "lon": round(site_lon_f, 5),
      }

  return best_site


def _format_osm_info(site: dict[str, Any]) -> str:
  kind = (
      "Wohnmobilstellplatz"
      if site.get("tourism") == "caravan_site"
      else "Campingplatz"
  )
  city = site.get("city")
  if city:
    return f"{kind} in {city} (Quelle: OpenStreetMap)."
  return f"{kind} in Spot-Nähe (Quelle: OpenStreetMap)."


def find_and_save_overnight_tip(
    conn: sqlite3.Connection,
    spot_row: sqlite3.Row,
    *,
    fetcher: weather_sync_module.JsonFetcher | None = None,
) -> tuple[dict[str, Any], str]:
  fetch = fetcher or weather_sync_module.default_fetch_json
  spot_id = int(spot_row["id"])
  spot_name = str(spot_row["name"])
  region = str(spot_row["region"])

  spot_lat, spot_lon = weather_sync_module.resolve_spot_coordinates(spot_row)
  if spot_lat is None or spot_lon is None:
    try:
      spot_lat, spot_lon, _, _ = weather_sync_module._geocode_spot_name(
          spot_name,
          region_hint=region,
          fetcher=fetch,
      )
      conn.execute(
          "UPDATE spots SET latitude = ?, longitude = ? WHERE id = ?",
          (spot_lat, spot_lon, spot_id),
      )
    except (ValueError, RuntimeError):
      raise ValueError(
          f"Spot '{spot_name}' hat keine Koordinaten (latitude/longitude)."
      )

  overnight_name: str
  overnight_info: str
  overnight_lat: float | None = None
  overnight_lon: float | None = None
  distance_km: float | None = None
  drive_minutes: int | None = None
  source = "openstreetmap"

  osm_site: dict[str, Any] | None = None
  try:
    osm_site = _find_osm_campsite(spot_lat, spot_lon, fetch)
  except RuntimeError as exc:
    logger.warning("[overnight] Overpass API error for %s: %s", spot_name, exc)
    osm_site = None

  if osm_site is not None:
    overnight_name = osm_site["name"]
    overnight_info = _format_osm_info(osm_site)
    overnight_lat = osm_site["lat"]
    overnight_lon = osm_site["lon"]
    distance_km, drive_minutes = _calculate_spot_to_site_route(
        spot_lat, spot_lon, overnight_lat, overnight_lon, fetch
    )
    source = "openstreetmap"
  else:
    tip, _ = advisor_module.generate_overnight_tip_with_metrics({
        "spot_name": spot_name,
        "region": region,
        "latitude": spot_lat,
        "longitude": spot_lon,
    })
    overnight_name = tip.overnight_spot_name
    overnight_info = tip.overnight_spot_info
    distance_km = tip.estimated_distance_km
    drive_minutes = tip.estimated_drive_minutes
    source = "ai"

    try:
      geo_lat, geo_lon, _, _ = weather_sync_module._geocode_spot_name(
          overnight_name,
          region_hint=region,
          fetcher=fetch,
      )
      air_km = weather_sync_module._haversine_km(
          spot_lat, spot_lon, geo_lat, geo_lon
      )
      if air_km <= MAX_AI_GEOCODE_DISTANCE_KM:
        overnight_lat = geo_lat
        overnight_lon = geo_lon
        distance_km, drive_minutes = _calculate_spot_to_site_route(
            spot_lat, spot_lon, geo_lat, geo_lon, fetch
        )
        source = "ai+geocoding"
    except (ValueError, RuntimeError):
      pass

  conn.execute(
      """
      UPDATE spots
      SET overnight_spot_name = ?,
          overnight_spot_info = ?,
          overnight_spot_lat = ?,
          overnight_spot_lon = ?,
          overnight_distance_km = ?,
          overnight_drive_minutes = ?
      WHERE id = ?
      """,
      (
          overnight_name,
          overnight_info,
          overnight_lat,
          overnight_lon,
          distance_km,
          drive_minutes,
          spot_id,
      ),
  )
  conn.commit()

  updated_row = conn.execute(
      "SELECT * FROM spots WHERE id = ?",
      (spot_id,),
  ).fetchone()
  updated = dict(updated_row)
  updated["bus_overnight_ok"] = bool(updated["bus_overnight_ok"])
  updated["has_swell"] = bool(updated.get("has_swell", 0))
  updated["alert_status"] = updated.get("alert_status") or "active"
  return updated, source
