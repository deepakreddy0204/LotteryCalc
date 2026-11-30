"""Database engine / session management.

Uses PostgreSQL in production (DATABASE_URL). Falls back to SQLite so the
backend can be run and tested locally without a Postgres server.
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DEFAULT_SQLITE = "sqlite:///./lottery_inventory.db"

DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_SQLITE)

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
