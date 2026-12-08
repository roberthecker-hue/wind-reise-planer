import os
import sqlite3
from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_PATH = "./windplaner.db"


def get_db_path() -> str:
  raw_url = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")
  if raw_url.startswith("sqlite:///"):
    return raw_url.removeprefix("sqlite:///")
  return raw_url


def get_connection() -> sqlite3.Connection:
  db_path = get_db_path()
  parent_dir = os.path.dirname(db_path)
  if parent_dir:
    os.makedirs(parent_dir, exist_ok=True)

  conn = sqlite3.connect(db_path)
  conn.row_factory = sqlite3.Row
  conn.execute("PRAGMA foreign_keys = ON;")
  return conn


def init_db() -> None:
  with get_connection() as conn:
    conn.execute("""
            CREATE TABLE IF NOT EXISTS spots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                region TEXT NOT NULL,
                drive_minutes_from_hh INTEGER NOT NULL,
                best_wind_dirs TEXT NOT NULL,
                min_knots REAL NOT NULL,
                bus_overnight_ok BOOLEAN NOT NULL
            )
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
            )
            """)

    conn.execute("""
            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spot_id INTEGER,
                created_at TEXT NOT NULL,
                recommended_region TEXT NOT NULL,
                stay_overnight BOOLEAN NOT NULL,
                nights INTEGER NOT NULL,
                summary TEXT NOT NULL,
                alternative_program TEXT,
                model_name TEXT,
                prompt_version TEXT,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE SET NULL
            )
            """)

    conn.commit()


if __name__ == "__main__":
  init_db()
  print(f"Datenbank initialisiert unter: {get_db_path()}")