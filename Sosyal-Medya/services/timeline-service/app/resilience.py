from typing import List, Optional
import httpx
import pybreaker
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed
from app.config import (
    BREAKER_FAIL_MAX,
    BREAKER_RESET_TIMEOUT,
    HTTP_TIMEOUT,
    POST_SERVICE_URL,
    SOCIAL_SERVICE_URL,
)

# Devre kesiciler: 3 ardışık hatada OPEN durumuna geçer, 15 sn sonra HALF-OPEN dener
post_breaker = pybreaker.CircuitBreaker(
    fail_max=BREAKER_FAIL_MAX,
    reset_timeout=BREAKER_RESET_TIMEOUT,
    name="post_service",
)
social_breaker = pybreaker.CircuitBreaker(
    fail_max=BREAKER_FAIL_MAX,
    reset_timeout=BREAKER_RESET_TIMEOUT,
    name="social_graph_service",
)


def _trace_headers(request_id: Optional[str]) -> dict:
    return {"X-Request-ID": request_id} if request_id else {}


@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(0.3),
    retry=retry_if_exception_type(httpx.HTTPError),
    reraise=True,
)
def _request_followers(author_id: int, request_id: Optional[str]) -> List[int]:
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        resp = client.get(
            f"{SOCIAL_SERVICE_URL}/followers/{author_id}",
            headers=_trace_headers(request_id),
        )
        resp.raise_for_status()
        return resp.json().get("followers", [])


@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(0.3),
    retry=retry_if_exception_type(httpx.HTTPError),
    reraise=True,
)
def _request_following(user_id: int, request_id: Optional[str]) -> List[int]:
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        resp = client.get(
            f"{SOCIAL_SERVICE_URL}/following/{user_id}",
            headers=_trace_headers(request_id),
        )
        resp.raise_for_status()
        return resp.json().get("following", [])


@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(0.3),
    retry=retry_if_exception_type(httpx.HTTPError),
    reraise=True,
)
def _request_posts_batch(post_ids: List[str], request_id: Optional[str]) -> List[dict]:
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        resp = client.post(
            f"{POST_SERVICE_URL}/posts/batch",
            json={"post_ids": post_ids},
            headers=_trace_headers(request_id),
        )
        resp.raise_for_status()
        return resp.json()


@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(0.3),
    retry=retry_if_exception_type(httpx.HTTPError),
    reraise=True,
)
def _request_user_posts(
    author_id: int, limit: int, request_id: Optional[str]
) -> List[dict]:
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        resp = client.get(
            f"{POST_SERVICE_URL}/users/{author_id}/posts",
            params={"limit": limit},
            headers=_trace_headers(request_id),
        )
        resp.raise_for_status()
        return resp.json()


def fetch_followers(author_id: int, request_id: Optional[str] = None) -> List[int]:
    try:
        return social_breaker.call(_request_followers, author_id, request_id)
    except Exception as exc:
        print(f"[Fallback] Social Graph followers alınamadı (author={author_id}): {exc}")
        return []


def fetch_following(user_id: int, request_id: Optional[str] = None) -> List[int]:
    try:
        return social_breaker.call(_request_following, user_id, request_id)
    except Exception as exc:
        print(f"[Fallback] Social Graph following alınamadı (user={user_id}): {exc}")
        return []


def fetch_posts_batch(post_ids: List[str], request_id: Optional[str] = None) -> List[dict]:
    # İstisna bilinçli olarak üst katmana bırakılır; service.py fallback önbelleğine düşer
    return post_breaker.call(_request_posts_batch, post_ids, request_id)


def fetch_user_posts(
    author_id: int, limit: int = 20, request_id: Optional[str] = None
) -> List[dict]:
    try:
        return post_breaker.call(_request_user_posts, author_id, limit, request_id)
    except Exception as exc:
        print(f"[Fallback] Post Service user posts alınamadı (author={author_id}): {exc}")
        return []


def get_circuit_states() -> dict:
    return {
        "post_service": {
            "state": post_breaker.current_state,
            "fail_counter": post_breaker.fail_counter,
            "fail_max": post_breaker.fail_max,
        },
        "social_graph_service": {
            "state": social_breaker.current_state,
            "fail_counter": social_breaker.fail_counter,
            "fail_max": social_breaker.fail_max,
        },
    }