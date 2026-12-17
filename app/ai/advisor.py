import os
from pathlib import Path
from typing import Any

from openai import OpenAI

from app.models import TripAdviceOutput

DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
DEFAULT_PROMPT_VERSION = "w5-v2"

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


def _clean_text(value: str) -> str:
  return value.lstrip(" -*•\n\t").strip()


def _log_token_usage(
    response: Any,
    model: str,
    prompt_version: str,
    temperature: float,
) -> None:
  usage = getattr(response, "usage", None)
  if usage is None:
    print(
        f"[advisor] version={prompt_version} model={model}"
        f" temp={temperature} usage=unavailable"
    )
    return

  input_tokens = getattr(
      usage, "input_tokens", getattr(usage, "prompt_tokens", "n/a")
  )
  output_tokens = getattr(
      usage, "output_tokens", getattr(usage, "completion_tokens", "n/a")
  )
  total_tokens = getattr(usage, "total_tokens", "n/a")
  print(
      f"[advisor] version={prompt_version} model={model} temp={temperature}"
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
    model: str = DEFAULT_MODEL,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    temperature: float = 0.2,
    max_output_tokens: int = 350,
) -> TripAdviceOutput:
  _load_dotenv_if_present()
  api_key = os.getenv("OPENAI_API_KEY")
  if not api_key:
    raise RuntimeError("OPENAI_API_KEY ist nicht gesetzt.")

  system_prompt = SYSTEM_PROMPTS.get(prompt_version)
  if not system_prompt:
    raise ValueError(f"Unbekannte prompt_version: {prompt_version}")

  client = OpenAI(api_key=api_key)
  response = client.responses.parse(
      model=model,
      temperature=temperature,
      max_output_tokens=max_output_tokens,
      input=[
          {"role": "system", "content": system_prompt},
          {"role": "user", "content": str(planning_context)},
      ],
      text_format=TripAdviceOutput,
  )

  _log_token_usage(
      response=response,
      model=model,
      prompt_version=prompt_version,
      temperature=temperature,
  )

  parsed = response.output_parsed
  if parsed is None:
    raise RuntimeError("OpenAI hat kein strukturiertes Ergebnis geliefert.")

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