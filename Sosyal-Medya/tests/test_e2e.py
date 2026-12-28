import os
import time
import uuid
from typing import Any, Callable, Dict, Optional

import httpx
import pytest

BASE_URL = os.getenv("GATEWAY_URL", "http://localhost:8080")


def wait_until(
    predicate: Callable[[], Optional[Any]],
    timeout: float = 8.0,
    interval: float = 0.4,
) -> Any:
    """Asenkron (Eventual Consistency) RabbitMQ işlemlerinin tamamlanmasını bekler."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return None


def register_and_login(client: httpx.Client, prefix: str) -> Dict[str, Any]:
    suffix = uuid.uuid4().hex[:8]
    username = f"{prefix}_{suffix}"
    email = f"{username}@example.com"
    password = "TestPassword123!"

    reg_resp = client.post(
        f"{BASE_URL}/api/users/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "bio": f"{prefix} test hesabı",
        },
    )
    assert reg_resp.status_code == 201, f"Kayıt başarısız: {reg_resp.text}"

    login_resp = client.post(
        f"{BASE_URL}/api/users/login",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200, f"Giriş başarısız: {login_resp.text}"
    data = login_resp.json()
    return {
        "id": data["user"]["id"],
        "username": data["user"]["username"],
        "email": data["user"]["email"],
        "token": data["access_token"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
    }


@pytest.fixture(scope="module")
def http_client():
    with httpx.Client(timeout=10.0) as client:
        yield client


def test_all_services_health_and_trace_header(http_client: httpx.Client):
    """5 mikroservisin sağlık durumunu ve Nginx X-Request-ID başlığını doğrular."""
    endpoints = [
        "/api/users/health",
        "/api/social/health",
        "/api/posts/health",
        "/api/feed/health",
        "/api/notifications/health",
    ]
    for path in endpoints:
        resp = http_client.get(f"{BASE_URL}{path}")
        assert resp.status_code == 200, f"{path} erişilemiyor: {resp.text}"
        body = resp.json()
        assert body.get("status") == "ok", f"{path} sağlıklı değil: {body}"

    # Python servislerinin X-Request-ID ve X-Instance-ID başlıklarını döndüğünü doğrula
    post_health = http_client.get(f"{BASE_URL}/api/posts/health")
    assert "x-request-id" in post_health.headers
    assert "x-instance-id" in post_health.headers


def test_unauthorized_access_rejected(http_client: httpx.Client):
    """Geçersiz JWT ile korumalı uç noktalara erişimin engellendiğini doğrular."""
    resp = http_client.get(
        f"{BASE_URL}/api/users/me",
        headers={"Authorization": "Bearer gecersiz.jwt.token"},
    )
    assert resp.status_code == 401


def test_full_social_media_event_driven_flow(http_client: httpx.Client):
    """
    Uçtan uca senaryo:
    Kayıt/Giriş -> Takip -> Gönderi -> RabbitMQ Fan-out -> Redis Akış Okuma
    -> Beğeni & Yorum -> Bildirim Doğrulama -> Silme & Takipten Çıkma Senkronizasyonu
    """
    author = register_and_login(http_client, "yazar")
    follower = register_and_login(http_client, "takipci")

    # 1. Takip işlemi (Social Graph Service -> RabbitMQ user.followed)
    follow_resp = http_client.post(
        f"{BASE_URL}/api/social/follow/{author['id']}",
        headers=follower["headers"],
    )
    assert follow_resp.status_code == 201

    # Mükerrer takip engeli
    dup_resp = http_client.post(
        f"{BASE_URL}/api/social/follow/{author['id']}",
        headers=follower["headers"],
    )
    assert dup_resp.status_code == 400

    # Sosyal istatistik doğrulaması
    stats_resp = http_client.get(f"{BASE_URL}/api/social/stats/{author['id']}")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["followers_count"] == 1

    # 2. Yazar yeni gönderi paylaşır (Post Service -> RabbitMQ post.created -> Timeline Redis)
    post_content = f"Mikroservis E2E test gönderisi - {uuid.uuid4().hex[:6]}"
    create_resp = http_client.post(
        f"{BASE_URL}/api/posts/posts",
        json={"content": post_content},
        headers=author["headers"],
    )
    assert create_resp.status_code == 201
    post_id = create_resp.json()["id"]

    # 3. Takipçinin Redis akışında gönderinin belirmesini bekle (Eventual Consistency)
    def check_follower_feed():
        resp = http_client.get(
            f"{BASE_URL}/api/feed/home",
            headers=follower["headers"],
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        matching = [p for p in data.get("posts", []) if p["id"] == post_id]
        return data if matching else None

    feed_data = wait_until(check_follower_feed, timeout=8.0)
    assert feed_data is not None, "Fan-out sonrasında gönderi takipçinin Redis akışına düşmedi"
    assert feed_data["source"] == "redis_cache"
    assert feed_data["degraded"] is False

    # 4. Performans ölçümü (NFR: Redis destekli akış okuma yanıt süresi)
    start = time.perf_counter()
    perf_resp = http_client.get(f"{BASE_URL}/api/feed/home", headers=follower["headers"])
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert perf_resp.status_code == 200
    assert elapsed_ms < 500, f"Akış okuma süresi beklenenden yüksek: {elapsed_ms:.1f} ms"

    # 5. Beğeni ve yorum (Post Service -> RabbitMQ post.liked & post.commented)
    like_resp = http_client.post(
        f"{BASE_URL}/api/posts/posts/{post_id}/like",
        headers=follower["headers"],
    )
    assert like_resp.status_code == 200
    assert like_resp.json()["liked"] is True
    assert like_resp.json()["likes_count"] == 1

    comment_resp = http_client.post(
        f"{BASE_URL}/api/posts/posts/{post_id}/comments",
        json={"text": "Harika bir mimari paylaşım!"},
        headers=follower["headers"],
    )
    assert comment_resp.status_code == 201

    # 6. Yazarın 3 asenkron bildirimi de aldığını doğrula (Takip, Beğeni, Yorum)
    expected_events = {"UserFollowed", "PostLiked", "PostCommented"}

    def check_author_notifications():
        resp = http_client.get(
            f"{BASE_URL}/api/notifications/notifications",
            headers=author["headers"],
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        received = {n["event_type"] for n in data.get("notifications", [])}
        return data if expected_events.issubset(received) else None

    notif_data = wait_until(check_author_notifications, timeout=8.0)
    assert notif_data is not None, "Beklenen asenkron bildirimler zamanında ulaşmadı"
    assert notif_data["unread_count"] >= 3

    # Bildirimleri okundu işaretle
    read_all_resp = http_client.patch(
        f"{BASE_URL}/api/notifications/notifications/read-all",
        headers=author["headers"],
    )
    assert read_all_resp.status_code == 200

    after_read = http_client.get(
        f"{BASE_URL}/api/notifications/notifications",
        headers=author["headers"],
    ).json()
    assert after_read["unread_count"] == 0

    # 7. Gönderi silindiğinde Redis akışından asenkron temizlendiğini doğrula
    del_resp = http_client.delete(
        f"{BASE_URL}/api/posts/posts/{post_id}",
        headers=author["headers"],
    )
    assert del_resp.status_code == 200

    def check_post_removed_from_feed():
        resp = http_client.get(
            f"{BASE_URL}/api/feed/home",
            headers=follower["headers"],
        )
        if resp.status_code != 200:
            return False
        ids = [p["id"] for p in resp.json().get("posts", [])]
        return post_id not in ids

    assert wait_until(check_post_removed_from_feed, timeout=8.0) is True

    # 8. Takipten çıkma doğrulaması
    unfollow_resp = http_client.delete(
        f"{BASE_URL}/api/social/unfollow/{author['id']}",
        headers=follower["headers"],
    )
    assert unfollow_resp.status_code == 200