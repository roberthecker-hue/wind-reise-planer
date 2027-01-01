import logging
import os
import time
from pathlib import Path
from typing import Any

from openai import APIConnectionError, APIStatusError, LengthFinishReasonError, OpenAI, OpenAIError

from app.models import (
    OvernightTipLLMOutput,
    SpotSuggestionBatchOutput,
    TripAdviceOutput,
)

logger = logging.getLogger(__name__)

DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
DEFAULT_OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
DEFAULT_PROMPT_VERSION = "w5-v2"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _is_openrouter_enabled() -> bool:
  return os.getenv("USE_OPENROUTER", "false").strip().lower() in {
      "1",
      "true",
      "yes",
      "on",
  }


def get_default_model() -> str:
  if _is_openrouter_enabled():
    return os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
  return os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)


DEFAULT_MODEL: str = get_default_model()

SYSTEM_PROMPTS: dict[str, str] = {
    "w4-v2": (
        "Du bist ein präziser Reiseplaner für Wingfoil- und Camper-Bus-Trips"
        " (1 bis 2 Nächte) ab Hamburg an Nord- und Ostsee. Bewerte die"
        " übergebenen Spot- und Prognosedaten sachlich und klar. Wenn keine"
        " passenden Windslots vorhanden sind, setze recommended_region auf"
        ' "keine", stay_overnight auf false und nights auf 0. Schreibe'
        " summary und alternative_program ohne führende Satzzeichen,"
        " Aufzählungszeichen oder Floskeln."
    ),
    "w5-v1": (
        "Du bist ein präziser Reiseplaner für Wingfoil- und Camper-Bus-Trips"
        " (1 bis 2 Nächte) ab Hamburg an Nord- und Ostsee. Gewichte Windstärke,"
        " passende Windrichtung und Fahrzeit ab Hamburg realistisch. Wenn keine"
        " passenden Windslots vorliegen, setze recommended_region auf"
        ' "keine", stay_overnight auf false und nights auf 0. Antworte knapp,'
        " konkret und im aktiven Stil ohne führende Satzzeichen oder"
        " Füllwörter.\n\n"
        "Beispiel (1 Nacht, Ostsee):\n"
        "Eingabe: Region ostsee, bester Spot Altenteil auf Fehmarn (120 Min ab"
        " HH, 16 kn NW, Übernachtung möglich), max_nights=2.\n"
        "Ausgabe: recommended_region='ostsee', best_spot_name='Altenteil auf"
        " Fehmarn', stay_overnight=true, nights=1,\n"
        "summary='Nordwest mit 16 Knoten an Altenteil lohnt einen Trip mit"
        " einer Übernachtung im Bus.',\n"
        "alternative_program='Spaziergang an der Steilküste bei Altenteil"
        " und warmer Kaffee im Bus.'"
    ),
    "w5-v2": (
        "Du bist ein präziser Reiseplaner für Wingfoil- und Camper-Bus-Trips"
        " (1 bis 2 Nächte) ab Hamburg an Nord- und Ostsee. Gewichte Windstärke,"
        " passende Windrichtung, Tageslicht-Windstunden und Fahrzeit ab Hamburg"
        " realistisch. WICHTIGE REGEL für Übernachtungen: Setze stay_overnight"
        " NUR dann auf true (und nights >= 1), wenn am Spot mindestens 2"
        " aufeinanderfolgende Tage (consecutive_wind_days >= 2) Wind haben."
        " Bei nur 1 Windtag (consecutive_wind_days == 1) empfiehl einen"
        " Tagestrip mit stay_overnight=false und nights=0. Wenn keine"
        " passenden Windslots vorliegen, setze recommended_region auf"
        ' "keine", stay_overnight auf false und nights auf 0. Formuliere'
        " alternative_program immer frisch, konkret und passend zum jeweiligen"
        " echten Spot, der Umgebung, der Temperatur und dem Wetter (nie leer,"
        " keine Floskeln und keine Beispieltexte kopieren).\n\n"
        "Beispiel 1 (2 Tage am Stück Wind -> Bus-Trip mit 1 Nacht):\n"
        "Eingabe: Region ostsee, bester Spot Beispielspot Nord (110 Min ab HH,"
        " consecutive_wind_days=2, 16 kn NW, stay_overnight=true,"
        " recommended_nights=1), max_nights=2.\n"
        "Ausgabe: recommended_region='ostsee', best_spot_name='Beispielspot"
        " Nord', stay_overnight=true, nights=1,\n"
        "summary='Zwei Tage Nordwest am Stück mit 16 Knoten am Beispielspot"
        " Nord lohnen einen Bus-Trip mit einer Übernachtung.',\n"
        "alternative_program='<Konkrete lokale Aktivität passend zu Ort,"
        " Temperatur und Wetter>'\n\n"
        "Beispiel 2 (Nur 1 Tag Wind -> Tagestrip, keine Übernachtung):\n"
        "Eingabe: Region nordsee, bester Spot Beispielspot West (80 Min ab HH,"
        " consecutive_wind_days=1, 14 kn SW, stay_overnight=false,"
        " recommended_nights=0), max_nights=2.\n"
        "Ausgabe: recommended_region='nordsee', best_spot_name='Beispielspot"
        " West', stay_overnight=false, nights=0,\n"
        "summary='Am Beispielspot West ist nur ein Tag mit 14 Knoten Südwest"
        " fahrbar, daher reicht ein Tagestrip ohne Übernachtung.',\n"
        "alternative_program='<Konkrete lokale Aktivität passend zu Ort,"
        " Temperatur und Wetter>'\n\n"
        "Beispiel 3 (Flaute, keine passenden Windslots):\n"
        "Eingabe: Region ostsee, kein Spot erreicht Mindestwind, max_nights=2.\n"
        "Ausgabe: recommended_region='keine', best_spot_name=null,"
        " stay_overnight=false, nights=0,\n"
        "summary='Zu wenig Wind für Wingfoil in der Region ostsee.',\n"
        "alternative_program='<Konkreter wetterpassender Ausflug ohne"
        " Wingfoil ab Hamburg>'"
    ),
}


def _load_dotenv_if_present() -> None:
  env_path = Path(__file__).resolve().parent.parent.parent / ".env"
  if not env_path.is_file():
    return
  for line in env_path.read_text(encoding="utf-8").splitlines():
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
      continue
    key, value = stripped.split("=", 1)
    key = key.strip()
    value = value.strip().strip('"').strip("'")
    if key and key not in os.environ:
      os.environ[key] = value


def _resolve_client_and_model(
    model: str | None, use_openrouter: bool
) -> tuple[OpenAI, str, str]:
  if use_openrouter:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
      raise RuntimeError("OPENROUTER_API_KEY ist nicht gesetzt.")
    chosen_model = (
        (model or "").strip()
        or os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip()
    )
    if "/" not in chosen_model:
      chosen_model = f"openai/{chosen_model}"
    client = OpenAI(
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        default_headers={
            "HTTP-Referer": "https://wind-reise-planer.local",
            "X-OpenRouter-Title": "Wind Reise Planer",
        },
    )
    return client, chosen_model, "openrouter"

  api_key = os.getenv("OPENAI_API_KEY")
  if not api_key:
    raise RuntimeError("OPENAI_API_KEY ist nicht gesetzt.")
  chosen_model = (
      (model or "").strip()
      or os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
  )
  client = OpenAI(api_key=api_key)
  return client, chosen_model, "openai"


def _clean_text(value: str) -> str:
  return value.lstrip(" -*•\n\t").strip()


def _extract_usage(response: Any) -> dict[str, int | None]:
  usage = getattr(response, "usage", None)
  if usage is None:
    return {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
    }

  raw_input = getattr(usage, "prompt_tokens", getattr(usage, "input_tokens", None))
  raw_output = getattr(
      usage, "completion_tokens", getattr(usage, "output_tokens", None)
  )
  raw_total = getattr(usage, "total_tokens", None)

  input_tokens = int(raw_input) if isinstance(raw_input, (int, float)) else None
  output_tokens = int(raw_output) if isinstance(raw_output, (int, float)) else None
  total_tokens = int(raw_total) if isinstance(raw_total, (int, float)) else None
  return {
      "input_tokens": input_tokens,
      "output_tokens": output_tokens,
      "total_tokens": total_tokens,
  }


def _log_usage_and_latency(
    response: Any,
    provider: str,
    model: str,
    prompt_version: str,
    temperature: float,
    latency_s: float,
) -> dict[str, int | None]:
  usage_counts = _extract_usage(response)
  if all(val is None for val in usage_counts.values()):
    msg = (
        f"[advisor] provider={provider} version={prompt_version}"
        f" model={model} temp={temperature} latency_s={latency_s:.2f}"
        " usage=unavailable"
    )
  else:
    msg = (
        f"[advisor] provider={provider} version={prompt_version} model={model}"
        f" temp={temperature} latency_s={latency_s:.2f}"
        f" input_tokens={usage_counts['input_tokens']}"
        f" output_tokens={usage_counts['output_tokens']}"
        f" total_tokens={usage_counts['total_tokens']}"
    )
  logger.info(msg)
  print(msg)
  return usage_counts


def _has_matching_wind_slots(planning_context: dict[str, Any]) -> bool:
  if not isinstance(planning_context, dict):
    return True

  top_candidate = planning_context.get("top_candidate")
  if isinstance(top_candidate, dict):
    count = top_candidate.get("matching_slots_count")
    if isinstance(count, (int, float)):
      return count > 0
    slots = top_candidate.get("matching_slots")
    if isinstance(slots, list):
      return len(slots) > 0

  evaluations = planning_context.get("evaluations")
  if isinstance(evaluations, list) and evaluations:
    return any(
        isinstance(ev, dict) and (ev.get("matching_slots_count") or 0) > 0
        for ev in evaluations
    )

  return True


def generate_trip_advice_with_metrics(
    planning_context: dict[str, Any],
    *,
    model: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    temperature: float = 0.2,
    max_output_tokens: int = 1500,
) -> tuple[TripAdviceOutput, dict[str, Any]]:
  _load_dotenv_if_present()

  system_prompt = SYSTEM_PROMPTS.get(prompt_version)
  if not system_prompt:
    raise ValueError(f"Unbekannte prompt_version: {prompt_version}")

  use_openrouter = _is_openrouter_enabled()
  client, resolved_model, provider = _resolve_client_and_model(
      model=model,
      use_openrouter=use_openrouter,
  )

  start_time = time.perf_counter()
  try:
    response = client.chat.completions.parse(
        model=resolved_model,
        temperature=temperature,
        max_tokens=max_output_tokens,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": str(planning_context)},
        ],
        response_format=TripAdviceOutput,
    )
  except LengthFinishReasonError:
    logger.warning(
        "[advisor] LengthFinishReasonError provider=%s model=%s version=%s",
        provider,
        resolved_model,
        prompt_version,
    )
    raise
  except (APIStatusError, APIConnectionError, OpenAIError) as exc:
    logger.error(
        "[advisor] Provider error provider=%s model=%s error=%s",
        provider,
        resolved_model,
        exc,
    )
    raise RuntimeError(f"Provider-Fehler bei {provider}: {exc}") from exc

  latency_s = round(time.perf_counter() - start_time, 3)

  usage_counts = _log_usage_and_latency(
      response=response,
      provider=provider,
      model=resolved_model,
      prompt_version=prompt_version,
      temperature=temperature,
      latency_s=latency_s,
  )

  choices = getattr(response, "choices", None)
  message = choices[0].message if choices else None
  parsed = getattr(message, "parsed", None)
  if parsed is None:
    raise RuntimeError("Modell hat kein strukturiertes Ergebnis geliefert.")

  if not _has_matching_wind_slots(planning_context):
    parsed.recommended_region = "keine"
    parsed.stay_overnight = False
    parsed.nights = 0
  else:
    top_candidate = (
        planning_context.get("top_candidate")
        if isinstance(planning_context, dict)
        else None
    )
    if isinstance(top_candidate, dict):
      consec_days = top_candidate.get("consecutive_wind_days")
      rec_nights = top_candidate.get("recommended_nights")
      if isinstance(consec_days, int) and consec_days < 2:
        parsed.stay_overnight = False
        parsed.nights = 0
      elif isinstance(rec_nights, int) and rec_nights >= 0:
        if rec_nights == 0:
          parsed.stay_overnight = False
          parsed.nights = 0
        else:
          parsed.nights = min(parsed.nights, rec_nights)

  parsed.summary = _clean_text(parsed.summary)
  parsed.alternative_program = _clean_text(parsed.alternative_program)
  if not parsed.alternative_program:
    parsed.alternative_program = (
        "Kurzer Ausflug ab Hamburg ans Wasser ohne Wingfoil und gemütlicher"
        " Kaffee im Bus."
    )
  metrics = {
      "provider": provider,
      "model_name": resolved_model,
      "latency_s": latency_s,
      "input_tokens": usage_counts["input_tokens"],
      "output_tokens": usage_counts["output_tokens"],
      "total_tokens": usage_counts["total_tokens"],
  }
  return parsed, metrics


def generate_trip_advice(
    planning_context: dict[str, Any],
    *,
    model: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    temperature: float = 0.2,
    max_output_tokens: int = 1500,
) -> TripAdviceOutput:
  parsed, _ = generate_trip_advice_with_metrics(
      planning_context,
      model=model,
      prompt_version=prompt_version,
      temperature=temperature,
      max_output_tokens=max_output_tokens,
  )
  return parsed


SPOT_SUGGESTION_SYSTEM_PROMPT = (
    "Du bist ein erfahrener Wingfoil- und Camper-Bus-Spot-Scout für Nord- und"
    " Ostsee (inklusive Dänemark, z. B. dänische Nordsee und dänische Südsee)"
    " mit Startpunkt Hamburg. Schlage passende neue Spots vor, die die"
    " bestehenden Spots sinnvoll ergänzen.\n\n"
    "Verbindliche Regeln:\n"
    "- Schlage ausschließlich reale, bekannte Wingfoil-, Kite- oder"
    " Windsurf-Spots vor (keine erfundenen Orte).\n"
    "- Keine Duplikate zu existing_spots oder exclude_names.\n"
    "- Gib eindeutige, gut geocodierbare Namen an (z. B. 'Pelzerhaken',"
    " 'Grüner Brink / Fehmarn', 'Rømø / Lakolk', 'Heiligenhafen',"
    " 'Suhrendorf / Rügen').\n"
    "- Verwende ausschließlich deutsche Windrichtungs-Abkürzungen"
    " (N, NO, O, SO, S, SW, W, NW – niemals E, NE, SE).\n"
    "- Halte alle gesetzten Filter strikt ein (region, max_drive_minutes,"
    " bus_overnight_only, no_ferry, preference).\n"
    "- Setze requires_ferry immer wahrheitsgemäß: true bei allen Inseln, die"
    " nur per Fähre oder Autozug erreichbar sind (z. B. Borkum, Norderney,"
    " Juist, Langeoog, Spiekeroog, Wangerooge, Amrum, Föhr, Pellworm, Sylt,"
    " Helgoland, Fanø, Bornholm, Samsø, Ærø, Hiddensee); false bei Festland"
    " sowie Inseln mit Brücke/Damm (z. B. Fehmarn, Rügen, Usedom, Rømø, Poel,"
    " Fischland-Darß). Wenn no_ferry=true, schlage NIEMALS Spots vor, für die"
    " eine Fähre oder ein Autozug nötig ist.\n"
    "- Für bus_overnight_ok gilt: Der Stellplatz muss NICHT direkt am Spot"
    " liegen – ein realer Wohnmobilstellplatz oder Campingplatz im Umkreis von"
    " bis zu ca. 20 Fahrminuten reicht für bus_overnight_ok=true völlig aus.\n"
    "- Gib in bus_overnight_info immer konkret und knapp auf Deutsch an, wie"
    " die Stellplatz-/Camping-Situation direkt am Spot oder im Umkreis von bis"
    " zu ca. 20 Fahrminuten aussieht, gerne mit grober Fahrzeit (z. B."
    " 'Wohnmobilstellplatz direkt am Spot' oder 'Stellplatz im Nachbarort,"
    " ca. 10 Min. entfernt').\n"
    "- Setze nearby_campsite_name auf den konkreten Namen eines realen,"
    " bekannten Wohnmobilstellplatzes oder Campingplatzes am Spot oder im"
    " Umkreis von bis zu ca. 20 Fahrminuten (z. B. 'Campingplatz Grüner"
    " Brink', 'Wohnmobilstellplatz Pelzerhaken', 'Wohnmobilhafen"
    " Heiligenhafen'), damit man ihn in einer Stellplatz-App suchen kann. Wenn"
    " du dir beim konkreten Namen nicht sicher bist oder im 20-Minuten-Umkreis"
    " keinen kennst, setze nearby_campsite_name auf null (niemals Namen"
    " erfinden!).\n"
    "- Wenn focus_gaps=true und underrepresented_dirs nicht leer ist,"
    " priorisiere Spots, die gezielt diese fehlenden oder schwach abgedeckten"
    " Windrichtungen abdecken.\n"
    "- Schätze estimated_drive_minutes_from_hh realistisch für PKW/Camper-Bus"
    " ab Hamburg.\n"
    "- spot_character: 2 bis 4 prägnante Stichworte mit ' · ' getrennt"
    " (z. B. 'Flachwasser · Stehrevier · Ostsee').\n"
    "- why_it_fits: 1 bis 2 knappe, konkrete deutsche Sätze ohne Floskeln,"
    " die direkt auf bisherige Spots, den Wunsch oder Windrichtungs-Lücken"
    " eingehen."
)


def generate_spot_suggestions_with_metrics(
    suggestion_context: dict[str, Any],
    *,
    model: str | None = None,
    temperature: float = 0.5,
    max_output_tokens: int = 1600,
) -> tuple[SpotSuggestionBatchOutput, dict[str, Any]]:
  _load_dotenv_if_present()

  use_openrouter = _is_openrouter_enabled()
  client, resolved_model, provider = _resolve_client_and_model(
      model=model,
      use_openrouter=use_openrouter,
  )

  start_time = time.perf_counter()
  try:
    response = client.chat.completions.parse(
        model=resolved_model,
        temperature=temperature,
        max_tokens=max_output_tokens,
        messages=[
            {"role": "system", "content": SPOT_SUGGESTION_SYSTEM_PROMPT},
            {"role": "user", "content": str(suggestion_context)},
        ],
        response_format=SpotSuggestionBatchOutput,
    )
  except LengthFinishReasonError:
    logger.warning(
        "[advisor] LengthFinishReasonError (spot-suggest) provider=%s model=%s",
        provider,
        resolved_model,
    )
    raise
  except (APIStatusError, APIConnectionError, OpenAIError) as exc:
    logger.error(
        "[advisor] Provider error (spot-suggest) provider=%s model=%s error=%s",
        provider,
        resolved_model,
        exc,
    )
    raise RuntimeError(f"Provider-Fehler bei {provider}: {exc}") from exc

  latency_s = round(time.perf_counter() - start_time, 3)

  usage_counts = _log_usage_and_latency(
      response=response,
      provider=provider,
      model=resolved_model,
      prompt_version="spot-suggest-v1",
      temperature=temperature,
      latency_s=latency_s,
  )

  choices = getattr(response, "choices", None)
  message = choices[0].message if choices else None
  parsed = getattr(message, "parsed", None)
  if parsed is None:
    raise RuntimeError("Modell hat keine strukturierten Spot-Vorschläge geliefert.")

  for item in parsed.suggestions:
    item.name = _clean_text(item.name)
    item.bus_overnight_info = _clean_text(item.bus_overnight_info)
    if item.nearby_campsite_name:
      item.nearby_campsite_name = _clean_text(item.nearby_campsite_name) or None
    item.spot_character = _clean_text(item.spot_character)
    item.why_it_fits = _clean_text(item.why_it_fits)

  metrics = {
      "provider": provider,
      "model_name": resolved_model,
      "latency_s": latency_s,
      "input_tokens": usage_counts["input_tokens"],
      "output_tokens": usage_counts["output_tokens"],
      "total_tokens": usage_counts["total_tokens"],
  }
  return parsed, metrics


OVERNIGHT_TIP_SYSTEM_PROMPT = (
    "Du bist ein präziser Camper-Bus-Guide für Nord- und Ostsee (inklusive"
    " Dänemark). Nenne für den übergebenen Wingfoil-Spot einen realen,"
    " bekannten Wohnmobilstellplatz oder Campingplatz direkt am Spot oder im"
    " Umkreis von bis zu 20 Fahrminuten.\n\n"
    "Regeln:\n"
    "- Keine erfundenen Namen! Wähle den bekanntesten realen"
    " Wohnmobilstellplatz oder Campingplatz im direkten Umfeld oder im"
    " Nachbarort.\n"
    "- Gib realistische estimated_distance_km und estimated_drive_minutes vom"
    " Spot zum Stellplatz an.\n"
    "- Formuliere overnight_spot_info knapp und konkret auf Deutsch (1 Satz,"
    " z. B. Art des Platzes, Lage und kurzer Hinweis für Camper-Busse)."
)


def generate_overnight_tip_with_metrics(
    spot_context: dict[str, Any],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    max_output_tokens: int = 500,
) -> tuple[OvernightTipLLMOutput, dict[str, Any]]:
  _load_dotenv_if_present()

  use_openrouter = _is_openrouter_enabled()
  client, resolved_model, provider = _resolve_client_and_model(
      model=model,
      use_openrouter=use_openrouter,
  )

  start_time = time.perf_counter()
  try:
    response = client.chat.completions.parse(
        model=resolved_model,
        temperature=temperature,
        max_tokens=max_output_tokens,
        messages=[
            {"role": "system", "content": OVERNIGHT_TIP_SYSTEM_PROMPT},
            {"role": "user", "content": str(spot_context)},
        ],
        response_format=OvernightTipLLMOutput,
    )
  except LengthFinishReasonError:
    logger.warning(
        "[advisor] LengthFinishReasonError (overnight-tip) provider=%s model=%s",
        provider,
        resolved_model,
    )
    raise
  except (APIStatusError, APIConnectionError, OpenAIError) as exc:
    logger.error(
        "[advisor] Provider error (overnight-tip) provider=%s model=%s error=%s",
        provider,
        resolved_model,
        exc,
    )
    raise RuntimeError(f"Provider-Fehler bei {provider}: {exc}") from exc

  latency_s = round(time.perf_counter() - start_time, 3)

  usage_counts = _log_usage_and_latency(
      response=response,
      provider=provider,
      model=resolved_model,
      prompt_version="overnight-tip-v1",
      temperature=temperature,
      latency_s=latency_s,
  )

  choices = getattr(response, "choices", None)
  message = choices[0].message if choices else None
  parsed = getattr(message, "parsed", None)
  if parsed is None:
    raise RuntimeError(
        "Modell hat keine strukturierte Übernachtungsempfehlung geliefert."
    )

  parsed.overnight_spot_name = _clean_text(parsed.overnight_spot_name)
  parsed.overnight_spot_info = _clean_text(parsed.overnight_spot_info)

  metrics = {
      "provider": provider,
      "model_name": resolved_model,
      "latency_s": latency_s,
      "input_tokens": usage_counts["input_tokens"],
      "output_tokens": usage_counts["output_tokens"],
      "total_tokens": usage_counts["total_tokens"],
  }
  return parsed, metrics