import json
from typing import List, Optional
from app.config import MAX_TIMELINE_LENGTH, SNAPSHOT_TTL_SECONDS
from app.database import redis_client, snapshot_key, timeline_key
from app.resilience import (
    fetch_followers,
    fetch_following,
    fetch_posts_batch,
    fetch_user_posts,
    post_breaker,
)


def save_post_snapshot(post: dict) -> None:
    """Post Service erişilemez olduğunda kullanılacak yedek özet kopyasını Redis'te saklar."""
    post_id = post.get("id")
    if not post_id:
        return
    redis_client.setex(
        snapshot_key(post_id),
        SNAPSHOT_TTL_SECONDS,
        json.dumps(post),
    )


def delete_post_snapshot(post_id: str) -> None:
    redis_client.delete(snapshot_key(post_id))


def get_cached_snapshots(post_ids: List[str]) -> List[dict]:
    if not post_ids:
        return []
    raw_items = redis_client.mget([snapshot_key(pid) for pid in post_ids])
    snapshots = []
    for raw in raw_items:
        if raw:
            try:
                snapshots.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
    return snapshots


def fan_out_post_created(payload: dict) -> None:
    post_id = payload["post_id"]
    author_id = int(payload["author_id"])

    save_post_snapshot(
        {
            "id": post_id,
            "author_id": author_id,
            "author_username": payload.get("author_username", ""),
            "content": payload.get("content", ""),
            "likes": [],
            "likes_count": 0,
            "comments": [],
            "comments_count": 0,
            "created_at": payload.get("created_at", ""),
        }
    )

    followers = fetch_followers(author_id)
    target_users = set(followers)
    target_users.add(author_id)

    pipe = redis_client.pipeline()
    for uid in target_users:
        key = timeline_key(uid)
        pipe.lrem(key, 0, post_id)
        pipe.lpush(key, post_id)
        pipe.ltrim(key, 0, MAX_TIMELINE_LENGTH - 1)
    pipe.execute()
    print(f"Fan-out tamamlandı: post_id={post_id}, hedef={len(target_users)}")


def fan_out_post_deleted(post_id: str, author_id: int) -> None:
    delete_post_snapshot(post_id)
    followers = fetch_followers(author_id)
    target_users = set(followers)
    target_users.add(author_id)

    pipe = redis_client.pipeline()
    for uid in target_users:
        pipe.lrem(timeline_key(uid), 0, post_id)
    pipe.execute()
    print(f"Akıştan silindi: post_id={post_id}, hedef={len(target_users)}")


def rebuild_timeline(user_id: int, request_id: Optional[str] = None) -> dict:
    following_ids = fetch_following(user_id, request_id=request_id)
    target_authors = list(set(following_ids + [user_id]))

    collected_posts = []
    for author_id in target_authors:
        author_posts = fetch_user_posts(author_id, limit=20, request_id=request_id)
        collected_posts.extend(author_posts)

    collected_posts.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    top_posts = collected_posts[:MAX_TIMELINE_LENGTH]
    ordered_ids = [post["id"] for post in top_posts]

    key = timeline_key(user_id)
    pipe = redis_client.pipeline()
    pipe.delete(key)
    if ordered_ids:
        pipe.rpush(key, *ordered_ids)
    for post in top_posts:
        pipe.setex(snapshot_key(post["id"]), SNAPSHOT_TTL_SECONDS, json.dumps(post))
    pipe.execute()

    return {
        "message": "Akış önbelleği yeniden oluşturuldu",
        "user_id": user_id,
        "cached_posts_count": len(ordered_ids),
    }


def get_home_timeline(
    user_id: int, skip: int, limit: int, request_id: Optional[str] = None
) -> dict:
    key = timeline_key(user_id)
    post_ids = redis_client.lrange(key, skip, skip + limit - 1)

    if not post_ids:
        return {
            "user_id": user_id,
            "source": "redis_cache",
            "degraded": False,
            "circuit_state": post_breaker.current_state,
            "count": 0,
            "posts": [],
        }

    try:
        posts = fetch_posts_batch(post_ids, request_id=request_id)
        for post in posts:
            save_post_snapshot(post)
        return {
            "user_id": user_id,
            "source": "redis_cache",
            "degraded": False,
            "circuit_state": post_breaker.current_state,
            "count": len(posts),
            "posts": posts,
        }
    except Exception as exc:
        # Graceful Degradation: Post Service kapalıysa Redis yedek kopyalarıyla akışı ayakta tut
        fallback_posts = get_cached_snapshots(post_ids)
        return {
            "user_id": user_id,
            "source": "redis_fallback_cache",
            "degraded": True,
            "circuit_state": post_breaker.current_state,
            "fallback_reason": str(exc),
            "cached_post_ids": post_ids,
            "count": len(fallback_posts),
            "posts": fallback_posts,
        }