import sqlite3
import logging
import time
from typing import Dict, Any, List
from backend.config import DATABASE_PATH

logger = logging.getLogger(__name__)

class DatabaseManager:
    """
    SQLite Database Manager for persisting traffic records, signal events,
    simulation runs, and comparative performance metrics.
    """

    def __init__(self, db_path: str = DATABASE_PATH):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        """Creates table schemas if they do not exist."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Table 1: Real-time approach traffic records
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS traffic_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    approach TEXT,
                    vehicle_count INTEGER,
                    density REAL,
                    queue_length INTEGER,
                    waiting_time REAL,
                    traffic_score REAL,
                    signal_state TEXT
                )
                """)

                # Table 2: Signal transition events log
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS signal_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    previous_state TEXT,
                    new_state TEXT,
                    duration_sec REAL,
                    trigger_reason TEXT
                )
                """)

                # Table 3: Master simulation run history
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS simulation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    mode TEXT,
                    total_vehicles INTEGER,
                    avg_waiting_time REAL,
                    avg_queue_length REAL,
                    throughput REAL,
                    duration_sec REAL
                )
                """)

                # Table 4: Fixed vs AI Comparative Performance Metrics
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS performance_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    mode TEXT,
                    avg_delay_sec REAL,
                    throughput_vph REAL,
                    signal_switches INTEGER
                )
                """)

                conn.commit()
                logger.info(f"Database schema initialized successfully at {self.db_path}")

        except Exception as e:
            logger.error(f"Error initializing SQLite database: {e}")

    def log_traffic_metrics(self, lane_data: Dict[str, Any], signal_state: str):
        """Logs current traffic snapshot for all 4 approaches."""
        ts = time.time()
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                for app, data in lane_data.items():
                    cursor.execute("""
                    INSERT INTO traffic_records 
                    (timestamp, approach, vehicle_count, density, queue_length, waiting_time, traffic_score, signal_state)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        ts, app, data.get("vehicle_count", 0), data.get("vehicle_density", 0.0),
                        data.get("queue_length", 0), data.get("waiting_time", 0.0),
                        data.get("traffic_score", 0.0), signal_state
                    ))

                # Maintain maximum 1000 records to prevent memory/database bloat
                cursor.execute("""
                DELETE FROM traffic_records WHERE id NOT IN (
                    SELECT id FROM traffic_records ORDER BY id DESC LIMIT 1000
                )
                """)
                conn.commit()
        except Exception as e:
            logger.error(f"Error logging traffic metrics: {e}")

    def log_signal_event(self, prev_state: str, new_state: str, duration: float, reason: str = "Adaptive Score Threshold"):
        """Logs a signal phase transition event."""
        ts = time.time()
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                INSERT INTO signal_events (timestamp, previous_state, new_state, duration_sec, trigger_reason)
                VALUES (?, ?, ?, ?, ?)
                """, (ts, prev_state, new_state, duration, reason))
                conn.commit()
        except Exception as e:
            logger.error(f"Error logging signal event: {e}")

    def get_recent_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent traffic records for dashboard rendering."""
        try:
            with self._get_connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM traffic_records ORDER BY id DESC LIMIT ?", (limit,))
                rows = cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching history: {e}")
            return []
