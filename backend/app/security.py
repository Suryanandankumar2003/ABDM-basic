import base64, hashlib, hmac, secrets
from datetime import datetime, timedelta, timezone
import jwt
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import Hospital, LoginFailure, Role, User, UserSession, utcnow
from app.schemas import LoginInput, PasswordChange
from app.services import audit, revoke_tokens

router = APIRouter(prefix="/api/auth", tags=["authentication"])
bearer = HTTPBearer(auto_error=False)
ALL_PERMISSIONS = {"dashboard:view", "hospital:read", "hospital:update", "staff:read", "staff:manage", "doctor:read", "doctor:manage", "patient:read", "patient:create", "patient:update", "abha:verify", "audit:read", "clinical:read", "consultation:write", "prescription:write", "document:read", "document:write", "document:approve", "fhir:read", "fhir:generate", "hip:read", "hip:manage", "hip:configure", "hiu:read", "hiu:request", "hiu:records", "network:manage", "portal:view"}
HOSPITAL_PERMISSIONS = ALL_PERMISSIONS - {"network:manage", "portal:view"}
ROLE_PERMISSIONS = {
    "hospital_admin": HOSPITAL_PERMISSIONS,
    "doctor": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:create", "clinical:read", "consultation:write", "prescription:write", "document:read", "document:write", "document:approve", "fhir:read", "fhir:generate", "hiu:read", "hiu:request", "hiu:records"},
    "receptionist": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:create", "patient:update"},
    "health_info_staff": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:update", "abha:verify", "audit:read", "clinical:read", "document:read", "document:write", "fhir:read", "fhir:generate", "hip:read", "hip:manage", "hiu:read", "hiu:request"},
    "network_admin": {"network:manage"}, "patient": {"portal:view"}}
ROLE_NAMES = {"hospital_admin": "Hospital Administrator", "doctor": "Doctor", "receptionist": "Receptionist", "health_info_staff": "Authorized Health Information Staff", "network_admin": "Network Administrator", "patient": "Patient"}
HOSPITAL_ROLES = {"hospital_admin", "doctor", "receptionist", "health_info_staff"}

def validate_password(password: str) -> None:
    if len(password) < 8 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(422, "Password must be at least 8 characters and include a letter and a number")

def hash_password(password: str, n: int | None = None) -> str:
    validate_password(password)
    n = n or settings.password_scrypt_n
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=8, p=1, dklen=32, maxmem=256 * 1024 * 1024)
    return f"scrypt${n}$8$1${salt.hex()}${digest.hex()}"

DUMMY_PASSWORD_HASH = hash_password("UnavailableUserPassword123")

def verify_password(password: str, encoded: str) -> bool:
    try:
        parts = encoded.split("$")
        if len(parts) == 6 and parts[0] == "scrypt":
            _, n, r, p, salt, expected = parts
            values = int(n), int(r), int(p), bytes.fromhex(salt), bytes.fromhex(expected)
        elif len(parts) == 3 and parts[0] == "scrypt":
            _, salt, expected = parts
            values = 16384, 8, 1, bytes.fromhex(salt), bytes.fromhex(expected)
        else:
            return False
        actual = hashlib.scrypt(password.encode(), salt=values[3], n=values[0], r=values[1], p=values[2], dklen=len(values[4]), maxmem=256 * 1024 * 1024)
        return hmac.compare_digest(actual, values[4])
    except (ValueError, TypeError):
        return False

def needs_rehash(encoded: str) -> bool:
    parts = encoded.split("$")
    if len(parts) == 3:
        return True
    try:
        return int(parts[1]) < settings.password_scrypt_n or parts[2:4] != ["8", "1"]
    except (ValueError, IndexError):
        return True

def _sealing_key(raw: str, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(raw.encode())

def seal(value: str) -> str:
    configured = settings.record_sealing_key
    if configured:
        key = _sealing_key(configured, b"abdm-hospital-record-sealing", b"v2")
        key_id = hashlib.sha256(key).hexdigest()[:12]
        prefix = f"v2.{key_id}."
    else:
        key = _sealing_key(settings.jwt_secret, b"abdm-hospital-hiu-storage", b"v1")
        prefix = ""
    nonce = secrets.token_bytes(12)
    body = nonce + AESGCM(key).encrypt(nonce, value.encode(), None)
    return prefix + base64.b64encode(body).decode()

class SealingKeyMissing(Exception): pass

def needs_reseal(value: str) -> bool:
    if not settings.record_sealing_key:
        return value.startswith("v2.")
    if not value.startswith("v2."):
        return True
    active_key = _sealing_key(settings.record_sealing_key, b"abdm-hospital-record-sealing", b"v2")
    return value.split(".", 2)[1] != hashlib.sha256(active_key).hexdigest()[:12]

def unseal(value: str) -> str:
    if value.startswith("v2."):
        _, key_id, encoded = value.split(".", 2)
        candidates = [settings.record_sealing_key, *settings.record_sealing_old_key_list]
        for raw in filter(None, candidates):
            key = _sealing_key(raw, b"abdm-hospital-record-sealing", b"v2")
            if hashlib.sha256(key).hexdigest()[:12] == key_id:
                body = base64.b64decode(encoded)
                return AESGCM(key).decrypt(body[:12], body[12:], None).decode()
        raise SealingKeyMissing("No configured key can open this value")
    body = base64.b64decode(value)
    key = _sealing_key(settings.jwt_secret, b"abdm-hospital-hiu-storage", b"v1")
    return AESGCM(key).decrypt(body[:12], body[12:], None).decode()

def can_sign_in(user: User) -> bool:
    if not user.is_active: return False
    if user.hospital_id is None: return user.role_code in {"network_admin", "patient"}
    return bool(user.hospital and user.hospital.is_active)

def permission_set(user: User) -> set[str]: return ROLE_PERMISSIONS.get(user.role_code, set())

def user_view(user: User, db: Session) -> dict:
    from app.models import Doctor
    doctor = db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.is_active.is_(True)))
    return {"id": user.id, "hospital_id": user.hospital_id, "hospital_name": user.hospital.name if user.hospital else None,
            "username": user.username, "full_name": user.full_name, "email": user.email, "phone": user.phone,
            "is_active": user.is_active, "role": user.role_code, "role_name": user.role_name,
            "permissions": sorted(permission_set(user)), "doctor_id": doctor.id if doctor else None,
            "session_idle_minutes": settings.session_idle_minutes}

def create_session(db: Session, user: User) -> tuple[str, UserSession]:
    now = utcnow()
    row = UserSession(id=secrets.token_urlsafe(32), user_id=user.id, created_at=now, last_seen_at=now,
                      expires_at=now + timedelta(minutes=settings.jwt_expire_minutes))
    db.add(row); db.flush()
    token = jwt.encode({"sub": str(user.id), "hid": user.hospital_id, "ver": user.token_version,
                        "sid": row.id, "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)}, settings.jwt_secret, algorithm="HS256")
    return token, row

def _token_response(response: Response, token: str) -> None:
    csrf = secrets.token_urlsafe(24)
    response.set_cookie("abdm_session", token, max_age=settings.jwt_expire_minutes * 60, path="/api", httponly=True,
                        secure=settings.cookie_secure, samesite="strict")
    response.set_cookie("abdm_csrf", csrf, max_age=settings.jwt_expire_minutes * 60, path="/", httponly=False,
                        secure=settings.cookie_secure, samesite="strict")

def get_session_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    token = credentials.credentials if credentials else request.cookies.get("abdm_session")
    if not token: raise HTTPException(401, "Not authenticated or session expired")
    if not credentials and request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.cookies.get("abdm_csrf", "")
        if not csrf or not hmac.compare_digest(csrf, request.headers.get("X-CSRF-Token", "")):
            raise HTTPException(403, "Request blocked (missing security token). Reload the page.")
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "ver", "sid"]})
        user = db.get(User, int(payload["sub"]))
        session = db.get(UserSession, payload["sid"])
        now = utcnow()
        if (not user or not can_sign_in(user) or user.token_version != payload["ver"] or not session or
            payload.get("hid") != user.hospital_id or
            session.user_id != user.id or session.revoked_at or session.expires_at <= now or
            session.last_seen_at + timedelta(minutes=settings.session_idle_minutes) <= now):
            raise ValueError("expired")
        if now - session.last_seen_at >= timedelta(seconds=60): session.last_seen_at = now
        return user
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise HTTPException(401, "Not authenticated or session expired")

def get_current_user(user: User = Depends(get_session_user)) -> User:
    return user

def require(permission: str):
    if permission not in ALL_PERMISSIONS: raise ValueError(f"Unknown permission: {permission}")
    def check(user: User = Depends(get_current_user)) -> User:
        if permission not in permission_set(user): raise HTTPException(403, "You do not have permission to perform this action")
        return user
    return check

def record_failure(db: Session, username: str, ip: str) -> None:
    db.add(LoginFailure(username=username, ip_address=ip)); db.flush()

def login_limited(db: Session, username: str, ip: str) -> bool:
    since = utcnow() - timedelta(minutes=15)
    q = select(func.count(LoginFailure.id)).where(LoginFailure.created_at >= since)
    return (db.scalar(q.where(LoginFailure.username == username, LoginFailure.ip_address == ip)) >= 5 or
            db.scalar(q.where(LoginFailure.ip_address == ip)) >= 20 or db.scalar(q.where(LoginFailure.username == username)) >= 50)

@router.post("/login")
def login(data: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    username = data.username.strip().lower()
    ip = request.client.host if request.client else "unknown"
    if login_limited(db, username, ip): raise HTTPException(429, "Too many failed sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.username == username))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not valid:
        record_failure(db, username, ip); audit(db, user, "auth.login_failed", "user", user.id if user else None, {"reason": "invalid_credentials"}, request); db.commit()
        raise HTTPException(401, "Invalid username or password")
    if not can_sign_in(user):
        audit(db, user, "auth.login_failed", "user", user.id, {"reason": "disabled"}, request); db.commit()
        raise HTTPException(403, "This account is disabled. Contact your hospital administrator.")
    db.execute(delete(LoginFailure).where(LoginFailure.username == username))
    if needs_rehash(user.password_hash): user.password_hash = hash_password(data.password)
    user.last_login_at = utcnow()
    audit(db, user, "auth.login", "user", user.id, {}, request)
    token, _ = create_session(db, user); db.commit(); _token_response(response, token)
    return {"access_token": token, "token_type": "bearer", "user": user_view(user, db)}

@router.get("/me")
def me(user: User = Depends(get_session_user), db: Session = Depends(get_db)): return user_view(user, db)

@router.post("/change-password")
def change_password(data: PasswordChange, request: Request, response: Response, user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash): raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password); revoke_tokens(db, user)
    token, _ = create_session(db, user); audit(db, user, "auth.password_changed", "user", user.id, {}, request)
    db.commit(); _token_response(response, token); return {"access_token": token, "token_type": "bearer"}

@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    token = None
    if request.headers.get("authorization", "").lower().startswith("bearer "):
        token = request.headers["authorization"][7:]
    else:
        token = request.cookies.get("abdm_session")
    if token:
        try:
            sid = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])["sid"]
            row = db.get(UserSession, sid)
            if row: row.revoked_at = utcnow()
        except (jwt.PyJWTError, KeyError): pass
    audit(db, user, "auth.logout", "user", user.id, {}, request)
    db.commit(); response.delete_cookie("abdm_session", path="/api", secure=settings.cookie_secure, httponly=True, samesite="strict"); response.delete_cookie("abdm_csrf", path="/", secure=settings.cookie_secure, samesite="strict")

@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    revoke_tokens(db, user); audit(db, user, "auth.logout_all", "user", user.id, {}, request); db.commit()
    response.delete_cookie("abdm_session", path="/api"); response.delete_cookie("abdm_csrf", path="/")

