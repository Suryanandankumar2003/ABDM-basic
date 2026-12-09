import hashlib
from datetime import timedelta
import os, sqlite3, subprocess, sys
import pytest
from sqlalchemy import select
from app.models import AuditLog, Hospital, LoginFailure, User, UserSession, utcnow
from app.security import hash_password, needs_rehash
from conftest import login

def test_health_headers_and_authentication_boundary(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'; sandbox"
    assert client.get("/api/dashboard").status_code == 401
    from fastapi.testclient import TestClient
    with TestClient(client.app, base_url="https://testserver") as https_client:
        secure_response = https_client.get("/api/health")
    assert secure_response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"

def test_access_log_filter_removes_query_strings():
    import logging
    from app.main import QueryStringFilter
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s", ("GET /api/example?token=secret HTTP/1.1",), None)
    QueryStringFilter().filter(record)
    assert "secret" not in record.getMessage()

def test_cookie_csrf_and_bearer_logout(client):
    token = login(client)
    assert client.get("/api/auth/me").status_code == 200
    csrf = client.cookies.get("abdm_csrf")
    assert csrf
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    token = login(client)
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 204
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401

def test_throttle_and_ip_scoping(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "admin.a", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin.a", "password": "wrong"}).status_code == 429
    from fastapi.testclient import TestClient
    with TestClient(client.app, client=("203.0.113.7", 1234)) as other_ip:
        response = other_ip.post("/api/auth/login", json={"username": "admin.a", "password": "wrong"})
    assert response.status_code == 401

def test_permission_and_hospital_scope(client, db_session):
    admin_token = login(client)
    headers = {"Authorization": f"Bearer {admin_token}"}
    # An administrator can edit hospital profile but cannot access network administration.
    assert client.get("/api/network/hospitals", headers=headers).status_code == 403
    network_token = login(client, "network")
    network_headers = {"Authorization": f"Bearer {network_token}"}
    assert client.get("/api/dashboard", headers=network_headers).status_code == 403
    assert client.get("/api/network/hospitals", headers=network_headers).status_code == 200
    other = db_session.scalar(select(Hospital).where(Hospital.code == "BBB"))
    response = client.get(f"/api/staff/{db_session.scalar(select(User.id).where(User.username == 'admin.b'))}", headers=headers)
    assert response.status_code == 404
    assert client.get(f"/api/network/hospitals/{other.id}", headers=headers).status_code == 403

def test_lists_return_shared_pagination_contract(client):
    admin_token = login(client)
    response = client.get("/api/staff", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert response.json()["page"] == 1
    assert response.json()["page_size"] == 20
    assert client.get("/api/staff?page=0", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 422
    network_token = login(client, "network")
    network_headers = {"Authorization": f"Bearer {network_token}"}
    hospitals = client.get("/api/network/hospitals", headers=network_headers).json()
    assert hospitals["total"] == 2 and len(hospitals["items"]) == 2
    audit = client.get("/api/audit-logs?page_size=150", headers={"Authorization": f"Bearer {admin_token}"})
    assert audit.status_code == 200 and audit.json()["page_size"] == 150
    assert client.get("/api/audit-logs?page_size=201", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 422

def test_api_routes_have_authentication_or_named_permission():
    from fastapi.routing import APIRoute
    from app.main import app
    public = {"/api/health", "/api/auth/login"}
    session_routes = {"/api/auth/me", "/api/auth/change-password", "/api/auth/logout",
                      "/api/auth/logout-all"}
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/") or route.path in public:
            continue
        dependencies = route.dependant.dependencies
        if route.path in session_routes:
            assert any(dependency.call.__name__ == "get_session_user" for dependency in dependencies), route.path
        else:
            assert any(dependency.call.__name__ == "check" for dependency in dependencies), route.path

def test_network_admin_staff_route_and_utc_timestamps(client, db_session):
    token = login(client, "network")
    headers = {"Authorization": f"Bearer {token}"}
    user = db_session.scalar(select(User).where(User.username == "admin.b"))
    hospital_id = db_session.scalar(select(Hospital.id).where(Hospital.code == "BBB"))
    response = client.patch(f"/api/network/staff/{user.id}", headers=headers, json={"phone": "555-0102"})
    assert response.status_code == 200
    hospital = client.get(f"/api/network/hospitals/{hospital_id}", headers=headers)
    assert hospital.status_code == 200
    assert hospital.json()["created_at"].endswith("+00:00")

def test_password_change_invalidates_old_tokens(client):
    token = login(client)
    response = client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {token}"},
                           json={"current_password": "Correct1234", "new_password": "BetterPassword9"})
    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200

def test_idle_timeout_and_deactivation_revoke_sessions(client, db_session):
    token = login(client)
    session = db_session.scalar(select(UserSession))
    session.last_seen_at = utcnow() - timedelta(minutes=31)
    db_session.commit()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    token = login(client)
    user = db_session.scalar(select(User).where(User.username == "admin.a"))
    user.is_active = False; db_session.commit()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401

def test_logout_all_role_change_and_hospital_deactivation(client, db_session):
    token = login(client); headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/auth/logout-all", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    admin_token = login(client); admin_headers = {"Authorization": f"Bearer {admin_token}"}
    created = client.post("/api/staff", headers=admin_headers, json={"username": "staff.to.change", "password": "StaffPass123", "full_name": "Staff", "role": "receptionist"})
    staff_token = login(client, "staff.to.change", "StaffPass123")
    assert client.patch(f"/api/staff/{created.json()['id']}", headers=admin_headers, json={"role": "doctor"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {staff_token}"}).status_code == 401
    network_token = login(client, "network"); network_headers = {"Authorization": f"Bearer {network_token}"}
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "BBB"))
    other_token = login(client, "admin.b")
    response = client.patch(f"/api/network/hospitals/{hospital.id}", headers=network_headers, json={"is_active": False})
    assert response.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other_token}"}).status_code == 401

def test_two_factor_endpoints_removed_and_password_login_works(client):
    token = login(client)
    headers = {"Authorization": f"Bearer {token}"}
    account = client.get("/api/auth/me", headers=headers)
    assert account.status_code == 200
    assert "mfa_enabled" not in account.json()
    assert "mfa_setup_required" not in account.json()
    assert client.get("/api/dashboard", headers=headers).status_code == 200
    for path in ("/api/auth/mfa/setup", "/api/auth/mfa/enable", "/api/auth/mfa/disable"):
        assert client.post(path, headers=headers).status_code == 404
    assert client.delete("/api/staff/1/mfa", headers=headers).status_code == 404

def test_ip_and_username_throttle_thresholds(client, db_session):
    now = utcnow()
    db_session.add_all([LoginFailure(username=f"other-{i}", ip_address="198.51.100.10", created_at=now) for i in range(20)])
    db_session.add_all([LoginFailure(username="admin.a", ip_address=f"192.0.2.{i}", created_at=now) for i in range(50)])
    db_session.commit()
    from fastapi.testclient import TestClient
    with TestClient(client.app, client=("198.51.100.10", 1234)) as same_ip:
        assert same_ip.post("/api/auth/login", json={"username": "new.user", "password": "Anything123"}).status_code == 429
    # The username threshold applies across IP addresses.
    assert client.post("/api/auth/login", json={"username": "admin.a", "password": "Correct1234"}).status_code == 429

def test_password_hash_formats_and_rehash():
    encoded = hash_password("ReadablePassword8", n=16384)
    assert encoded.startswith("scrypt$16384$8$1$")
    from app.security import verify_password
    assert verify_password("ReadablePassword8", encoded)
    assert not verify_password("wrong", encoded)
    salt = bytes.fromhex("00112233445566778899aabbccddeeff")
    digest = hashlib.scrypt(b"LegacyPass123", salt=salt, n=16384, r=8, p=1, dklen=32, maxmem=256 * 1024 * 1024)
    legacy = f"scrypt${salt.hex()}${digest.hex()}"
    assert verify_password("LegacyPass123", legacy)
    assert needs_rehash(legacy) and needs_rehash(encoded)

def test_sealed_values_survive_rotation_and_reject_tampering(monkeypatch):
    import app.security as security
    from app.config import settings
    monkeypatch.setattr(settings, "record_sealing_key", "A" * 40)
    monkeypatch.setattr(settings, "record_sealing_old_keys", "")
    sealed = security.seal("synthetic received record")
    assert security.unseal(sealed) == "synthetic received record"
    assert not security.needs_reseal(sealed)
    monkeypatch.setattr(settings, "record_sealing_old_keys", "A" * 40)
    monkeypatch.setattr(settings, "record_sealing_key", "B" * 40)
    assert security.unseal(sealed) == "synthetic received record"
    assert security.needs_reseal(sealed)
    rotated = security.seal(security.unseal(sealed))
    assert not security.needs_reseal(rotated)
    from cryptography.exceptions import InvalidTag
    parts = rotated.split(".")
    changed_body = parts[2][:-2] + ("AA" if parts[2][-2:] != "AA" else "BB")
    with pytest.raises((InvalidTag, ValueError)):
        security.unseal(".".join([parts[0], parts[1], changed_body]))

def test_legacy_password_hash_is_upgraded_after_sign_in(client, db_session):
    user = db_session.scalar(select(User).where(User.username == "admin.a"))
    salt = bytes.fromhex("00112233445566778899aabbccddeeff")
    digest = hashlib.scrypt(b"Correct1234", salt=salt, n=16384, r=8, p=1, dklen=32, maxmem=256 * 1024 * 1024)
    user.password_hash = f"scrypt${salt.hex()}${digest.hex()}"
    db_session.commit()
    assert client.post("/api/auth/login", json={"username": "admin.a", "password": "Correct1234"}).status_code == 200
    db_session.refresh(user)
    assert user.password_hash.startswith("scrypt$32768$8$1$")

def test_admin_operations_are_audited_and_unique(client, db_session):
    token = login(client); headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/api/staff", headers=headers, json={"username": "new.staff", "password": "StaffPass123", "full_name": "Synthetic Staff", "role": "receptionist"})
    assert response.status_code == 201, response.text
    assert client.post("/api/staff", headers=headers, json={"username": "new.staff", "password": "StaffPass123", "full_name": "Duplicate", "role": "receptionist"}).status_code == 409
    row = db_session.scalar(select(AuditLog).where(AuditLog.action == "staff.create"))
    assert row and row.details == {"role": "receptionist"}
    assert row.ip_address == "testclient"

def test_example_secrets_are_refused_and_demo_init_is_idempotent():
    import secrets
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    env = os.environ.copy()
    env["JWT_SECRET"] = "test-secret-that-is-long-enough-0123456789"
    bad_secret = subprocess.run([sys.executable, "-c", "from app.config import Settings; Settings(jwt_secret='change-me-use-this-example-value')"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert bad_secret.returncode != 0 and "JWT_SECRET" in bad_secret.stderr
    env["JWT_SECRET"] = "change-me-use-this-example-value"
    bad_app = subprocess.run([sys.executable, "-c", "import app.main"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert bad_app.returncode != 0 and "JWT_SECRET" in bad_app.stderr
    env["JWT_SECRET"] = "test-secret-that-is-long-enough-0123456789"
    db_path = os.path.abspath(os.path.join(backend_dir, f".phase1-test-{secrets.token_hex(6)}.sqlite"))
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    env["ADMIN_PASSWORD"] = "StrongAdminPass2026"
    env["PORTAL_PASSWORD"] = "SyntheticPortalPass2026"
    first = subprocess.run([sys.executable, "init_db.py", "--demo"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    connection = sqlite3.connect(db_path)
    before = connection.execute("select (select count(*) from hospitals), (select count(*) from users), (select count(*) from doctors)").fetchone()
    connection.close()
    second = subprocess.run([sys.executable, "init_db.py", "--demo"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert second.returncode == 0, second.stderr
    connection = sqlite3.connect(db_path)
    after = connection.execute("select (select count(*) from hospitals), (select count(*) from users), (select count(*) from doctors)").fetchone()
    connection.close()
    assert before == after == (3, 22, 6)
    env["ADMIN_PASSWORD"] = "change-me-before-initializing"
    refused = subprocess.run([sys.executable, "init_db.py"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert refused.returncode != 0 and "ADMIN_PASSWORD" in refused.stderr
    os.remove(db_path)

