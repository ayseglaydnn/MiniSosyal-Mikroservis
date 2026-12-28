import time
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import DATABASE_URL

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class UserModel(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(120), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    bio = Column(String(280), default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


def init_db_with_retry(max_retries: int = 15, delay: int = 2) -> None:
    for attempt in range(1, max_retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            print("User DB bağlantısı başarılı ve tablolar hazır.")
            return
        except Exception as exc:
            print(f"User DB bekleniyor ({attempt}/{max_retries}): {exc}")
            time.sleep(delay)
    raise RuntimeError("User DB bağlantısı kurulamadı.")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()