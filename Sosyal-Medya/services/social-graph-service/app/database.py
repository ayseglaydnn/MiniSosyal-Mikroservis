import time
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, UniqueConstraint, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import DATABASE_URL

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class FollowModel(Base):
    __tablename__ = "follows"
    __table_args__ = (
        UniqueConstraint("follower_id", "following_id", name="uq_follower_following"),
    )

    id = Column(Integer, primary_key=True, index=True)
    follower_id = Column(Integer, index=True, nullable=False)
    following_id = Column(Integer, index=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


def init_db_with_retry(max_retries: int = 15, delay: int = 2) -> None:
    for attempt in range(1, max_retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            print("Social DB bağlantısı başarılı ve tablolar hazır.")
            return
        except Exception as exc:
            print(f"Social DB bekleniyor ({attempt}/{max_retries}): {exc}")
            time.sleep(delay)
    raise RuntimeError("Social DB bağlantısı kurulamadı.")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()