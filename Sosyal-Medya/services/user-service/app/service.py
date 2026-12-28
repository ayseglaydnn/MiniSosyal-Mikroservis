from typing import List
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.auth import create_access_token, hash_password, verify_password
from app.database import UserModel
from app.schemas import LoginRequest, RegisterRequest


def register_user(db: Session, data: RegisterRequest) -> UserModel:
    existing = (
        db.query(UserModel)
        .filter((UserModel.email == data.email) | (UserModel.username == data.username))
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400, detail="Kullanıcı adı veya e-posta zaten kayıtlı"
        )

    user = UserModel(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
        bio=data.bio,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, data: LoginRequest) -> dict:
    user = db.query(UserModel).filter(UserModel.email == data.email).first()
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="E-posta veya şifre hatalı")

    token = create_access_token(user.id, user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "email": user.email},
    }


def get_user_by_id(db: Session, user_id: int) -> UserModel:
    user = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    return user


def list_users(db: Session) -> List[UserModel]:
    return db.query(UserModel).order_by(UserModel.id.asc()).all()