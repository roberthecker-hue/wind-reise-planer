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
    path = Path(raw_path)
    if not path.is_absolute():
      return (DEFAULT_DB_PATH.parent / path).resolve()
    return path
  raise ValueError(f"Nicht unterstützte DATABASE_URL: {database_url}")


def get_connection() -> sqlite3.Connection:
  db_path = get_db_path()
  db_path.parent.mkdir(parents=True, exist_ok=True)
  conn = sqlite3.connect(db_path)
  conn.row_factory = sqlite3.Row
  conn.execute("PRAGMA foreign_keys = ON;")
  return conn


def _ensure_spot_columns(conn: sqlite3.Connection) -> None:
  existing_cols = {
      row["name"] for row in conn.execute("PRAGMA table_info(spots);")
  }
  if "alert_status" not in existing_cols:
    conn.execute(
        "ALTER TABLE spots ADD COLUMN alert_status TEXT NOT NULL DEFAULT"
        " 'active';"
    )
  if "has_swell" not in existing_cols:
    conn.execute(
        "ALTER TABLE spots ADD COLUMN has_swell INTEGER NOT NULL DEFAULT 0;"
    )
  if "live_station_name" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN live_station_name TEXT;")
  if "live_station_distance_km" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN live_station_distance_km REAL;")
  if "latitude" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN latitude REAL;")
  if "longitude" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN longitude REAL;")
  if "overnight_spot_name" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_spot_name TEXT;")
  if "overnight_spot_info" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_spot_info TEXT;")
  if "overnight_spot_lat" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_spot_lat REAL;")
  if "overnight_spot_lon" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_spot_lon REAL;")
  if "overnight_distance_km" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_distance_km REAL;")
  if "overnight_drive_minutes" not in existing_cols:
    conn.execute("ALTER TABLE spots ADD COLUMN overnight_drive_minutes INTEGER;")


def _ensure_forecast_columns(conn: sqlite3.Connection) -> None:
  existing_cols = {
      row["name"] for row in conn.execute("PRAGMA table_info(forecasts);")
  }
  if "wave_height_m" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN wave_height_m REAL;")
  if "wave_period_s" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN wave_period_s REAL;")
  if "wave_dir" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN wave_dir TEXT;")
  if "weather_code" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN weather_code INTEGER;")
  if "temp_min_c" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN temp_min_c REAL;")
  if "temp_max_c" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN temp_max_c REAL;")
  if "sunrise" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN sunrise TEXT;")
  if "sunset" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN sunset TEXT;")
  if "water_temp_c" not in existing_cols:
    conn.execute("ALTER TABLE forecasts ADD COLUMN water_temp_c REAL;")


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
  if "latency_s" not in existing_cols:
    conn.execute("ALTER TABLE recommendations ADD COLUMN latency_s REAL;")
  if "input_tokens" not in existing_cols:
    conn.execute("ALTER TABLE recommendations ADD COLUMN input_tokens INTEGER;")
  if "output_tokens" not in existing_cols:
    conn.execute("ALTER TABLE recommendations ADD COLUMN output_tokens INTEGER;")
  if "total_tokens" not in existing_cols:
    conn.execute("ALTER TABLE recommendations ADD COLUMN total_tokens INTEGER;")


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
                bus_overnight_ok INTEGER NOT NULL DEFAULT 1,
                alert_status TEXT NOT NULL DEFAULT 'active',
                has_swell INTEGER NOT NULL DEFAULT 0,
                live_station_name TEXT,
                live_station_distance_km REAL,
                latitude REAL,
                longitude REAL,
                overnight_spot_name TEXT,
                overnight_spot_info TEXT,
                overnight_spot_lat REAL,
                overnight_spot_lon REAL,
                overnight_distance_km REAL,
                overnight_drive_minutes INTEGER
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
                wave_height_m REAL,
                wave_period_s REAL,
                wave_dir TEXT,
                weather_code INTEGER,
                temp_min_c REAL,
                temp_max_c REAL,
                sunrise TEXT,
                sunset TEXT,
                water_temp_c REAL,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE CASCADE
            );
            """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS live_wind_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spot_id INTEGER NOT NULL,
                measured_at TEXT NOT NULL,
                wind_knots REAL,
                gust_knots REAL,
                live_knots REAL,
                wind_dir TEXT,
                temp_c REAL,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE CASCADE
            );
            """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS traffic_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region TEXT NOT NULL CHECK (region IN ('ostsee', 'nordsee')),
                road_id TEXT NOT NULL,
                category TEXT NOT NULL CHECK (category IN ('warning', 'closure')),
                external_id TEXT,
                title TEXT NOT NULL,
                subtitle TEXT,
                description TEXT,
                is_blocked INTEGER NOT NULL DEFAULT 0,
                fetched_at TEXT NOT NULL
            );
            """)
    conn.execute("""
            CREATE TABLE IF NOT EXISTS traffic_sync_meta (
                region TEXT PRIMARY KEY CHECK (region IN ('ostsee', 'nordsee')),
                fetched_at TEXT NOT NULL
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
                latency_s REAL,
                input_tokens INTEGER,
                output_tokens INTEGER,
                total_tokens INTEGER,
                FOREIGN KEY (spot_id) REFERENCES spots (id) ON DELETE SET NULL
            );
            """)
    _ensure_spot_columns(conn)
    _ensure_forecast_columns(conn)
    _ensure_recommendation_columns(conn)
    conn.commit()