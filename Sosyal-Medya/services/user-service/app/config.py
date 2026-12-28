import os
import socket

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://postgres:password@localhost:5432/user_db"
)
JWT_SECRET = os.getenv(
    "JWT_SECRET", "gizli-gelistirme-anahtari-en-az-32-karakter-2026"
)
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24
INSTANCE_ID = socket.gethostname()