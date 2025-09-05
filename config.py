import os

# You can also load these from environment variables for security
DB_USER = os.getenv("DB_USER", "etrm_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "Skyanu3009@")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "postgres")

DATABASE_URL = f"postgresql+psycopg2://etrm_user:Skyanu3009@@localhost:5432/etrm_db"


