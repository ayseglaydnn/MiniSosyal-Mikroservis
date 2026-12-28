import os
import socket

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
EXCHANGE_NAME = "social_events"
QUEUE_NAME = "timeline_events_queue"

SOCIAL_SERVICE_URL = os.getenv("SOCIAL_SERVICE_URL", "http://social-graph-service:8000")
POST_SERVICE_URL = os.getenv("POST_SERVICE_URL", "http://post-service:8000")

JWT_SECRET = os.getenv(
    "JWT_SECRET", "gizli-gelistirme-anahtari-en-az-32-karakter-2026"
)
JWT_ALGORITHM = "HS256"

MAX_TIMELINE_LENGTH = 200
SNAPSHOT_TTL_SECONDS = 86400  # 24 saat
HTTP_TIMEOUT = 2.5
BREAKER_FAIL_MAX = 3
BREAKER_RESET_TIMEOUT = 15
INSTANCE_ID = socket.gethostname()