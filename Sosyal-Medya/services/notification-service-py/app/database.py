import time
from pymongo import DESCENDING, MongoClient
from app.config import MONGO_DB, MONGO_URL

mongo_client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=3000)
db = mongo_client[MONGO_DB]
notifications_collection = db["notifications"]


def init_mongo_with_retry(max_retries: int = 15, delay: int = 2) -> None:
    for attempt in range(1, max_retries + 1):
        try:
            mongo_client.admin.command("ping")
            notifications_collection.create_index(
                [("user_id", 1), ("created_at", DESCENDING)]
            )
            print("Notification MongoDB bağlantısı başarılı.")
            return
        except Exception as exc:
            print(f"Notification MongoDB bekleniyor ({attempt}/{max_retries}): {exc}")
            time.sleep(delay)
    raise RuntimeError("Notification MongoDB bağlantısı kurulamadı.")


def close_mongo() -> None:
    mongo_client.close()