import os
import time
from pathlib import Path
from typing import Any

from openai import APIConnectionError, APIStatusError, LengthFinishReasonError, OpenAI, OpenAIError

from app.models import TripAdviceOutput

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
        " passende Windrichtung und Fahrzeit ab Hamburg realistisch. Wenn keine"
        " passenden Windslots vorliegen, setze recommended_region auf"
        ' "keine", stay_overnight auf false und nights auf 0 und liefere'
        " trotzdem ein konkretes, aktives alternative_program (nie leer).\n\n"
        "Beispiel 1 (Wind vorhanden, 1 Nacht, Ostsee):\n"
        "Eingabe: Region ostsee, bester Spot Altenteil auf Fehmarn (120 Min ab"
        " HH, 16 kn NW, Übernachtung möglich), max_nights=2.\n"
        "Ausgabe: recommended_region='ostsee', best_spot_name='Altenteil auf"
        " Fehmarn', stay_overnight=true, nights=1,\n"
        "summary='Nordwest mit 16 Knoten an Altenteil lohnt einen Trip mit"
        " einer Übernachtung im Bus.',\n"
        "alternative_program='Spaziergang an der Steilküste bei Altenteil"
        " und warmer Kaffee im Bus.'\n\n"
        "Beispiel 2 (Flaute, keine passenden Windslots):\n"
        "Eingabe: Region ostsee, bester Spot Pelzerhaken (90 Min ab HH, 6 kn"
        " O bei min_knots 14), max_nights=2.\n"
        "Ausgabe: recommended_region='keine', best_spot_name=null,"
        " stay_overnight=false, nights=0,\n"
        "summary='Zu wenig Wind für Wingfoil in der Region ostsee.',\n"
        "alternative_program='Tagesausflug ab Hamburg an die Ostsee mit"
        " Strandspaziergang und Fischbrötchen am Hafen.'"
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


def _log_usage_and_latency(
    response: Any,
    provider: str,
    model: str,
    prompt_version: str,
    temperature: float,
    latency_s: float,
) -> None:
  usage = getattr(response, "usage", None)
  if usage is None:
    print(
        f"[advisor] provider={provider} version={prompt_version}"
        f" model={model} temp={temperature} latency_s={latency_s:.2f}"
        " usage=unavailable"
    )
    return

  input_tokens = getattr(
      usage, "prompt_tokens", getattr(usage, "input_tokens", "n/a")
  )
  output_tokens = getattr(
      usage, "completion_tokens", getattr(usage, "output_tokens", "n/a")
  )
  total_tokens = getattr(usage, "total_tokens", "n/a")
  print(
      f"[advisor] provider={provider} version={prompt_version} model={model}"
      f" temp={temperature} latency_s={latency_s:.2f}"
      f" input_tokens={input_tokens} output_tokens={output_tokens}"
      f" total_tokens={total_tokens}"
  )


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


def generate_trip_advice(
    planning_context: dict[str, Any],
    *,
    model: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    temperature: float = 0.2,
    max_output_tokens: int = 1500,
) -> TripAdviceOutput:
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
  except LengthFinishReasonError as exc:
    raise RuntimeError(
        "Antwort durch Token-Limit abgebrochen - max_output_tokens erhöhen."
    ) from exc
  except (APIStatusError, APIConnectionError, OpenAIError) as exc:
    raise RuntimeError(f"Provider-Fehler bei {provider}: {exc}") from exc

  latency_s = time.perf_counter() - start_time

  _log_usage_and_latency(
      response=response,
      provider=provider,
      model=resolved_model,
      prompt_version=prompt_version,
      temperature=temperature,
      latency_s=latency_s,
  )

  message = response.choices[0].message if response.choices else None
  parsed = getattr(message, "parsed", None)
  if parsed is None:
    raise RuntimeError("Modell hat kein strukturiertes Ergebnis geliefert.")

  if not _has_matching_wind_slots(planning_context):
    parsed.recommended_region = "keine"
    parsed.stay_overnight = False
    parsed.nights = 0

  parsed.summary = _clean_text(parsed.summary)
  parsed.alternative_program = _clean_text(parsed.alternative_program)
  if not parsed.alternative_program:
    parsed.alternative_program = (
        "Kurzer Ausflug ab Hamburg ans Wasser ohne Wingfoil und gemütlicher"
        " Kaffee im Bus."
    )
  return parsed