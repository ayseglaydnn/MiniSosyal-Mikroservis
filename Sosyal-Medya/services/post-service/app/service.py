from datetime import datetime, timezone
from typing import List, Optional
from bson import ObjectId
from fastapi import HTTPException
from pymongo import DESCENDING
from app.database import posts_collection
from app.messaging import publish_event


def parse_object_id(post_id: str) -> ObjectId:
    if not ObjectId.is_valid(post_id):
        raise HTTPException(status_code=400, detail="Geçersiz post ID formatı")
    return ObjectId(post_id)


def serialize_post(doc: dict) -> dict:
    created_at = doc.get("created_at")
    return {
        "id": str(doc["_id"]),
        "author_id": doc["author_id"],
        "author_username": doc["author_username"],
        "content": doc["content"],
        "likes": doc.get("likes", []),
        "likes_count": len(doc.get("likes", [])),
        "comments": doc.get("comments", []),
        "comments_count": len(doc.get("comments", [])),
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
    }


def create_post(
    current_user: dict, content: str, correlation_id: Optional[str] = None
) -> dict:
    now = datetime.now(timezone.utc)
    doc = {
        "author_id": current_user["user_id"],
        "author_username": current_user["username"],
        "content": content.strip(),
        "likes": [],
        "comments": [],
        "created_at": now,
    }
    result = posts_collection.insert_one(doc)
    doc["_id"] = result.inserted_id
    serialized = serialize_post(doc)

    publish_event(
        routing_key="post.created",
        payload={
            "event": "PostCreated",
            "post_id": serialized["id"],
            "author_id": serialized["author_id"],
            "author_username": serialized["author_username"],
            "content": serialized["content"],
            "created_at": serialized["created_at"],
        },
        correlation_id=correlation_id,
    )
    return serialized


def list_recent_posts(skip: int, limit: int) -> List[dict]:
    cursor = posts_collection.find().sort("created_at", DESCENDING).skip(skip).limit(limit)
    return [serialize_post(doc) for doc in cursor]


def get_posts_batch(post_ids: List[str]) -> List[dict]:
    valid_ids = [ObjectId(pid) for pid in post_ids if ObjectId.is_valid(pid)]
    if not valid_ids:
        return []
    docs = list(posts_collection.find({"_id": {"$in": valid_ids}}))
    doc_map = {str(doc["_id"]): serialize_post(doc) for doc in docs}
    return [doc_map[pid] for pid in post_ids if pid in doc_map]


def get_post(post_id: str) -> dict:
    doc = posts_collection.find_one({"_id": parse_object_id(post_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Gönderi bulunamadı")
    return serialize_post(doc)


def get_user_posts(user_id: int, skip: int, limit: int) -> List[dict]:
    cursor = (
        posts_collection.find({"author_id": user_id})
        .sort("created_at", DESCENDING)
        .skip(skip)
        .limit(limit)
    )
    return [serialize_post(doc) for doc in cursor]


def delete_post(
    post_id: str, current_user: dict, correlation_id: Optional[str] = None
) -> dict:
    oid = parse_object_id(post_id)
    doc = posts_collection.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Gönderi bulunamadı")
    if doc["author_id"] != current_user["user_id"]:
        raise HTTPException(status_code=403, detail="Yalnızca kendi gönderinizi silebilirsiniz")

    posts_collection.delete_one({"_id": oid})
    publish_event(
        routing_key="post.deleted",
        payload={
            "event": "PostDeleted",
            "post_id": post_id,
            "author_id": current_user["user_id"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        correlation_id=correlation_id,
    )
    return {"message": "Gönderi silindi", "post_id": post_id}


def toggle_like(
    post_id: str, current_user: dict, correlation_id: Optional[str] = None
) -> dict:
    oid = parse_object_id(post_id)
    doc = posts_collection.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Gönderi bulunamadı")

    user_id = current_user["user_id"]
    if user_id in doc.get("likes", []):
        posts_collection.update_one({"_id": oid}, {"$pull": {"likes": user_id}})
        liked = False
    else:
        posts_collection.update_one({"_id": oid}, {"$addToSet": {"likes": user_id}})
        liked = True
        if doc["author_id"] != user_id:
            publish_event(
                routing_key="post.liked",
                payload={
                    "event": "PostLiked",
                    "post_id": post_id,
                    "author_id": doc["author_id"],
                    "liked_by_id": user_id,
                    "liked_by_username": current_user["username"],
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                correlation_id=correlation_id,
            )

    updated = posts_collection.find_one({"_id": oid})
    return {
        "post_id": post_id,
        "liked": liked,
        "likes_count": len(updated.get("likes", [])),
    }


def add_comment(
    post_id: str, current_user: dict, text: str, correlation_id: Optional[str] = None
) -> dict:
    oid = parse_object_id(post_id)
    doc = posts_collection.find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Gönderi bulunamadı")

    comment = {
        "id": str(ObjectId()),
        "user_id": current_user["user_id"],
        "username": current_user["username"],
        "text": text.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    posts_collection.update_one({"_id": oid}, {"$push": {"comments": comment}})

    if doc["author_id"] != current_user["user_id"]:
        publish_event(
            routing_key="post.commented",
            payload={
                "event": "PostCommented",
                "post_id": post_id,
                "author_id": doc["author_id"],
                "commenter_id": current_user["user_id"],
                "commenter_username": current_user["username"],
                "text": comment["text"],
                "timestamp": comment["created_at"],
            },
            correlation_id=correlation_id,
        )
    return comment