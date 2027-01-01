from datetime import datetime, timezone
import logging
import sqlite3
from typing import Any

from app.models import (
    RegionTrafficSummary,
    TrafficAlertItem,
    TrafficStatusResponse,
)
from app.services.weather_sync import JsonFetcher, default_fetch_json

logger = logging.getLogger(__name__)

AUTOBAHN_API_BASE = "https://verkehr.autobahn.de/o/autobahn"

REGION_ROADS: dict[str, list[str]] = {
    "ostsee": ["A1"],
    "nordsee": ["A7", "A23"],
}

# Bounding box covering Hamburg to Nordsee/Ostsee/Flensburg corridor
NORTH_DE_LAT_MIN = 53.35
NORTH_DE_LAT_MAX = 55.10
NORTH_DE_LON_MIN = 8.30
NORTH_DE_LON_MAX = 11.50


def _is_in_north_germany(item: dict[str, Any]) -> bool:
  coord = item.get("coordinate")
  if not isinstance(coord, dict):
    return False
  try:
    lat = float(coord.get("lat"))
    lon = float(coord.get("long"))
  except (TypeError, ValueError):
    return False
  return (
      NORTH_DE_LAT_MIN <= lat <= NORTH_DE_LAT_MAX
      and NORTH_DE_LON_MIN <= lon <= NORTH_DE_LON_MAX
  )


def _format_description(raw_desc: Any) -> str | None:
  if isinstance(raw_desc, list):
    lines = [str(line).strip() for line in raw_desc if str(line).strip()]
    text = " | ".join(lines[:3])
    return text[:260] if text else None
  if isinstance(raw_desc, str):
    cleaned = raw_desc.strip()
    return cleaned[:260] if cleaned else None
  return None


def _estimate_delay_minutes(warning_count: int, closure_count: int) -> int:
  closure_delay = min(closure_count * 20, 40)
  warning_delay = min(warning_count * 5, 15)
  return min(45, closure_delay + warning_delay)


def sync_autobahn_traffic(
    conn: sqlite3.Connection,
    *,
    fetcher: JsonFetcher | None = None,
) -> TrafficStatusResponse:
  fetch = fetcher or default_fetch_json
  fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
  any_success = False
  errors: list[str] = []

  for region, roads in REGION_ROADS.items():
    collected: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    region_ok = False

    for road_id in roads:
      for category in ("closure", "warning"):
        url = f"{AUTOBAHN_API_BASE}/{road_id}/services/{category}"
        try:
          payload = fetch(url, {})
          region_ok = True
          any_success = True
        except RuntimeError as exc:
          logger.warning("[traffic] Autobahn API error (%s %s): %s", road_id, category, exc)
          errors.append(f"{road_id}/{category}: {exc}")
          continue

        raw_items = payload.get(category) or []
        if not isinstance(raw_items, list):
          continue

        for item in raw_items:
          if not isinstance(item, dict):
            continue
          if not _is_in_north_germany(item):
            continue
          title = str(item.get("title") or "").strip()
          subtitle = str(item.get("subtitle") or "").strip() or None
          if not title:
            continue
          dedup_key = (road_id, category, title)
          if dedup_key in seen_keys:
            continue
          seen_keys.add(dedup_key)

          is_blocked = (
              category == "closure"
              or str(item.get("isBlocked", "")).strip().lower() == "true"
          )
          collected.append({
              "region": region,
              "road_id": road_id,
              "category": category,
              "external_id": str(item.get("identifier") or "") or None,
              "title": title[:160],
              "subtitle": subtitle[:160] if subtitle else None,
              "description": _format_description(item.get("description")),
              "is_blocked": int(is_blocked),
          })

    if region_ok:
      conn.execute("DELETE FROM traffic_alerts WHERE region = ?", (region,))
      for alert in collected:
        conn.execute(
            """
            INSERT INTO traffic_alerts (
                region,
                road_id,
                category,
                external_id,
                title,
                subtitle,
                description,
                is_blocked,
                fetched_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                alert["region"],
                alert["road_id"],
                alert["category"],
                alert["external_id"],
                alert["title"],
                alert["subtitle"],
                alert["description"],
                alert["is_blocked"],
                fetched_at,
            ),
        )
      conn.execute(
          """
          INSERT INTO traffic_sync_meta (region, fetched_at)
          VALUES (?, ?)
          ON CONFLICT(region) DO UPDATE SET fetched_at = excluded.fetched_at
          """,
          (region, fetched_at),
      )

  if not any_success:
    raise RuntimeError(
        "Autobahn-API nicht erreichbar: " + "; ".join(errors[:3])
    )

  conn.commit()
  return get_traffic_status(conn)


def get_traffic_status(conn: sqlite3.Connection) -> TrafficStatusResponse:
  meta_rows = {
      row["region"]: row["fetched_at"]
      for row in conn.execute("SELECT region, fetched_at FROM traffic_sync_meta").fetchall()
  }
  alert_rows = conn.execute(
      "SELECT * FROM traffic_alerts ORDER BY is_blocked DESC, category ASC, id ASC"
  ).fetchall()

  alerts_by_region: dict[str, list[TrafficAlertItem]] = {
      "ostsee": [],
      "nordsee": [],
  }
  for row in alert_rows:
    reg = row["region"]
    if reg in alerts_by_region:
      alerts_by_region[reg].append(
          TrafficAlertItem(
              road_id=row["road_id"],
              category=row["category"],
              title=row["title"],
              subtitle=row["subtitle"],
              description=row["description"],
              is_blocked=bool(row["is_blocked"]),
          )
      )

  summaries: dict[str, RegionTrafficSummary] = {}
  for region, roads in REGION_ROADS.items():
    fetched_at = meta_rows.get(region)
    items = alerts_by_region[region]
    if fetched_at is None and not items:
      summaries[region] = RegionTrafficSummary(
          region=region,
          roads=roads,
          status="nicht geloggt",
      )
      continue

    closure_count = sum(1 for a in items if a.category == "closure" or a.is_blocked)
    warning_count = sum(1 for a in items if a.category == "warning" and not a.is_blocked)
    delay = _estimate_delay_minutes(warning_count, closure_count)
    if closure_count > 0:
      status = "closure"
    elif warning_count > 0:
      status = "warning"
    else:
      status = "ok"

    summaries[region] = RegionTrafficSummary(
        region=region,
        roads=roads,
        status=status,
        warning_count=warning_count,
        closure_count=closure_count,
        estimated_delay_minutes=delay,
        fetched_at=fetched_at,
        alerts=items[:8],
    )

  return TrafficStatusResponse(
      ostsee=summaries["ostsee"],
      nordsee=summaries["nordsee"],
  )
