from contextlib import asynccontextmanager
import uuid
from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from app import service
from app.auth import get_current_user_id
from app.config import INSTANCE_ID
from app.database import close_mongo, init_mongo_with_retry
from app.messaging import start_consumer, stop_consumer


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_mongo_with_retry()
    start_consumer()
    yield
    stop_consumer()
    close_mongo()


app = FastAPI(
    title="Notification Service (Python)",
    root_path="/api/notifications",
    lifespan=lifespan,
)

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
    return {
        "status": "ok",
        "service": "notification-service",
        "runtime": "python-fastapi",
        "instance_id": INSTANCE_ID,
    }


@app.get("/notifications")
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
):
    return service.list_notifications(user_id, unread_only, limit)


@app.patch("/notifications/read-all")
def mark_all_as_read(user_id: int = Depends(get_current_user_id)):
    return service.mark_all_as_read(user_id)


@app.patch("/notifications/{notification_id}/read")
def mark_as_read(
    notification_id: str,
    user_id: int = Depends(get_current_user_id),
):
    return service.mark_as_read(user_id, notification_id)