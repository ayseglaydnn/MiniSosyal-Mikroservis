from contextlib import asynccontextmanager
import uuid
from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from app import service
from app.auth import get_current_user
from app.config import INSTANCE_ID
from app.database import init_redis_with_retry, redis_client
from app.messaging import start_consumer, stop_consumer
from app.resilience import get_circuit_states


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_redis_with_retry()
    start_consumer()
    yield
    stop_consumer()


app = FastAPI(title="Timeline / Feed Service", root_path="/api/feed", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_trace_headers(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Instance-ID"] = INSTANCE_ID
    return response


@app.get("/health")
def health_check():
    try:
        redis_ok = bool(redis_client.ping())
    except Exception:
        redis_ok = False
    return {
        "status": "ok" if redis_ok else "degraded",
        "service": "timeline-service",
        "instance_id": INSTANCE_ID,
        "redis": redis_ok,
        "circuit_breakers": get_circuit_states(),
    }


@app.get("/home")
def get_home_timeline(
    request: Request,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    return service.get_home_timeline(
        current_user["user_id"], skip, limit, request_id=request.state.request_id
    )


@app.post("/rebuild")
def rebuild_timeline(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return service.rebuild_timeline(
        current_user["user_id"], request_id=request.state.request_id
    )