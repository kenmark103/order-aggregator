"""
db.py — SQLAlchemy models + session factory
SQLite lives at data/orders.db
"""
import os
from datetime import datetime
from sqlalchemy import (
    create_engine, Column, String, Integer,
    DateTime, Text, Boolean, Float
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "orders.db")
DB_URL = f"sqlite:///{DB_PATH}"

Base = declarative_base()
engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class ProcessedOrder(Base):
    """Tracks every email/attachment that has been processed."""
    __tablename__ = "processed_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email_message_id = Column(String(255), unique=True, nullable=False, index=True)
    email_subject = Column(String(500))
    email_sender = Column(String(255))
    attachment_name = Column(String(255))
    order_number = Column(String(100))
    customer_name = Column(String(255))
    branch = Column(String(255))
    order_date = Column(String(50))
    items_count = Column(Integer, default=0)
    order_total = Column(Float)
    sheet_row_start = Column(Integer)
    sheet_row_end = Column(Integer)
    status = Column(String(50), default="pending")  # pending | synced | error | skipped
    error_message = Column(Text)
    raw_json = Column(Text)           # store extracted JSON for debugging
    processed_at = Column(DateTime, default=datetime.utcnow)
    synced_at = Column(DateTime)


class SyncSession(Base):
    """Log of every sync run."""
    __tablename__ = "sync_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime)
    emails_checked = Column(Integer, default=0)
    new_attachments = Column(Integer, default=0)
    orders_synced = Column(Integer, default=0)
    errors = Column(Integer, default=0)
    status = Column(String(50), default="running")  # running | completed | failed


class AppSetting(Base):
    """Key-value store for app configuration."""
    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def init_db():
    """Create all tables if they don't exist."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    Base.metadata.create_all(bind=engine)


@contextmanager
def get_db() -> Session:
    """Context manager that provides a DB session and auto-closes it."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_setting(key: str, default=None) -> str:
    with get_db() as db:
        row = db.query(AppSetting).filter_by(key=key).first()
        return row.value if row else default


def set_setting(key: str, value: str):
    with get_db() as db:
        row = db.query(AppSetting).filter_by(key=key).first()
        if row:
            row.value = value
            row.updated_at = datetime.utcnow()
        else:
            db.add(AppSetting(key=key, value=value))


def is_already_processed(email_message_id: str) -> bool:
    with get_db() as db:
        return db.query(ProcessedOrder).filter_by(
            email_message_id=email_message_id
        ).first() is not None
