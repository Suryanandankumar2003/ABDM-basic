"""Hospital profile, staff, doctors, dashboard, audit log and network administration."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import AuditLog, Doctor, Encounter, Hospital, Patient, Role, User, utcnow
from app.schemas import (DoctorCreate, DoctorUpdate, HospitalAdminUpdate, HospitalCreate, HospitalUpdate,
                         StaffCreate, StaffUpdate)
from app.security import (HOSPITAL_ROLES, ROLE_NAMES, ROLE_PERMISSIONS, hash_password, permission_set, require,
                          revoke_tokens, validate_password)
from app.services import (audit, aware_utc, changed_fields, commit_or_409, get_or_404, hospital_only,
                          page_params, paginate)

router = APIRouter(tags=["hospital administration"])
STAFF_ROLE_ORDER = ["hospital_admin", "doctor", "receptionist", "health_info_staff"]
UNIQUE_HOSPITAL_IDS = ("hfr_id", "abdm_hip_id", "abdm_hiu_id")


# ---------- Response shapes ----------

def user_data(user: User) -> dict:
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role_code,
            "role_name": user.role_name, "email": user.email, "phone": user.phone, "is_active": user.is_active,
            "hospital_id": user.hospital_id}


def doctor_data(doctor: Doctor) -> dict:
    return {"id": doctor.id, "hospital_id": doctor.hospital_id, "user_id": doctor.user_id,
            "username": doctor.username, "full_name": doctor.full_name, "registration_number": doctor.registration_number,
            "hpr_id": doctor.hpr_id, "specialization": doctor.specialization, "qualification": doctor.qualification,
            "department": doctor.department, "phone": doctor.phone, "email": doctor.email,
            "is_active": doctor.is_active, "created_at": aware_utc(doctor.created_at)}


def hospital_data(hospital: Hospital) -> dict:
    return {"id": hospital.id, "code": hospital.code, "name": hospital.name, "hfr_id": hospital.hfr_id,
            "abdm_hip_id": hospital.abdm_hip_id, "abdm_hiu_id": hospital.abdm_hiu_id,
            "facility_type": hospital.facility_type, "address": hospital.address, "city": hospital.city,
            "state": hospital.state, "pincode": hospital.pincode, "phone": hospital.phone, "email": hospital.email,
            "is_active": hospital.is_active, "created_at": aware_utc(hospital.created_at)}


def audit_data(row: AuditLog) -> dict:
    return {"id": row.id, "hospital_id": row.hospital_id, "user_id": row.user_id, "user_name": row.user_name,
            "action": row.action, "entity_type": row.entity_type, "entity_id": row.entity_id,
            "details": row.details, "ip_address": row.ip_address, "created_at": aware_utc(row.created_at)}


def role_list(codes) -> list[dict]:
    return [{"code": code, "name": ROLE_NAMES[code], "permissions": sorted(ROLE_PERMISSIONS[code])} for code in codes]


# ---------- Shared checks ----------

def reject_null(values: dict, fields: set[str]) -> None:
    for field in fields:
        if field in values and values[field] is None:
            raise HTTPException(422, "Required fields cannot be empty")


def check_unique_ids(db: Session, values: dict, hospital_id: int) -> None:
    """HFR, HIP and HIU identifiers must not belong to another hospital."""
    for field in UNIQUE_HOSPITAL_IDS:
        value = values.get(field)
        if not value:
            continue
        column = getattr(Hospital, field)
        if db.scalar(select(Hospital.id).where(column == value, Hospital.id != hospital_id)):
            raise HTTPException(409, f"{field} is already used by another hospital")


def role_id(db: Session, code: str) -> int:
    return db.scalar(select(Role.id).where(Role.code == code))


def check_username_free(db: Session, username: str) -> None:
    if db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(409, "Username is already in use")


def staff_query(hospital_id: int):
    return select(User).where(User.hospital_id == hospital_id, User.role.has(Role.code.in_(HOSPITAL_ROLES)))


def get_staff_member(db: Session, user_id: int, hospital_id: int | None = None) -> User:
    target = get_or_404(db, User, user_id, hospital_id)
    if target.role_code not in HOSPITAL_ROLES:
        raise HTTPException(404, "Not found")
    return target


def create_staff_account(db: Session, actor: User, hospital_id: int, data: StaffCreate,
                         action: str, request: Request) -> dict:
    if data.role not in HOSPITAL_ROLES:
        raise HTTPException(422, "Select a hospital staff role")
    validate_password(data.password)
    username = data.username.lower()
    check_username_free(db, username)
    target = User(hospital_id=hospital_id, role_id=role_id(db, data.role), username=username,
                  password_hash=hash_password(data.password), full_name=data.full_name,
                  email=data.email, phone=data.phone)
    db.add(target)
    db.flush()
    audit(db, actor, action, "user", target.id, {"role": data.role}, request, hospital_id=hospital_id)
    commit_or_409(db, "Username is already in use")
    return user_data(target)


def update_staff_account(db: Session, actor: User, target: User, data: StaffUpdate,
                         action: str, request: Request) -> dict:
    values = data.model_dump(exclude_unset=True)
    reject_null(values, {"full_name", "role", "is_active", "password"})
    new_role = values.get("role", target.role_code)
    if target.id == actor.id and (new_role != target.role_code or values.get("is_active") is False):
        raise HTTPException(400, "You cannot change your own role or deactivate yourself")
    if new_role not in HOSPITAL_ROLES:
        raise HTTPException(422, "Select a hospital staff role")
    fields = []
    if new_role != target.role_code:
        target.role_id = role_id(db, new_role)
        fields.append("role")
    profile = {}
    for key in ("full_name", "email", "phone", "is_active"):
        if key in values:
            profile[key] = values[key]
    fields += changed_fields(target, profile)
    if "password" in values:
        target.password_hash = hash_password(values["password"])
        fields.append("password")
    # A new role, a password reset or deactivation signs the person out everywhere.
    if "role" in fields or "password" in fields or values.get("is_active") is False:
        revoke_tokens(db, target)
    audit(db, actor, action, "user", target.id, {"fields": fields}, request, hospital_id=target.hospital_id)
    db.commit()
    return user_data(target)


def check_doctor_login(db: Session, hospital_id: int, user_id: int | None, doctor_id: int = 0) -> None:
    """A doctor profile may be linked to one doctor login from the same hospital."""
    if user_id is None:
        return
    user = db.get(User, user_id)
    if not user or user.hospital_id != hospital_id or user.role_code != "doctor":
        raise HTTPException(422, "Linked login must be a doctor at this hospital")
    if db.scalar(select(Doctor).where(Doctor.user_id == user_id, Doctor.id != doctor_id)):
        raise HTTPException(409, "This login is already linked to a doctor")


def count(db: Session, query) -> int:
    return db.scalar(query) or 0


def hospital_stats(db: Session, hospital_id: int) -> dict:
    staff = select(func.count(User.id)).where(User.hospital_id == hospital_id,
                                              User.role.has(Role.code.in_(HOSPITAL_ROLES)))
    admins = select(func.count(User.id)).where(User.hospital_id == hospital_id,
                                               User.role.has(Role.code == "hospital_admin"))
    return {"staff": count(db, staff), "active_staff": count(db, staff.where(User.is_active.is_(True))),
            "doctors": count(db, select(func.count(Doctor.id)).where(Doctor.hospital_id == hospital_id)),
            "patients": count(db, select(func.count(Patient.id)).where(Patient.hospital_id == hospital_id)),
            "shared_records": 0, "admins": count(db, admins)}


# ---------- Own hospital ----------

@router.get("/api/hospital")
def get_hospital(user: User = Depends(require("hospital:read")), db: Session = Depends(get_db)):
    return hospital_data(db.get(Hospital, hospital_only(user)))


@router.put("/api/hospital")
def update_hospital(data: HospitalUpdate, request: Request, user: User = Depends(require("hospital:update")),
                    db: Session = Depends(get_db)):
    hospital = db.get(Hospital, hospital_only(user))
    values = data.model_dump(exclude_unset=True)
    reject_null(values, {"name"})
    check_unique_ids(db, values, hospital.id)
    fields = changed_fields(hospital, values)
    audit(db, user, "hospital.update", "hospital", hospital.id, {"fields": fields}, request)
    commit_or_409(db, "Hospital identifier is already in use")
    return hospital_data(hospital)


@router.get("/api/roles")
def list_roles(user: User = Depends(require("staff:read"))):
    return role_list(STAFF_ROLE_ORDER)


@router.get("/api/staff")
def list_staff(q: str | None = None, role: str | None = None, is_active: bool | None = None,
               paging: tuple = Depends(page_params), user: User = Depends(require("staff:read")),
               db: Session = Depends(get_db)):
    query = staff_query(user.hospital_id)
    if q:
        query = query.where(or_(User.username.ilike(f"%{q}%"), User.full_name.ilike(f"%{q}%")))
    if role:
        query = query.where(User.role.has(Role.code == role))
    if is_active is not None:
        query = query.where(User.is_active == is_active)
    return paginate(db, query.order_by(User.username), paging, user_data)


@router.get("/api/staff/{user_id}")
def get_staff(user_id: int, user: User = Depends(require("staff:read")), db: Session = Depends(get_db)):
    return user_data(get_staff_member(db, user_id, user.hospital_id))


@router.post("/api/staff", status_code=201)
def create_staff(data: StaffCreate, request: Request, user: User = Depends(require("staff:manage")),
                 db: Session = Depends(get_db)):
    return create_staff_account(db, user, user.hospital_id, data, "staff.create", request)


@router.patch("/api/staff/{user_id}")
def update_staff(user_id: int, data: StaffUpdate, request: Request, user: User = Depends(require("staff:manage")),
                 db: Session = Depends(get_db)):
    target = get_staff_member(db, user_id, user.hospital_id)
    return update_staff_account(db, user, target, data, "staff.update", request)


@router.get("/api/doctors")
def list_doctors(q: str | None = None, is_active: bool | None = None, paging: tuple = Depends(page_params),
                 user: User = Depends(require("doctor:read")), db: Session = Depends(get_db)):
    query = select(Doctor).where(Doctor.hospital_id == user.hospital_id)
    if q:
        query = query.where(or_(Doctor.full_name.ilike(f"%{q}%"), Doctor.registration_number.ilike(f"%{q}%"),
                                Doctor.specialization.ilike(f"%{q}%")))
    if is_active is not None:
        query = query.where(Doctor.is_active == is_active)
    return paginate(db, query.order_by(Doctor.full_name), paging, doctor_data)


@router.get("/api/doctors/{doctor_id}")
def get_doctor(doctor_id: int, user: User = Depends(require("doctor:read")), db: Session = Depends(get_db)):
    return doctor_data(get_or_404(db, Doctor, doctor_id, user.hospital_id))


@router.post("/api/doctors", status_code=201)
def create_doctor(data: DoctorCreate, request: Request, user: User = Depends(require("doctor:manage")),
                  db: Session = Depends(get_db)):
    check_doctor_login(db, user.hospital_id, data.user_id)
    doctor = Doctor(hospital_id=user.hospital_id, **data.model_dump())
    db.add(doctor)
    db.flush()
    audit(db, user, "doctor.create", "doctor", doctor.id, {"fields": sorted(data.model_fields_set)}, request)
    commit_or_409(db, "Registration number or login is already linked")
    return doctor_data(doctor)


@router.patch("/api/doctors/{doctor_id}")
def update_doctor(doctor_id: int, data: DoctorUpdate, request: Request, user: User = Depends(require("doctor:manage")),
                  db: Session = Depends(get_db)):
    doctor = get_or_404(db, Doctor, doctor_id, user.hospital_id)
    values = data.model_dump(exclude_unset=True)
    check_doctor_login(db, user.hospital_id, values.get("user_id", doctor.user_id), doctor.id)
    fields = changed_fields(doctor, values)
    audit(db, user, "doctor.update", "doctor", doctor.id, {"fields": fields}, request)
    commit_or_409(db, "Registration number or login is already linked")
    return doctor_data(doctor)


@router.get("/api/dashboard")
def dashboard(user: User = Depends(require("dashboard:view")), db: Session = Depends(get_db)):
    hospital_id = hospital_only(user)
    today = utcnow().date().isoformat()
    patients = select(func.count(Patient.id)).where(Patient.hospital_id == hospital_id)
    active_staff = select(func.count(User.id)).where(User.hospital_id == hospital_id, User.is_active.is_(True),
                                                     User.role.has(Role.code.in_(HOSPITAL_ROLES)))
    active_doctors = select(func.count(Doctor.id)).where(Doctor.hospital_id == hospital_id, Doctor.is_active.is_(True))
    consultations_today = select(func.count(Encounter.id)).where(Encounter.hospital_id == hospital_id,
                                                                 func.date(Encounter.visit_at) == today)
    stats = {"total_patients": count(db, patients),
             "patients_today": count(db, patients.where(func.date(Patient.created_at) == today)),
             "abha_verified_patients": count(db, patients.where(Patient.abha_verified.is_(True))),
             "active_doctors": count(db, active_doctors),
             "active_staff": count(db, active_staff),
             "consultations_today": count(db, consultations_today)}
    recent = db.scalars(select(Patient).where(Patient.hospital_id == hospital_id)
                        .order_by(Patient.created_at.desc()).limit(5)).all()
    recent_patients = []
    for patient in recent:
        recent_patients.append({"patient_code": patient.patient_code, "full_name": patient.full_name,
                                "gender": patient.gender, "created_at": aware_utc(patient.created_at)})
    recent_activity = []
    if "audit:read" in permission_set(user):
        rows = db.scalars(select(AuditLog).where(AuditLog.hospital_id == hospital_id)
                          .order_by(AuditLog.created_at.desc()).limit(10)).all()
        recent_activity = [audit_data(row) for row in rows]
    return {"stats": stats, "recent_patients": recent_patients, "recent_activity": recent_activity}


@router.get("/api/audit-logs")
def audit_logs(action: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
               user_id: int | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
               user: User = Depends(require("audit:read")), db: Session = Depends(get_db)):
    query = select(AuditLog).where(AuditLog.hospital_id == user.hospital_id)
    if action:
        query = query.where(AuditLog.action.startswith(action))
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditLog.entity_id == entity_id)
    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    return paginate(db, query.order_by(AuditLog.created_at.desc()), (page, page_size), audit_data)


# ---------- Network administration (all hospitals) ----------

def network_hospital_data(db: Session, hospital: Hospital) -> dict:
    result = hospital_data(hospital)
    result["stats"] = hospital_stats(db, hospital.id)
    return result


@router.get("/api/network/hospitals")
def network_hospitals(paging: tuple = Depends(page_params), user: User = Depends(require("network:manage")),
                      db: Session = Depends(get_db)):
    result = paginate(db, select(Hospital).order_by(Hospital.code), paging, hospital_data)
    for item in result["items"]:
        item["stats"] = hospital_stats(db, item["id"])
    return result


@router.get("/api/network/hospitals/{hospital_id}")
def network_hospital(hospital_id: int, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    return network_hospital_data(db, get_or_404(db, Hospital, hospital_id))


@router.post("/api/network/hospitals", status_code=201)
def create_hospital(data: HospitalCreate, request: Request, user: User = Depends(require("network:manage")),
                    db: Session = Depends(get_db)):
    code = data.code.upper()
    if db.scalar(select(Hospital.id).where(Hospital.code == code)):
        raise HTTPException(409, "Hospital code is already in use")
    hospital = Hospital(**data.model_dump(exclude={"admin"}), code=code,
                        abdm_hip_id=f"SIM_HIP_{code}", abdm_hiu_id=f"SIM_HIU_{code}")
    db.add(hospital)
    db.flush()
    if data.admin:
        validate_password(data.admin.password)
        username = data.admin.username.lower()
        check_username_free(db, username)
        db.add(User(hospital_id=hospital.id, role_id=role_id(db, "hospital_admin"), username=username,
                    password_hash=hash_password(data.admin.password), full_name=data.admin.full_name))
    audit(db, user, "network.hospital_create", "hospital", hospital.id, {"fields": ["code", "name"]}, request,
          hospital_id=hospital.id)
    commit_or_409(db, "Hospital identifier or username is already in use")
    return hospital_data(hospital)


@router.patch("/api/network/hospitals/{hospital_id}")
def update_network_hospital(hospital_id: int, data: HospitalAdminUpdate, request: Request,
                            user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    hospital = get_or_404(db, Hospital, hospital_id)
    values = data.model_dump(exclude_unset=True)
    reject_null(values, {"name", "is_active"})
    check_unique_ids(db, values, hospital_id)
    deactivated = values.get("is_active") is False and hospital.is_active
    fields = changed_fields(hospital, values)
    if deactivated:
        for staff in db.scalars(select(User).where(User.hospital_id == hospital_id)):
            revoke_tokens(db, staff)
    audit(db, user, "network.hospital_update", "hospital", hospital.id, {"fields": fields}, request,
          hospital_id=hospital_id)
    commit_or_409(db, "Hospital identifier is already in use")
    return hospital_data(hospital)


@router.get("/api/network/roles")
def network_roles(user: User = Depends(require("network:manage"))):
    return role_list(ROLE_NAMES)


@router.get("/api/network/hospitals/{hospital_id}/staff")
def network_staff(hospital_id: int, paging: tuple = Depends(page_params),
                  user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    get_or_404(db, Hospital, hospital_id)
    return paginate(db, staff_query(hospital_id).order_by(User.username), paging, user_data)


@router.post("/api/network/hospitals/{hospital_id}/staff", status_code=201)
def network_create_staff(hospital_id: int, data: StaffCreate, request: Request,
                         user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    get_or_404(db, Hospital, hospital_id)
    return create_staff_account(db, user, hospital_id, data, "network.staff_create", request)


@router.patch("/api/network/hospitals/{hospital_id}/staff/{user_id}")
def network_update_staff(hospital_id: int, user_id: int, data: StaffUpdate, request: Request,
                         user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    target = get_staff_member(db, user_id, hospital_id)
    return update_staff_account(db, user, target, data, "network.staff_update", request)


@router.patch("/api/network/staff/{user_id}")
def network_update_staff_by_id(user_id: int, data: StaffUpdate, request: Request,
                               user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    target = get_staff_member(db, user_id)
    return update_staff_account(db, user, target, data, "network.staff_update", request)
