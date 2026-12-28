import os
import socket

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:password@localhost:5433/social_db"
)
JWT_SECRET = os.getenv(
    "JWT_SECRET", "gizli-gelistirme-anahtari-en-az-32-karakter-2026"
)
JWT_ALGORITHM = "HS256"
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
EXCHANGE_NAME = "social_events"
INSTANCE_ID = socket.gethostname()