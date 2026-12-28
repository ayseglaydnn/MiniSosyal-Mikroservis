from datetime import datetime, timezone
from typing import Optional
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.database import FollowModel
from app.messaging import publish_event


def follow_user(
    db: Session,
    current_user: dict,
    target_user_id: int,
    correlation_id: Optional[str] = None,
) -> dict:
    follower_id = current_user["user_id"]
    if follower_id == target_user_id:
        raise HTTPException(status_code=400, detail="Kullanıcı kendisini takip edemez")

    existing = (
        db.query(FollowModel)
        .filter(
            FollowModel.follower_id == follower_id,
            FollowModel.following_id == target_user_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Bu kullanıcı zaten takip ediliyor")

    relation = FollowModel(follower_id=follower_id, following_id=target_user_id)
    db.add(relation)
    db.commit()

    publish_event(
        routing_key="user.followed",
        payload={
            "event": "UserFollowed",
            "follower_id": follower_id,
            "follower_username": current_user["username"],
            "following_id": target_user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        correlation_id=correlation_id,
    )

    return {
        "message": "Takip işlemi başarılı",
        "follower_id": follower_id,
        "following_id": target_user_id,
    }


def unfollow_user(
    db: Session,
    current_user: dict,
    target_user_id: int,
    correlation_id: Optional[str] = None,
) -> dict:
    follower_id = current_user["user_id"]
    relation = (
        db.query(FollowModel)
        .filter(
            FollowModel.follower_id == follower_id,
            FollowModel.following_id == target_user_id,
        )
        .first()
    )
    if not relation:
        raise HTTPException(status_code=404, detail="Takip ilişkisi bulunamadı")

    db.delete(relation)
    db.commit()

    publish_event(
        routing_key="user.unfollowed",
        payload={
            "event": "UserUnfollowed",
            "follower_id": follower_id,
            "following_id": target_user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        correlation_id=correlation_id,
    )

    return {
        "message": "Takipten çıkıldı",
        "follower_id": follower_id,
        "following_id": target_user_id,
    }


def get_followers(db: Session, user_id: int) -> dict:
    rows = db.query(FollowModel).filter(FollowModel.following_id == user_id).all()
    follower_ids = [row.follower_id for row in rows]
    return {"user_id": user_id, "count": len(follower_ids), "followers": follower_ids}


def get_following(db: Session, user_id: int) -> dict:
    rows = db.query(FollowModel).filter(FollowModel.follower_id == user_id).all()
    following_ids = [row.following_id for row in rows]
    return {"user_id": user_id, "count": len(following_ids), "following": following_ids}


def get_social_stats(db: Session, user_id: int) -> dict:
    followers_count = (
        db.query(FollowModel).filter(FollowModel.following_id == user_id).count()
    )
    following_count = (
        db.query(FollowModel).filter(FollowModel.follower_id == user_id).count()
    )
    return {
        "user_id": user_id,
        "followers_count": followers_count,
        "following_count": following_count,
    }