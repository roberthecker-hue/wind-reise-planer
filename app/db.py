import os
from pathlib import Path
import sqlite3

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "windplaner.db"


def get_db_path() -> Path:
  database_url = os.getenv("DATABASE_URL", "").strip()
  if not database_url:
    return DEFAULT_DB_PATH
  if database_url.startswith("sqlite:///"):
    raw_path = database_url.removeprefix("sqlite:///")
    return Path(raw_path)
  raise ValueError(f"Nicht unterstützte DATABASE_URL: {database_url}")


def get_connection() -> sqlite3.Connection:
  db_path = get_db_path()
  db_path.parent.mkdir(parents=True, exist_ok=True)
  conn = sqlite3.connect(db_path)
  conn.row_factory = sqlite3.Row
  conn.execute("PRAGMA foreign_keys = ON;")
  return conn


def _ensure_recommendation_columns(conn: sqlite3.Connection) -> None:
  existing_cols = {
      row["name"] for row in conn.execute("PRAGMA table_info(recommendations);")
  }
  if "temperature" not in existing_cols:
    conn.execute(
        "ALTER TABLE recommendations ADD COLUMN temperature REAL NOT NULL DEFAULT"
        " 0.2;"
    )
  if "max_output_tokens" not in existing_cols:
    conn.execute(
        "ALTER TABLE recommendations ADD COLUMN max_output_tokens INTEGER NOT"
        " NULL DEFAULT 350;"
    )


def init_db() -> None:
  with get_connection() as conn:
    conn.execute("""
            CREATE TABLE IF NOT EXISTS spots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                region TEXT NOT NULL CHECK (region IN ('ostsee', 'nordsee')),
                drive_minutes_from_hh INTEGER NOT NULL,
                best_wind_dirs TEXT NOT NULL,
                min_knots REAL NOT NULL,
                bus_overnight_ok INTEGER NOT NULL DEFAULT 1
            );
            """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS forecasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spot_id INTEGER NOT NULL,
                forecast_at TEXT NOT NULL,
                wind_knots REAL NOT NULL,
                gust_knots REAL,
                wind_dir TEXT NOT NULL,
                temp_c REAL,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE CASCADE
            );
            """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spot_id INTEGER,
                created_at TEXT NOT NULL,
                recommended_region TEXT NOT NULL CHECK (recommended_region IN ('ostsee', 'nordsee', 'keine')),
                stay_overnight INTEGER NOT NULL,
                nights INTEGER NOT NULL,
                summary TEXT NOT NULL,
                alternative_program TEXT NOT NULL,
                model_name TEXT NOT NULL,
                prompt_version TEXT NOT NULL,
                temperature REAL NOT NULL DEFAULT 0.2,
                max_output_tokens INTEGER NOT NULL DEFAULT 350,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE SET NULL
            );
            """)
    _ensure_recommendation_columns(conn)
    conn.commit()