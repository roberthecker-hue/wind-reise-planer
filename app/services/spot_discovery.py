import re
import sqlite3
from typing import Any

from app.models import (
    SpotCoverageResponse,
    SpotSuggestRequest,
    SpotSuggestionItem,
    SpotSuggestionLLMItem,
    WindDirCoverageItem,
)
from app.services.board import _parse_wind_dirs, wind_direction_matches

PRIMARY_WIND_DIRS = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]

FERRY_ISLAND_KEYWORDS: tuple[str, ...] = (
    "borkum",
    "norderney",
    "juist",
    "baltrum",
    "langeoog",
    "spiekeroog",
    "wangerooge",
    "helgoland",
    "amrum",
    "föhr",
    "foehr",
    "pellworm",
    "sylt",
    "fanø",
    "fanoe",
    "bornholm",
    "samsø",
    "samsoe",
    "ærø",
    "aeroe",
    "læsø",
    "laesoe",
    "hiddensee",
    "hallig",
)


def _spot_requires_ferry(item: SpotSuggestionLLMItem) -> bool:
  if item.requires_ferry:
    return True
  name_lower = (item.name or "").strip().lower()
  return any(keyword in name_lower for keyword in FERRY_ISLAND_KEYWORDS)


def _clean_optional_campsite_name(value: str | None) -> str | None:
  cleaned = (value or "").strip()
  if not cleaned:
    return None
  if cleaned.lower() in {
      "none",
      "null",
      "keiner",
      "kein",
      "unbekannt",
      "n/a",
      "-",
  }:
    return None
  return cleaned

ENGLISH_TO_GERMAN_DIR: dict[str, str] = {
    "E": "O",
    "NE": "NO",
    "SE": "SO",
    "NNE": "NNO",
    "ENE": "ONO",
    "ESE": "OSO",
    "SSE": "SSO",
}


def normalize_german_wind_dirs(raw_dirs: str) -> str:
  parts = re.split(r"[,;/]+", raw_dirs or "")
  normalized: list[str] = []
  seen: set[str] = set()
  for part in parts:
    token = part.strip().upper()
    if not token:
      continue
    token = ENGLISH_TO_GERMAN_DIR.get(token, token)
    if token not in seen:
      seen.add(token)
      normalized.append(token)
  return ", ".join(normalized) if normalized else "SW, W"


def _is_wildcard_spot(best_wind_dirs: str) -> bool:
  return "ALL" in _parse_wind_dirs(best_wind_dirs or "")


def _normalize_spot_key(name: str) -> str:
  base = re.split(r"[/,]", name or "", maxsplit=1)[0]
  return re.sub(r"\s+", " ", base.strip().lower())


def _region_label(region: str | None) -> str:
  if region == "ostsee":
    return "Ostsee"
  if region == "nordsee":
    return "Nordsee"
  return "Alle Regionen"


def _build_gap_summary(
    *,
    region: str | None,
    total_spots: int,
    wildcard_spots: list[str],
    directions: list[WindDirCoverageItem],
) -> str:
  if total_spots == 0:
    return (
        "Noch keine Spots gespeichert – starte frei mit deinen ersten"
        " Vorschlägen."
    )

  gaps = [item.direction for item in directions if item.status == "gap"]
  lows = [item.direction for item in directions if item.status == "low"]
  prefix = f"{_region_label(region)}: " if region else ""

  if gaps:
    gap_list = ", ".join(gaps)
    if wildcard_spots:
      all_names = ", ".join(wildcard_spots)
      noun = "ALL-Spot" if len(wildcard_spots) == 1 else "ALL-Spots"
      summary = (
          f"{prefix}Für {gap_list} fehlt noch ein dedizierter Spot (nur"
          f" {noun}: {all_names})."
      )
    else:
      summary = f"{prefix}Für {gap_list} gibt es noch keinen Spot."
    if lows:
      summary += f" Kaum abgedeckt: {', '.join(lows)}."
    return summary

  if lows:
    return (
        f"{prefix}Schwach abgedeckt (nur je 1 dedizierter Spot):"
        f" {', '.join(lows)}."
    )

  return f"{prefix}Alle 8 Hauptwindrichtungen sind bereits gut abgedeckt."


def analyze_spot_coverage(
    conn: sqlite3.Connection,
    *,
    region: str | None = None,
) -> tuple[SpotCoverageResponse, list[dict[str, Any]]]:
  normalized_region = region.strip().lower() if region else None
  if normalized_region is not None and normalized_region not in (
      "ostsee",
      "nordsee",
  ):
    raise ValueError(f"Ungültige Region: {region}")

  if normalized_region:
    rows = conn.execute(
        "SELECT * FROM spots WHERE region = ? ORDER BY id ASC",
        (normalized_region,),
    ).fetchall()
  else:
    rows = conn.execute("SELECT * FROM spots ORDER BY id ASC").fetchall()

  spots = [dict(row) for row in rows]
  wildcard_spots = [
      spot["name"]
      for spot in spots
      if _is_wildcard_spot(spot.get("best_wind_dirs") or "")
  ]

  raw_counts: list[tuple[str, int, int]] = []
  for direction in PRIMARY_WIND_DIRS:
    total_count = 0
    specific_count = 0
    for spot in spots:
      best_dirs = spot.get("best_wind_dirs") or ""
      if wind_direction_matches(direction, best_dirs):
        total_count += 1
        if not _is_wildcard_spot(best_dirs):
          specific_count += 1
    raw_counts.append((direction, total_count, specific_count))

  max_specific = max((item[2] for item in raw_counts), default=0)

  directions: list[WindDirCoverageItem] = []
  for direction, total_count, specific_count in raw_counts:
    if specific_count == 0:
      status = "gap"
    elif (specific_count == 1 and max_specific >= 3) or (
        len(spots) >= 3 and specific_count <= 1 and max_specific >= 2
    ):
      status = "low"
    else:
      status = "good"
    directions.append(
        WindDirCoverageItem(
            direction=direction,
            total_count=total_count,
            specific_count=specific_count,
            status=status,
        )
    )

  underrepresented_dirs = [
      item.direction
      for item in sorted(
          (item for item in directions if item.status in ("gap", "low")),
          key=lambda item: (
              item.specific_count,
              item.total_count,
              PRIMARY_WIND_DIRS.index(item.direction),
          ),
      )
  ]

  gap_summary = _build_gap_summary(
      region=normalized_region,
      total_spots=len(spots),
      wildcard_spots=wildcard_spots,
      directions=directions,
  )

  coverage = SpotCoverageResponse(
      region=normalized_region,
      total_spots=len(spots),
      wildcard_spots=wildcard_spots,
      directions=directions,
      underrepresented_dirs=underrepresented_dirs,
      gap_summary=gap_summary,
  )
  return coverage, spots


def build_spot_suggestion_context(
    coverage: SpotCoverageResponse,
    all_spots: list[dict[str, Any]],
    request: SpotSuggestRequest,
) -> dict[str, Any]:
  return {
      "existing_spots": [
          {
              "name": spot["name"],
              "region": spot["region"],
              "drive_minutes_from_hh": spot["drive_minutes_from_hh"],
              "best_wind_dirs": spot["best_wind_dirs"],
              "min_knots": spot["min_knots"],
              "bus_overnight_ok": bool(spot.get("bus_overnight_ok", 1)),
          }
          for spot in all_spots
      ],
      "coverage": {
          "region": coverage.region,
          "underrepresented_dirs": coverage.underrepresented_dirs,
          "gap_summary": coverage.gap_summary,
          "directions": [
              {
                  "direction": item.direction,
                  "specific_count": item.specific_count,
                  "total_count": item.total_count,
                  "status": item.status,
              }
              for item in coverage.directions
          ],
      },
      "filters": {
          "region": request.region,
          "max_drive_minutes": request.max_drive_minutes,
          "bus_overnight_only": request.bus_overnight_only,
          "no_ferry": request.no_ferry,
          "focus_gaps": request.focus_gaps,
          "preference": (request.preference or "").strip() or None,
          "exclude_names": request.exclude_names,
          "count": request.count,
      },
  }


def finalize_spot_suggestions(
    raw_items: list[SpotSuggestionLLMItem],
    *,
    coverage: SpotCoverageResponse,
    existing_names: set[str],
    exclude_names: list[str],
    region_filter: str | None,
    bus_overnight_only: bool,
    no_ferry: bool = True,
    max_drive_minutes: int | None,
    count: int,
) -> list[SpotSuggestionItem]:
  blocked_exact: set[str] = set()
  blocked_keys: set[str] = set()
  for name in list(existing_names) + list(exclude_names):
    cleaned = (name or "").strip().lower()
    if cleaned:
      blocked_exact.add(cleaned)
    key = _normalize_spot_key(name)
    if key:
      blocked_keys.add(key)

  results: list[SpotSuggestionItem] = []
  for item in raw_items:
    name_exact = item.name.strip().lower()
    name_key = _normalize_spot_key(item.name)
    if not name_exact or name_exact in blocked_exact or name_key in blocked_keys:
      continue
    if region_filter and item.region != region_filter:
      continue
    if bus_overnight_only and not item.bus_overnight_ok:
      continue
    requires_ferry = _spot_requires_ferry(item)
    if no_ferry and requires_ferry:
      continue

    normalized_dirs = normalize_german_wind_dirs(item.best_wind_dirs)
    fills_wind_gaps = [
        direction
        for direction in coverage.underrepresented_dirs
        if wind_direction_matches(direction, normalized_dirs)
    ]

    if max_drive_minutes is not None and item.estimated_drive_minutes_from_hh > max_drive_minutes + 30:
      continue

    bus_info = (item.bus_overnight_info or "").strip()
    if not bus_info:
      bus_info = (
          "Stellplatz-/Camping-Situation vor Ort prüfen."
          if item.bus_overnight_ok
          else "Kein Stellplatz im Umkreis von ~20 Min. bekannt – eher als Tagestrip geeignet."
      )

    results.append(
        SpotSuggestionItem(
            name=item.name.strip(),
            region=item.region,
            best_wind_dirs=normalized_dirs,
            min_knots=item.min_knots,
            bus_overnight_ok=item.bus_overnight_ok,
            bus_overnight_info=bus_info,
            nearby_campsite_name=_clean_optional_campsite_name(
                item.nearby_campsite_name
            ),
            requires_ferry=requires_ferry,
            estimated_drive_minutes_from_hh=item.estimated_drive_minutes_from_hh,
            spot_character=item.spot_character.strip(),
            why_it_fits=item.why_it_fits.strip(),
            fills_wind_gaps=fills_wind_gaps,
        )
    )
    blocked_exact.add(name_exact)
    if name_key:
      blocked_keys.add(name_key)

    if len(results) >= count:
      break

  return results
