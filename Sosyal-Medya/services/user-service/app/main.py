from contextlib import asynccontextmanager
from typing import List
import uuid
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app import service
from app.auth import get_current_user_id
from app.config import INSTANCE_ID
from app.database import get_db, init_db_with_retry
from app.schemas import LoginRequest, RegisterRequest, UserResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_with_retry()
    yield


app = FastAPI(title="User / Auth Service", root_path="/api/users", lifespan=lifespan)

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
    return {"status": "ok", "service": "user-service", "instance_id": INSTANCE_ID}


@app.post("/register", response_model=UserResponse, status_code=201)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    return service.register_user(db, data)


@app.post("/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):
    return service.authenticate_user(db, data)


@app.get("/me", response_model=UserResponse)
def get_me(user_id: int = Depends(get_current_user_id), db: Session = Depends(get_db)):
    return service.get_user_by_id(db, user_id)


@app.get("/users", response_model=List[UserResponse])
def list_users(db: Session = Depends(get_db)):
    return service.list_users(db)


@app.get("/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int, db: Session = Depends(get_db)):
    return service.get_user_by_id(db, user_id)