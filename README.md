# Wind- und Bus-Reiseplaner

FastAPI-Backend zur Bewertung von Wingfoil- und Camper-Bus-Trips (1 bis 2 Nächte) ab Hamburg an Nord- und Ostsee. Das System kombiniert deterministische Filter- und Bewertungslogik mit strukturierter KI-Entscheidungshilfe über die OpenAI API.

## Funktionen

- **Spot-Verwaltung (`/spots`):** CRUD-Endpunkte für Küsten-Spots mit Region (`ostsee` oder `nordsee`), Anfahrtszeit ab Hamburg, bevorzugten Windrichtungen (inklusive `ALL`-Wildcard), Mindestwindstärke und Übernachtungseignung im Bus.
- **Wetterprognosen (`/forecasts`):** Speicherung und Abruf von Wind- und Temperaturdaten pro Spot.
- **Planungslogik (`app/services/planner.py`):** Deterministische Vorbewertung aller Spots anhand von Mindestwind, Windrichtung und Übernachtungsoption.
- **KI-Reiseempfehlung (`/recommendations`):** Erzeugt über OpenAI Structured Output (`TripAdviceOutput`) eine strukturierte Empfehlung inklusive Übernachtungsdauer, Begründung und Alternativprogramm bei Flaute und speichert das Ergebnis in SQLite.

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn
- **Datenvalidierung:** Pydantic
- **Datenbank:** SQLite
- **KI-Integration:** OpenAI Python SDK (`gpt-4o-mini` mit Structured Output)
- **Tests:** pytest, FastAPI TestClient

## Projektstruktur

```text
wind-reise-planer/
├── app/
│   ├── ai/
│   │   └── advisor.py        # OpenAI-Integration & Structured Output
│   ├── services/
│   │   └── planner.py        # Deterministische Spot- und Windbewertung
│   ├── db.py                 # SQLite-Verbindung & Tabellen-Setup
│   ├── main.py               # FastAPI-App & Lifespan-Initialisierung
│   ├── models.py             # Pydantic-Schemas
│   └── routes.py             # API-Endpunkte
├── tests/
│   └── test_api.py           # Automatisierte API- und Logik-Tests
├── .env.example              # Vorlage für Umgebungsvariablen
├── requirements.txt          # Python-Abhängigkeiten
└── README.md