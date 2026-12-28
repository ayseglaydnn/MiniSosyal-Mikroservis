import os
import socket

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "notification_db")
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
EXCHANGE_NAME = "social_events"
QUEUE_NAME = "notification_events_queue"
JWT_SECRET = os.getenv(
    "JWT_SECRET", "gizli-gelistirme-anahtari-en-az-32-karakter-2026"
)
JWT_ALGORITHM = "HS256"
INSTANCE_ID = socket.gethostname()