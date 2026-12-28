from contextlib import asynccontextmanager
import uuid
from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from app import service
from app.auth import get_current_user
from app.config import INSTANCE_ID
from app.database import close_mongo, init_mongo_with_retry
from app.schemas import BatchPostsRequest, CreateCommentRequest, CreatePostRequest


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_mongo_with_retry()
    yield
    close_mongo()


app = FastAPI(title="Post (Tweet) Service", root_path="/api/posts", lifespan=lifespan)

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
    return {"status": "ok", "service": "post-service", "instance_id": INSTANCE_ID}


@app.post("/posts", status_code=201)
def create_post(
    data: CreatePostRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return service.create_post(current_user, data.content, request.state.request_id)


@app.get("/posts")
def list_recent_posts(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    return service.list_recent_posts(skip, limit)


@app.post("/posts/batch")
def get_posts_batch(data: BatchPostsRequest):
    return service.get_posts_batch(data.post_ids)


@app.get("/posts/{post_id}")
def get_post(post_id: str):
    return service.get_post(post_id)


@app.get("/users/{user_id}/posts")
def get_user_posts(
    user_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    return service.get_user_posts(user_id, skip, limit)


@app.delete("/posts/{post_id}")
def delete_post(
    post_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return service.delete_post(post_id, current_user, request.state.request_id)


@app.post("/posts/{post_id}/like")
def toggle_like(
    post_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return service.toggle_like(post_id, current_user, request.state.request_id)


@app.post("/posts/{post_id}/comments", status_code=201)
def add_comment(
    post_id: str,
    data: CreateCommentRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return service.add_comment(
        post_id, current_user, data.text, request.state.request_id
    )