
from sqlalchemy import create_engine, URL
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from back_end_student_task_manager.core.config import (
    DATABASE_URL,
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
)

# Use Neon when DATABASE_URL is configured.
if DATABASE_URL:
    database_url = make_url(DATABASE_URL)

    # Explicitly use the Psycopg 3 driver.
    if database_url.drivername in ("postgresql", "postgres"):
        database_url = database_url.set(
            drivername="postgresql+psycopg"
        )

# Otherwise, use your existing local PostgreSQL settings.
else:
    database_url = URL.create(
        drivername="postgresql+psycopg",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
    )

engine = create_engine(
    database_url,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
