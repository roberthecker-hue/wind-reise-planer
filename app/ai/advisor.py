from datetime import datetime, timezone
import json
import os
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from app.db import get_connection
from app.models import Recommendation, TripAdviceOutput
from app.services.planner import build_planning_context

load_dotenv()

PROMPT_VERSION = "w4-v2"
DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

SYSTEM_PROMPT = """
Du bist ein nüchterner, praxisnaher Berater für kurze Wingfoil- und Bus-Trips ab Hamburg
an Ostsee oder Nordsee (Fokus: 1 bis 2 Nächte im Camper-Bus).

Regeln:
- Bewerte die gelieferten Spot-Auswertungen und Wind-Slots sachlich und direkt.
- Wenn über alle ausgewerteten Spots kein einziger passender Wind-Slot vorliegt (matching_slots_count == 0),
  setze recommended_region zwingend auf "keine", stay_overnight auf false und nights auf 0.
- Empfehle eine Übernachtung im Bus (stay_overnight=True) nur, wenn bus_overnight_ok wahr ist
  und sich Fahrzeit sowie Windfenster lohnen.
- Schreibe summary und alternative_program als sauberen Fließtext ohne führende Sonderzeichen,
  Klammern, eckige Klammern (wie "]"), Anführungszeichen oder Markdown-Listen.
- Erfinde keine Wind- oder Spotdaten, die nicht im Kontext stehen.
""".strip()


def _clean_text(value: str) -> str:
  cleaned = value.strip()
  while cleaned and cleaned[0] in '"]\'*-•# \t\r\n':
    cleaned = cleaned[1:].lstrip()
  return cleaned


def _build_user_prompt(context: dict) -> str:
  payload = json.dumps(context, ensure_ascii=False, indent=2)
  return (
      "Analysiere diese Auswertung für einen 1-2-Nächte-Bus-Trip ab Hamburg"
      f" und triff eine klare Entscheidung:\n\n{payload}"
  )


def generate_and_save_recommendation(
    region: Optional[str] = None,
    max_nights: int = 2,
    model_name: str = DEFAULT_MODEL,
) -> Recommendation:
  api_key = os.getenv("OPENAI_API_KEY")
  if not api_key:
    raise RuntimeError("OPENAI_API_KEY fehlt in der Umgebung oder in .env")

  context = build_planning_context(region=region, max_nights=max_nights)
  client = OpenAI(api_key=api_key)

  try:
    response = client.responses.parse(
        model=model_name,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(context)},
        ],
        text_format=TripAdviceOutput,
    )
  except OpenAIError as exc:
    raise RuntimeError(f"OpenAI-Anfrage fehlgeschlagen: {exc}") from exc

  parsed: Optional[TripAdviceOutput] = response.output_parsed
  if parsed is None:
    raise RuntimeError("OpenAI hat keine strukturierte Ausgabe geliefert")

  total_matching_slots = sum(
      item.get("matching_slots_count", 0) for item in context.get("evaluations", [])
  )
  recommended_region = parsed.recommended_region
  stay_overnight = parsed.stay_overnight
  nights = parsed.nights

  if total_matching_slots == 0:
    recommended_region = "keine"
    stay_overnight = False
    nights = 0

  summary = _clean_text(parsed.summary)
  alternative_program = _clean_text(parsed.alternative_program)

  top_candidate = context.get("top_candidate")
  matched_spot_id: Optional[int] = None
  if parsed.best_spot_name and context.get("evaluations"):
    for item in context["evaluations"]:
      if (
          item["spot_name"].strip().lower()
          == parsed.best_spot_name.strip().lower()
      ):
        matched_spot_id = item["spot_id"]
        break
  if matched_spot_id is None and top_candidate:
    matched_spot_id = top_candidate["spot_id"]

  created_at = datetime.now(timezone.utc).isoformat()

  with get_connection() as conn:
    cursor = conn.execute(
        """
            INSERT INTO recommendations (
                spot_id,
                created_at,
                recommended_region,
                stay_overnight,
                nights,
                summary,
                alternative_program,
                model_name,
                prompt_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        (
            matched_spot_id,
            created_at,
            recommended_region,
            int(stay_overnight),
            nights,
            summary,
            alternative_program,
            model_name,
            PROMPT_VERSION,
        ),
    )
    conn.commit()
    rec_id = cursor.lastrowid
    row = conn.execute(
        "SELECT * FROM recommendations WHERE id = ?", (rec_id,)
    ).fetchone()

  return Recommendation(
      id=row["id"],
      spot_id=row["spot_id"],
      created_at=row["created_at"],
      recommended_region=row["recommended_region"],
      stay_overnight=bool(row["stay_overnight"]),
      nights=row["nights"],
      summary=row["summary"],
      alternative_program=row["alternative_program"],
      model_name=row["model_name"],
      prompt_version=row["prompt_version"],
  )