"""Passwords, sign-in sessions, permissions and sealing of stored health records."""
import base64
import hashlib
import hmac
import secrets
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
from app.models import Doctor, LoginFailure, User, UserSession, utcnow
from app.schemas import LoginInput, PasswordChange
from app.services import audit

router = APIRouter(prefix="/api/auth", tags=["authentication"])
bearer = HTTPBearer(auto_error=False)

ALL_PERMISSIONS = {
    "dashboard:view", "hospital:read", "hospital:update", "staff:read", "staff:manage", "doctor:read",
    "doctor:manage", "patient:read", "patient:create", "patient:update", "abha:verify", "audit:read",
    "clinical:read", "consultation:write", "prescription:write", "document:read", "document:write",
    "document:approve", "fhir:read", "fhir:generate", "hip:read", "hip:manage", "hip:configure", "hiu:read",
    "hiu:request", "hiu:records", "network:manage", "portal:view"}
ROLE_PERMISSIONS = {
    "hospital_admin": ALL_PERMISSIONS - {"network:manage", "portal:view"},
    "doctor": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:create", "clinical:read",
               "consultation:write", "prescription:write", "document:read", "document:write", "document:approve",
               "fhir:read", "fhir:generate", "hiu:read", "hiu:request", "hiu:records"},
    "receptionist": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:create",
                     "patient:update"},
    "health_info_staff": {"dashboard:view", "hospital:read", "doctor:read", "patient:read", "patient:update",
                          "abha:verify", "audit:read", "clinical:read", "document:read", "document:write",
                          "fhir:read", "fhir:generate", "hip:read", "hip:manage", "hiu:read", "hiu:request"},
    "network_admin": {"network:manage"},
    "patient": {"portal:view"},
}
ROLE_NAMES = {"hospital_admin": "Hospital Administrator", "doctor": "Doctor", "receptionist": "Receptionist",
              "health_info_staff": "Authorized Health Information Staff",
              "network_admin": "Network Administrator", "patient": "Patient"}
HOSPITAL_ROLES = {"hospital_admin", "doctor", "receptionist", "health_info_staff"}
SESSION_EXPIRED = "Not authenticated or session expired"
SCRYPT_MAX_MEMORY = 256 * 1024 * 1024


# ---------- Passwords (scrypt) ----------

def validate_password(password: str) -> None:
    has_letter = any(char.isalpha() for char in password)
    has_digit = any(char.isdigit() for char in password)
    if len(password) < 8 or not has_letter or not has_digit:
        raise HTTPException(422, "Password must be at least 8 characters and include a letter and a number")


def hash_password(password: str, n: int | None = None) -> str:
    """Hash a password as scrypt$N$r$p$salt$digest."""
    validate_password(password)
    n = n or settings.password_scrypt_n
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=8, p=1, dklen=32, maxmem=SCRYPT_MAX_MEMORY)
    return f"scrypt${n}$8$1${salt.hex()}${digest.hex()}"


# Unknown usernames are checked against this hash so a failed sign-in always takes the same time.
DUMMY_PASSWORD_HASH = hash_password("UnavailableUserPassword123")


def verify_password(password: str, encoded: str) -> bool:
    parts = encoded.split("$")
    if parts[0] != "scrypt":
        return False
    try:
        if len(parts) == 6:
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            salt, expected = bytes.fromhex(parts[4]), bytes.fromhex(parts[5])
        elif len(parts) == 3:
            # Older hashes stored only salt and digest, using the original cost settings.
            n, r, p = 16384, 8, 1
            salt, expected = bytes.fromhex(parts[1]), bytes.fromhex(parts[2])
        else:
            return False
        actual = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=len(expected),
                                maxmem=SCRYPT_MAX_MEMORY)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def needs_rehash(encoded: str) -> bool:
    """True when a stored hash uses an old format or a weaker cost than configured."""
    parts = encoded.split("$")
    if len(parts) != 6:
        return True
    try:
        return int(parts[1]) < settings.password_scrypt_n or parts[2:4] != ["8", "1"]
    except ValueError:
        return True


# ---------- Sealing stored records (HKDF-SHA256 + AES-GCM) ----------

class SealingKeyMissing(Exception):
    pass


def sealing_key(secret: str, salt: bytes = b"abdm-hospital-record-sealing", info: bytes = b"v2") -> bytes:
    """Derive a 32-byte AES key from a configured secret."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(secret.encode())


def legacy_key() -> bytes:
    # Values sealed before RECORD_SEALING_KEY existed ("v1", no prefix) used a key derived from JWT_SECRET.
    return sealing_key(settings.jwt_secret, b"abdm-hospital-hiu-storage", b"v1")


def key_id(key: bytes) -> str:
    """A short public fingerprint that tells which key sealed a value (supports key rotation)."""
    return hashlib.sha256(key).hexdigest()[:12]


def seal(value: str) -> str:
    """Encrypt text for storage. Format: 'v2.<key id>.<base64(nonce + ciphertext)>'."""
    if settings.record_sealing_key:
        key = sealing_key(settings.record_sealing_key)
        prefix = f"v2.{key_id(key)}."
    else:
        key = legacy_key()
        prefix = ""
    nonce = secrets.token_bytes(12)
    body = nonce + AESGCM(key).encrypt(nonce, value.encode(), None)
    return prefix + base64.b64encode(body).decode()


def open_sealed(key: bytes, encoded: str) -> str:
    body = base64.b64decode(encoded)
    return AESGCM(key).decrypt(body[:12], body[12:], None).decode()


def unseal(value: str) -> str:
    """Decrypt a sealed value with the current key or any configured old key."""
    if not value.startswith("v2."):
        return open_sealed(legacy_key(), value)
    _, wanted_id, encoded = value.split(".", 2)
    for secret in [settings.record_sealing_key] + settings.record_sealing_old_key_list:
        if secret:
            key = sealing_key(secret)
            if key_id(key) == wanted_id:
                return open_sealed(key, encoded)
    raise SealingKeyMissing("No configured key can open this value")


def needs_reseal(value: str) -> bool:
    """True when a value was sealed with a key other than the current one."""
    if not settings.record_sealing_key:
        return value.startswith("v2.")
    if not value.startswith("v2."):
        return True
    return value.split(".", 2)[1] != key_id(sealing_key(settings.record_sealing_key))


# ---------- Sessions, permissions and the current user ----------

def can_sign_in(user: User) -> bool:
    if not user.is_active:
        return False
    if user.hospital_id is None:
        return user.role_code in {"network_admin", "patient"}
    return bool(user.hospital and user.hospital.is_active)


def permission_set(user: User) -> set[str]:
    return ROLE_PERMISSIONS.get(user.role_code, set())


def user_view(user: User, db: Session) -> dict:
    doctor = db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.is_active.is_(True)))
    return {"id": user.id, "hospital_id": user.hospital_id, "hospital_name": user.hospital.name if user.hospital else None,
            "username": user.username, "full_name": user.full_name, "email": user.email, "phone": user.phone,
            "is_active": user.is_active, "role": user.role_code, "role_name": user.role_name,
            "permissions": sorted(permission_set(user)), "doctor_id": doctor.id if doctor else None,
            "session_idle_minutes": settings.session_idle_minutes}


def revoke_tokens(db: Session, user: User) -> None:
    """Sign a user out everywhere: old tokens stop matching token_version and sessions are revoked."""
    user.token_version += 1
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)))
    for session in sessions:
        session.revoked_at = utcnow()


def create_session(db: Session, user: User) -> str:
    """Store a new server-side session and return a signed JWT that points to it."""
    now = utcnow()
    session = UserSession(id=secrets.token_urlsafe(32), user_id=user.id, created_at=now, last_seen_at=now,
                          expires_at=now + timedelta(minutes=settings.jwt_expire_minutes))
    db.add(session)
    db.flush()
    claims = {"sub": str(user.id), "hid": user.hospital_id, "ver": user.token_version, "sid": session.id,
              "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def set_session_cookies(response: Response, token: str) -> None:
    # The session cookie is HttpOnly; the CSRF cookie is readable so the browser can echo it in a header.
    max_age = settings.jwt_expire_minutes * 60
    response.set_cookie("abdm_session", token, max_age=max_age, path="/api", httponly=True,
                        secure=settings.cookie_secure, samesite="strict")
    response.set_cookie("abdm_csrf", secrets.token_urlsafe(24), max_age=max_age, path="/", httponly=False,
                        secure=settings.cookie_secure, samesite="strict")


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie("abdm_session", path="/api", secure=settings.cookie_secure, httponly=True, samesite="strict")
    response.delete_cookie("abdm_csrf", path="/", secure=settings.cookie_secure, samesite="strict")


def read_token(request: Request, credentials: HTTPAuthorizationCredentials | None) -> str | None:
    """A bearer token wins; otherwise use the session cookie."""
    if credentials:
        return credentials.credentials
    return request.cookies.get("abdm_session")


def session_is_active(user: User | None, session: UserSession | None, claims: dict) -> bool:
    if user is None or session is None or not can_sign_in(user):
        return False
    if user.token_version != claims["ver"] or claims.get("hid") != user.hospital_id or session.user_id != user.id:
        return False
    now = utcnow()
    if session.revoked_at or session.expires_at <= now:
        return False
    return session.last_seen_at + timedelta(minutes=settings.session_idle_minutes) > now


def get_session_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> User:
    """FastAPI dependency: return the signed-in user or answer 401."""
    token = read_token(request, credentials)
    if not token:
        raise HTTPException(401, SESSION_EXPIRED)
    # Cookie sessions must echo the CSRF cookie in a header for every state-changing request.
    if not credentials and request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.cookies.get("abdm_csrf", "")
        if not csrf or not hmac.compare_digest(csrf, request.headers.get("X-CSRF-Token", "")):
            raise HTTPException(403, "Request blocked (missing security token). Reload the page.")
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"],
                            options={"require": ["exp", "sub", "ver", "sid"]})
        user = db.get(User, int(claims["sub"]))
        session = db.get(UserSession, claims["sid"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise HTTPException(401, SESSION_EXPIRED)
    if not session_is_active(user, session, claims):
        raise HTTPException(401, SESSION_EXPIRED)
    if utcnow() - session.last_seen_at >= timedelta(seconds=60):
        session.last_seen_at = utcnow()
    return user


def require(permission: str):
    """Build a FastAPI dependency that lets the request through only with the given permission."""
    if permission not in ALL_PERMISSIONS:
        raise ValueError(f"Unknown permission: {permission}")

    def check(user: User = Depends(get_session_user)) -> User:
        if permission not in permission_set(user):
            raise HTTPException(403, "You do not have permission to perform this action")
        return user

    return check


# ---------- Sign-in throttling ----------

def too_many_failures(db: Session, username: str, ip: str) -> bool:
    """Limit failures in the last 15 minutes per username+IP, per IP and per username."""
    recent = select(func.count(LoginFailure.id)).where(LoginFailure.created_at >= utcnow() - timedelta(minutes=15))
    if db.scalar(recent.where(LoginFailure.username == username, LoginFailure.ip_address == ip)) >= 5:
        return True
    if db.scalar(recent.where(LoginFailure.ip_address == ip)) >= 20:
        return True
    return db.scalar(recent.where(LoginFailure.username == username)) >= 50


# ---------- Routes ----------

@router.post("/login")
def login(data: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    username = data.username.strip().lower()
    ip = request.client.host if request.client else "unknown"
    if too_many_failures(db, username, ip):
        raise HTTPException(429, "Too many failed sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.username == username))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not valid:
        db.add(LoginFailure(username=username, ip_address=ip))
        audit(db, user, "auth.login_failed", "user", user.id if user else None, {"reason": "invalid_credentials"}, request)
        db.commit()
        raise HTTPException(401, "Invalid username or password")
    if not can_sign_in(user):
        audit(db, user, "auth.login_failed", "user", user.id, {"reason": "disabled"}, request)
        db.commit()
        raise HTTPException(403, "This account is disabled. Contact your hospital administrator.")
    db.execute(delete(LoginFailure).where(LoginFailure.username == username))
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    user.last_login_at = utcnow()
    audit(db, user, "auth.login", "user", user.id, {}, request)
    token = create_session(db, user)
    db.commit()
    set_session_cookies(response, token)
    return {"access_token": token, "token_type": "bearer", "user": user_view(user, db)}


@router.get("/me")
def me(user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    return user_view(user, db)


@router.post("/change-password")
def change_password(data: PasswordChange, request: Request, response: Response,
                    user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    revoke_tokens(db, user)
    token = create_session(db, user)
    audit(db, user, "auth.password_changed", "user", user.id, {}, request)
    db.commit()
    set_session_cookies(response, token)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
           user: User = Depends(get_session_user), db: Session = Depends(get_db)):
    # get_session_user already verified this token; here we only need its session id.
    claims = jwt.decode(read_token(request, credentials), settings.jwt_secret, algorithms=["HS256"],
                        options={"verify_exp": False})
    session = db.get(UserSession, claims["sid"])
    if session:
        session.revoked_at = utcnow()
    audit(db, user, "auth.logout", "user", user.id, {}, request)
    db.commit()
    clear_session_cookies(response)


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, user: User = Depends(get_session_user),
               db: Session = Depends(get_db)):
    revoke_tokens(db, user)
    audit(db, user, "auth.logout_all", "user", user.id, {}, request)
    db.commit()
    clear_session_cookies(response)
