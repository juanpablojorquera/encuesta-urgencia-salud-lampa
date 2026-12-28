import os
import sqlite3
from pathlib import Path
from auth import hash_password

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.environ.get("SQLITE_PATH", DATA_DIR / "encuesta_urgencia.db"))

INITIAL_CENTERS = [
    ("SAPU Lampa", "sapu-lampa", 1),
    ("SUR Batuco", "sur-batuco", 1),
    ("SUR JUAN PABLO II", "sur-juan-pablo-ii", 1),
]


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS centers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        slug TEXT NOT NULL UNIQUE,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('general_admin', 'center_user')),
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS user_centers (
        user_id INTEGER NOT NULL,
        center_id INTEGER NOT NULL,
        PRIMARY KEY (user_id, center_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (center_id) REFERENCES centers(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS responses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        center_id INTEGER NOT NULL,
        created_at_chile TEXT NOT NULL,
        date_chile TEXT NOT NULL,
        day_of_week INTEGER NOT NULL,
        hour_of_day INTEGER NOT NULL,
        q17_satisfaccion INTEGER NOT NULL DEFAULT 0,
        q18_abierta TEXT DEFAULT '',
        answers_json TEXT NOT NULL,
        FOREIGN KEY (center_id) REFERENCES centers(id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_responses_center_date ON responses(center_id, date_chile);
    CREATE INDEX IF NOT EXISTS idx_responses_day_hour ON responses(day_of_week, hour_of_day);
    """)

    for name, slug, active in INITIAL_CENTERS:
        cur.execute(
            "INSERT OR IGNORE INTO centers (name, slug, active) VALUES (?, ?, ?)",
            (name, slug, active),
        )

    admin_email = os.environ.get("ADMIN_EMAIL", "admin@saludlampa.cl").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "UrgenciaLampa2026!")
    admin_name = os.environ.get("ADMIN_NAME", "Administrador General")

    existing = cur.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
    if not existing:
        cur.execute(
            "INSERT INTO users (name, email, password_hash, role, active) VALUES (?, ?, ?, 'general_admin', 1)",
            (admin_name, admin_email, hash_password(admin_password)),
        )

    conn.commit()
    conn.close()
