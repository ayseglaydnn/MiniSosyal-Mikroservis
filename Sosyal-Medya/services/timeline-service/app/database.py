import time
import redis
from app.config import REDIS_HOST, REDIS_PORT

redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True,
    socket_connect_timeout=3,
    socket_timeout=3,
)


def timeline_key(user_id: int) -> str:
    return f"timeline:{user_id}"


def snapshot_key(post_id: str) -> str:
    return f"post_snapshot:{post_id}"


def init_redis_with_retry(max_retries: int = 15, delay: int = 2) -> None:
    for attempt in range(1, max_retries + 1):
        try:
            redis_client.ping()
            print("Timeline Redis bağlantısı başarılı.")
            return
        except Exception as exc:
            print(f"Redis bekleniyor ({attempt}/{max_retries}): {exc}")
            time.sleep(delay)
    raise RuntimeError("Redis bağlantısı kurulamadı.")