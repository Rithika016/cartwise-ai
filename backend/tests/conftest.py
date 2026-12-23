import contextlib
import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test_cartwise.db"
os.environ["GEMINI_API_KEY"] = ""

from app.db.base import Base  # noqa: E402
from app.db.session import engine as app_engine  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.etl.cli import bootstrap_database  # noqa: E402
from app.main import create_app  # noqa: E402

TEST_ENGINE = create_engine("sqlite:///./test_cartwise.db", connect_args={"check_same_thread": False})
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    with TestSessionLocal() as db:
        bootstrap_database(db, product_count=150, generate_embeddings=True)
    yield
    Base.metadata.drop_all(bind=TEST_ENGINE)
    TEST_ENGINE.dispose()
    app_engine.dispose()
    if os.path.exists("test_cartwise.db"):
        with contextlib.suppress(PermissionError):
            os.remove("test_cartwise.db")


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    with TestSessionLocal() as db:
        yield db


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        with TestSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
