import os
from sqlalchemy import create_engine

# Example: postgresql://username:password@localhost:5432/etrm_db
POSTGRES_URL = os.getenv(
    "POSTGRES_URL",
    "postgresql://etrm_user:etrm_pass@localhost:5432/etrm_db"
)

try:
    engine = create_engine(POSTGRES_URL)
except Exception as e:
    engine = None
    print(f"[DB Config] Could not connect to PostgreSQL: {e}")

# config/db_config.py
DB_CONFIG = {
    "database": "etrm_db",
    "user": "postgres",
    "password": "Skyanu3009@",
    "host": "localhost",
    "port": "5432"
}
