import os
import json
import sqlite3
from urllib.parse import urlparse, urlencode, parse_qs, urlunparse
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

# ============================================================
# DATABASE MODE DETECTION
# Priority order (Vercel-safe, IPv4 pooler first):
#   1. POSTGRES_URL        → Vercel Supabase pooler (IPv4, port 6543)
#   2. POSTGRES_PRISMA_URL → Session pooler fallback
#   3. DATABASE_URL        → Custom URL (last resort)
# Local dev: falls back to SQLite
# ============================================================

# psycopg2-supported connection URI parameters only
_VALID_PG_PARAMS = {
    'host','port','dbname','user','password','sslmode','sslcert','sslkey',
    'sslrootcert','connect_timeout','application_name','options'
}

def _clean_url(val):
    """Strip whitespace, newlines, and unsupported query params from a Postgres URL."""
    if not val:
        return None
    val = val.strip()
    try:
        parsed = urlparse(val)
        # Keep only psycopg2-compatible query parameters
        qs = parse_qs(parsed.query, keep_blank_values=True)
        filtered = {k: v for k, v in qs.items() if k in _VALID_PG_PARAMS}
        clean = parsed._replace(query=urlencode(filtered, doseq=True))
        return urlunparse(clean)
    except Exception:
        return val

DATABASE_URL = (
    _clean_url(os.environ.get('POSTGRES_URL')) or
    _clean_url(os.environ.get('POSTGRES_PRISMA_URL')) or
    _clean_url(os.environ.get('DATABASE_URL'))
)
IS_POSTGRES  = bool(DATABASE_URL)
IS_VERCEL    = os.environ.get('VERCEL') == '1'

# SQLite fallback path (local dev only)
if IS_VERCEL and not IS_POSTGRES:
    DB_PATH = '/tmp/lifelink.db'
else:
    DB_PATH = os.path.join(os.path.dirname(__file__), 'lifelink.db')

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), 'schema.sql')



# ============================================================
# UNIFIED CONNECTION WRAPPER
# Returns a connection that behaves like sqlite3 for app.py
# ============================================================

class PgCursor:
    """Wraps psycopg2 RealDictCursor to behave like sqlite3.Row cursor."""
    def __init__(self, cursor):
        self._cur = cursor
        self._lastrowid = None

    def execute(self, sql, params=None):
        pg_sql = _to_pg(sql)
        # For INSERT statements, append RETURNING id to capture last inserted ID
        sql_upper = pg_sql.strip().upper()
        if sql_upper.startswith('INSERT') and 'RETURNING' not in sql_upper:
            pg_sql = pg_sql.rstrip().rstrip(';') + ' RETURNING id'
            self._cur.execute(pg_sql, params or ())
            row = self._cur.fetchone()
            self._lastrowid = row['id'] if row else None
        else:
            self._cur.execute(pg_sql, params or ())
        return self

    def executemany(self, sql, seq):
        pg_sql = _to_pg(sql)
        for params in seq:
            self._cur.execute(pg_sql, params)

    def fetchone(self):
        row = self._cur.fetchone()
        if row is None:
            return None
        return _DictRow(dict(row))

    def fetchall(self):
        rows = self._cur.fetchall()
        return [_DictRow(dict(r)) for r in rows]

    @property
    def lastrowid(self):
        return self._lastrowid

    def close(self):
        self._cur.close()


class _DictRow(dict):
    """Dict that also supports integer index access (like sqlite3.Row)."""
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _to_pg(sql):
    """Convert SQLite-style ? placeholders to PostgreSQL %s."""
    return sql.replace('?', '%s')


class PgConnection:
    """Wraps psycopg2 connection to match sqlite3 interface used in app.py."""
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        import psycopg2.extras
        return PgCursor(self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    # Support `with` statement
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.rollback()
        else:
            self.commit()
        self.close()


# ============================================================
# PUBLIC API
# ============================================================

_SCHEMA_VERIFIED = False

def _ensure_admin_account(conn):
    """Ensure the default admin account (lifelink@gmail.com) exists with the configured credentials."""
    cursor = conn.cursor()
    admin_pwd = generate_password_hash("001122")
    cursor.execute("SELECT id, role FROM users WHERE email = ?", ('lifelink@gmail.com',))
    existing = cursor.fetchone()
    if not existing:
        cursor.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)",
            ('lifelink@gmail.com', admin_pwd, 'admin')
        )
    else:
        cursor.execute(
            "UPDATE users SET password_hash = ?, role = 'admin' WHERE email = ?",
            (admin_pwd, 'lifelink@gmail.com')
        )
    conn.commit()

def _ensure_sqlite_migrations(conn):
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(donation_history)")
    dh_cols = {row[1] for row in cursor.fetchall()}
    if 'hospital_name' not in dh_cols:
        cursor.execute("ALTER TABLE donation_history ADD COLUMN hospital_name VARCHAR(255)")
        conn.commit()
    _ensure_admin_account(conn)

def get_db_connection():
    """Return a unified DB connection (PostgreSQL or SQLite)."""
    global _SCHEMA_VERIFIED
    if IS_POSTGRES:
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        pg_conn = PgConnection(conn)
        if not _SCHEMA_VERIFIED:
            try:
                cur = conn.cursor()
                cur.execute("ALTER TABLE donation_history ADD COLUMN IF NOT EXISTS hospital_name VARCHAR(255)")
                conn.commit()
                cur.close()
                _ensure_admin_account(pg_conn)
                _SCHEMA_VERIFIED = True
            except Exception:
                conn.rollback()
        return pg_conn
    else:
        if not os.path.exists(DB_PATH):
            init_db()
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        if not _SCHEMA_VERIFIED:
            _ensure_sqlite_migrations(conn)
            _SCHEMA_VERIFIED = True
        return conn


def init_db():
    """Create all tables and seed initial data if the DB is empty."""
    print("Initializing LifeLink database...")

    if IS_POSTGRES:
        _init_postgres()
    else:
        _init_sqlite()


# ============================================================
# SQLITE INIT
# ============================================================

def _init_sqlite():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    with open(SCHEMA_PATH, 'r') as f:
        cursor.executescript(f.read())
    cursor.execute("PRAGMA table_info(donation_history)")
    dh_cols = {row[1] for row in cursor.fetchall()}
    if 'hospital_name' not in dh_cols:
        cursor.execute("ALTER TABLE donation_history ADD COLUMN hospital_name VARCHAR(255)")
    conn.commit()
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        print("Seeding SQLite...")
        seed_data(conn)
    else:
        print("SQLite already seeded.")
    conn.close()


# ============================================================
# POSTGRES INIT
# ============================================================

PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donors (
    id SERIAL PRIMARY KEY,
    user_id INTEGER UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    phone VARCHAR(50) NOT NULL,
    blood_group VARCHAR(5) NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    last_donation_date DATE,
    total_donations INTEGER DEFAULT 0,
    response_speed_history INTEGER DEFAULT 300,
    is_available BOOLEAN DEFAULT TRUE,
    ai_donor_score REAL DEFAULT 70.0,
    badges TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS patients (
    id SERIAL PRIMARY KEY,
    user_id INTEGER UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    phone VARCHAR(50) NOT NULL,
    medical_condition VARCHAR(255),
    hospital_name VARCHAR(255),
    latitude REAL,
    longitude REAL
);

CREATE TABLE IF NOT EXISTS blood_requests (
    id SERIAL PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blood_group VARCHAR(5) NOT NULL,
    units_needed INTEGER NOT NULL DEFAULT 1,
    hospital_name VARCHAR(255) NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    priority VARCHAR(50) DEFAULT 'Medium',
    status VARCHAR(50) DEFAULT 'Pending',
    details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donation_history (
    id SERIAL PRIMARY KEY,
    donor_id INTEGER NOT NULL REFERENCES donors(id) ON DELETE CASCADE,
    request_id INTEGER REFERENCES blood_requests(id) ON DELETE SET NULL,
    units INTEGER DEFAULT 1,
    donation_date DATE DEFAULT CURRENT_DATE,
    status VARCHAR(50) DEFAULT 'Completed',
    certificate_code VARCHAR(100) UNIQUE,
    hospital_name VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS notifications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    is_read BOOLEAN DEFAULT FALSE,
    type VARCHAR(50) DEFAULT 'info',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_predictions_log (
    id SERIAL PRIMARY KEY,
    model_type VARCHAR(100) NOT NULL,
    input_parameters TEXT NOT NULL,
    prediction_result TEXT NOT NULL,
    confidence_score REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hospitals_and_banks (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    type VARCHAR(50) NOT NULL,
    phone VARCHAR(50) NOT NULL,
    address VARCHAR(255) NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS password_resets (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    otp VARCHAR(6) NOT NULL,
    expires_at TIMESTAMP NOT NULL
);
"""

def _init_postgres():
    import psycopg2
    conn = psycopg2.connect(DATABASE_URL)
    cursor = conn.cursor()
    cursor.execute(PG_SCHEMA)
    cursor.execute("ALTER TABLE donation_history ADD COLUMN IF NOT EXISTS hospital_name VARCHAR(255)")
    conn.commit()

    # Check if already seeded
    cursor.execute("SELECT COUNT(*) FROM users")
    users_count = cursor.fetchone()[0]
    conn.close()

    if users_count == 0:
        print("Seeding PostgreSQL...")
        pg_conn = PgConnection(psycopg2.connect(DATABASE_URL))
        seed_data(pg_conn)
        pg_conn.close()
    else:
        print("PostgreSQL already seeded.")


# ============================================================
# SEED DATA (shared for both SQLite and PostgreSQL)
# ============================================================

def seed_data(conn):
    """Seed only the default admin account. Donor and patient portals start clean without demo data."""
    _ensure_admin_account(conn)
    print("Database initialization completed (clean donor & patient portals)!")


DEMO_SEED_EMAILS = [
    'john.doe@gmail.com',
    'jane.smith@yahoo.com',
    'alice.johnson@outlook.com',
    'bob.brown@gmail.com',
    'charlie.green@gmail.com',
    'david.miller@gmail.com',
    'emily.davis@gmail.com',
    'sarah.connor@gmail.com',
    'bruce.wayne@waynecorp.com',
    'clark.kent@dailyplanet.com',
]

DEMO_HOSPITAL_NAMES = [
    'Bangalore Blood Bank',
    'Red Cross Blood Depot',
    'Mallya Hospital & Trauma Center',
    "St. John's Medical College & Hospital",
    'Fortis Hospital',
    'Narayana Health Blood Bank',
    'Columbia Asia Blood Bank',
]


def cleanup_seeded_demo_data():
    """Remove legacy seeded demo donors, patients, requests, history, notifications, and hospitals."""
    conn = get_db_connection()
    cursor = conn.cursor()
    removed_users = 0
    try:
        for email in DEMO_SEED_EMAILS:
            cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
            row = cursor.fetchone()
            if row:
                uid = row['id']
                cursor.execute("DELETE FROM notifications WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM blood_requests WHERE patient_id = ?", (uid,))
                cursor.execute("SELECT id FROM donors WHERE user_id = ?", (uid,))
                drow = cursor.fetchone()
                if drow:
                    cursor.execute("DELETE FROM donation_history WHERE donor_id = ?", (drow['id'],))
                    cursor.execute("DELETE FROM donors WHERE id = ?", (drow['id'],))
                cursor.execute("DELETE FROM patients WHERE user_id = ?", (uid,))
                cursor.execute("DELETE FROM users WHERE id = ?", (uid,))
                removed_users += 1

        for hname in DEMO_HOSPITAL_NAMES:
            cursor.execute("DELETE FROM hospitals_and_banks WHERE name = ?", (hname,))

        cursor.execute(
            "DELETE FROM notifications WHERE title = 'Critical Alert Broadcast' AND message LIKE 'Urgent O- emergency broadcast%'"
        )
        conn.commit()
        return removed_users
    finally:
        conn.close()


if __name__ == '__main__':
    init_db()
