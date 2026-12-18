import os

# Tests must not depend on the developer's .env: blank the keys and the admin token before the app loads.
for _k in ("OPENWEATHER_API_KEY", "OPENAQ_API_KEY", "AQICN_TOKEN", "YANDEX_WEATHER_KEY", "ADMIN_TOKEN"):
    os.environ[_k] = ""
os.environ["DATABASE_URL"] = "sqlite:///./test_smog.db"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models  # noqa: F401
from app.database import Base, get_db
from app.main import app

test_engine = create_engine("sqlite:///./test_smog.db", connect_args={"check_same_thread": False})
TestingSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)


def _override_get_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
