from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from fastapi import HTTPException
from pymongo import DESCENDING
from app.database import notifications_collection


def serialize_notification(doc: dict) -> dict:
    created_at = doc.get("created_at")
    return {
        "id": str(doc["_id"]),
        "user_id": doc["user_id"],
        "event_type": doc["event_type"],
        "actor_id": doc["actor_id"],
        "actor_username": doc["actor_username"],
        "message": doc["message"],
        "reference_id": doc.get("reference_id", ""),
        "is_read": doc.get("is_read", False),
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
    }


def create_notification_from_event(payload: dict) -> Optional[dict]:
    event_type = payload.get("event")
    now = datetime.now(timezone.utc)
    doc = None

    if event_type == "UserFollowed":
        actor = payload.get("follower_username", "Bir kullanıcı")
        doc = {
            "user_id": int(payload["following_id"]),
            "event_type": event_type,
            "actor_id": int(payload["follower_id"]),
            "actor_username": actor,
            "message": f"@{actor} seni takip etmeye başladı.",
            "reference_id": str(payload["follower_id"]),
            "is_read": False,
            "created_at": now,
        }
    elif event_type == "PostLiked":
        actor = payload.get("liked_by_username", "Bir kullanıcı")
        doc = {
            "user_id": int(payload["author_id"]),
            "event_type": event_type,
            "actor_id": int(payload["liked_by_id"]),
            "actor_username": actor,
            "message": f"@{actor} gönderini beğendi.",
            "reference_id": str(payload.get("post_id", "")),
            "is_read": False,
            "created_at": now,
        }
    elif event_type == "PostCommented":
        actor = payload.get("commenter_username", "Bir kullanıcı")
        preview = str(payload.get("text", ""))[:60]
        doc = {
            "user_id": int(payload["author_id"]),
            "event_type": event_type,
            "actor_id": int(payload["commenter_id"]),
            "actor_username": actor,
            "message": f"@{actor} gönderine yorum yaptı: \"{preview}\"",
            "reference_id": str(payload.get("post_id", "")),
            "is_read": False,
            "created_at": now,
        }

    if doc:
        notifications_collection.insert_one(doc)
        print(f"[Python Bildirim] user={doc['user_id']} -> {doc['message']}")
    return doc


def list_notifications(user_id: int, unread_only: bool, limit: int) -> dict:
    query = {"user_id": user_id}
    if unread_only:
        query["is_read"] = False

    cursor = (
        notifications_collection.find(query)
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    items = [serialize_notification(doc) for doc in cursor]
    unread_count = notifications_collection.count_documents(
        {"user_id": user_id, "is_read": False}
    )
    return {
        "user_id": user_id,
        "unread_count": unread_count,
        "count": len(items),
        "notifications": items,
    }


def mark_all_as_read(user_id: int) -> dict:
    result = notifications_collection.update_many(
        {"user_id": user_id, "is_read": False},
        {"$set": {"is_read": True}},
    )
    return {
        "message": "Tüm bildirimler okundu işaretlendi",
        "modified_count": result.modified_count,
    }


def mark_as_read(user_id: int, notification_id: str) -> dict:
    if not ObjectId.is_valid(notification_id):
        raise HTTPException(status_code=400, detail="Geçersiz bildirim ID formatı")

    result = notifications_collection.update_one(
        {"_id": ObjectId(notification_id), "user_id": user_id},
        {"$set": {"is_read": True}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Bildirim bulunamadı")

    return {"message": "Bildirim okundu işaretlendi", "notification_id": notification_id}