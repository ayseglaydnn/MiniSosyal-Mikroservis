from contextlib import asynccontextmanager
import uuid
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app import service
from app.auth import get_current_user
from app.config import INSTANCE_ID
from app.database import get_db, init_db_with_retry


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_with_retry()
    yield


app = FastAPI(title="Social Graph Service", root_path="/api/social", lifespan=lifespan)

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
        "service": "social-graph-service",
        "instance_id": INSTANCE_ID,
    }


@app.post("/follow/{target_user_id}", status_code=201)
def follow_user(
    target_user_id: int,
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.follow_user(
        db, current_user, target_user_id, correlation_id=request.state.request_id
    )


@app.delete("/unfollow/{target_user_id}")
def unfollow_user(
    target_user_id: int,
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.unfollow_user(
        db, current_user, target_user_id, correlation_id=request.state.request_id
    )


@app.get("/followers/{user_id}")
def get_followers(user_id: int, db: Session = Depends(get_db)):
    return service.get_followers(db, user_id)


@app.get("/following/{user_id}")
def get_following(user_id: int, db: Session = Depends(get_db)):
    return service.get_following(db, user_id)


@app.get("/stats/{user_id}")
def get_social_stats(user_id: int, db: Session = Depends(get_db)):
    return service.get_social_stats(db, user_id)