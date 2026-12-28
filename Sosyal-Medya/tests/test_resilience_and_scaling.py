import os
import subprocess
import time
import uuid

import httpx

BASE_URL = os.getenv("GATEWAY_URL", "http://localhost:8080")


def run_cmd(cmd: str) -> None:
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Komut başarısız: {cmd}\n{result.stderr}")


def test_circuit_breaker_and_redis_fallback():
    """
    Dayanıklılık (Resilience) Testi:
    post-service durdurulduğunda timeline-service'in çökmeden Redis Snapshot Fallback'e
    geçtiğini ve 3 ardışık hatadan sonra Circuit Breaker'ın 'open' durumuna geçtiğini kanıtlar.
    """
    with httpx.Client(timeout=15.0) as client:
        suffix = uuid.uuid4().hex[:8]
        email = f"resilience_{suffix}@example.com"
        password = "TestPassword123!"

        reg = client.post(
            f"{BASE_URL}/api/users/register",
            json={"username": f"res_{suffix}", "email": email, "password": password},
        )
        assert reg.status_code == 201

        login = client.post(
            f"{BASE_URL}/api/users/login",
            json={"email": email, "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Bir gönderi oluştur ve Redis'te hem timeline hem snapshot oluşmasını bekle
        content = f"Fallback test gönderisi {suffix}"
        post_resp = client.post(
            f"{BASE_URL}/api/posts/posts",
            json={"content": content},
            headers=headers,
        )
        assert post_resp.status_code == 201
        post_id = post_resp.json()["id"]
        time.sleep(1.5)

        normal_feed = client.get(f"{BASE_URL}/api/feed/home", headers=headers)
        assert normal_feed.status_code == 200
        assert normal_feed.json()["degraded"] is False

        try:
            # post-service'i bilerek durdur (arıza simülasyonu)
            run_cmd("docker compose stop post-service")
            time.sleep(2.0)

            # 3 ardışık çağrı devre kesiciyi OPEN durumuna geçirir
            last_body = None
            for _ in range(3):
                resp = client.get(f"{BASE_URL}/api/feed/home", headers=headers)
                assert resp.status_code == 200
                last_body = resp.json()
                assert last_body["degraded"] is True
                assert last_body["source"] == "redis_fallback_cache"
                assert any(p["id"] == post_id for p in last_body["posts"])

            # 4. çağrıda devre OPEN olduğu için anında (fail-fast) yanıt dönmeli
            t0 = time.perf_counter()
            fast_resp = client.get(f"{BASE_URL}/api/feed/home", headers=headers)
            fast_elapsed = time.perf_counter() - t0

            assert fast_resp.status_code == 200
            fast_body = fast_resp.json()
            assert fast_body["circuit_state"] == "open"
            assert fast_body["degraded"] is True
            assert fast_elapsed < 0.8, f"Fail-fast beklendi ancak {fast_elapsed:.2f}s sürdü"

            # Sağlık uç noktasında devre durumunun 'open' raporlandığını doğrula
            health = client.get(f"{BASE_URL}/api/feed/health").json()
            assert health["circuit_breakers"]["post_service"]["state"] == "open"

        finally:
            # Test sonunda servisi mutlaka tekrar ayağa kaldır
            run_cmd("docker compose start post-service")
            time.sleep(3.0)


def test_horizontal_scaling_load_balancing():
    """
    Ölçeklenebilirlik (Scalability) Testi:
    post-service 3 kopyaya ölçeklendiğinde Nginx + Docker DNS'in istekleri
    birden fazla konteyner örneğine dağıttığını doğrular.
    """
    try:
        run_cmd("docker compose up -d --scale post-service=3")
        # Nginx DNS önbelleğinin (valid=5s) yeni kopyaları görmesi için bekle
        time.sleep(7.0)

        seen_instances = set()
        with httpx.Client(timeout=5.0) as client:
            for _ in range(18):
                resp = client.get(f"{BASE_URL}/api/posts/health")
                assert resp.status_code == 200
                seen_instances.add(resp.json()["instance_id"])
                time.sleep(0.15)

        assert len(seen_instances) >= 2, (
            f"Yük dengeleme birden fazla kopyaya dağılmadı. Görülenler: {seen_instances}"
        )
    finally:
        # Sistemi tekrar tek kopyaya indir
        run_cmd("docker compose up -d --scale post-service=1")
        time.sleep(3.0)