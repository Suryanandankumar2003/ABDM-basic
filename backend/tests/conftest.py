import os
os.environ["JWT_SECRET"] = "pytest-only-secret-with-more-than-32-characters"
os.environ["COOKIE_SECURE"] = "false"
os.environ["RECORD_SEALING_KEY"] = "pytest-only-dedicated-record-sealing-key"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.main import app
from app.models import Hospital, Role, User
from app.security import ROLE_NAMES, hash_password

@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        for code, name in ROLE_NAMES.items(): db.add(Role(code=code, name=name))
        db.flush()
        h1 = Hospital(code="AAA", name="Alpha Hospital", city="Mumbai")
        h2 = Hospital(code="BBB", name="Beta Hospital", city="Delhi")
        db.add_all([h1, h2]); db.flush()
        def add_user(username, role, hospital_id, password="Correct1234"):
            role_id = db.scalar(select(Role.id).where(Role.code == role))
            user = User(username=username, role_id=role_id, hospital_id=hospital_id,
                        full_name=username.title(), password_hash=hash_password(password))
            db.add(user); db.flush(); return user
        add_user("admin.a", "hospital_admin", h1.id)
        add_user("doctor.a", "doctor", h1.id)
        add_user("admin.b", "hospital_admin", h2.id)
        add_user("network", "network_admin", None)
        db.commit()
        yield db
    Base.metadata.drop_all(engine)
    engine.dispose()

@pytest.fixture
def client(db_session):
    def override_db(): yield db_session
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client: yield test_client
    app.dependency_overrides.clear()

def login(client, username="admin.a", password="Correct1234"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]
