import re
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import AuditLog, Doctor, Encounter, Hospital, Patient, Role, User, utcnow
from app.schemas import DoctorCreate, DoctorUpdate, HospitalCreate, HospitalAdminUpdate, HospitalUpdate, StaffCreate, StaffUpdate
from app.security import HOSPITAL_ROLES, ROLE_PERMISSIONS, ROLE_NAMES, get_current_user, hash_password, permission_set, require, validate_password
from app.services import audit, aware_utc, changed_fields, get_or_404, page, revoke_tokens

router = APIRouter(tags=["hospital administration"])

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

def local_user(user: User, db: Session) -> Hospital:
    if user.hospital_id is None: raise HTTPException(403, "This account does not belong to a hospital")
    return db.get(Hospital, user.hospital_id)

def reject_null(values: dict, fields: set[str]) -> None:
    if any(field in values and values[field] is None for field in fields):
        raise HTTPException(422, "Required fields cannot be empty")

@router.get("/api/hospital")
def get_hospital(user: User = Depends(require("hospital:read")), db: Session = Depends(get_db)):
    return hospital_data(local_user(user, db))

@router.put("/api/hospital")
def update_hospital(data: HospitalUpdate, request: Request, user: User = Depends(require("hospital:update")), db: Session = Depends(get_db)):
    hospital = local_user(user, db); values = data.model_dump(exclude_unset=True)
    reject_null(values, {"name"})
    for field in ("hfr_id", "abdm_hip_id", "abdm_hiu_id"):
        value = values.get(field)
        if value and db.scalar(select(Hospital.id).where(getattr(Hospital, field) == value, Hospital.id != hospital.id)):
            raise HTTPException(409, f"{field} is already used by another hospital")
    fields = changed_fields(hospital, values)
    audit(db, user, "hospital.update", "hospital", hospital.id, {"fields": fields}, request)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Hospital identifier is already in use")
    return hospital_data(hospital)

@router.get("/api/roles")
def list_roles(user: User = Depends(require("staff:read"))):
    return [{"code": code, "name": ROLE_NAMES[code], "permissions": sorted(ROLE_PERMISSIONS[code])}
            for code in ("hospital_admin", "doctor", "receptionist", "health_info_staff")]

@router.get("/api/staff")
def list_staff(q: str | None = None, role: str | None = None, is_active: bool | None = None,
               page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
               user: User = Depends(require("staff:read")), db: Session = Depends(get_db)):
    query = select(User).where(User.hospital_id == user.hospital_id, User.role.has(Role.code.in_(HOSPITAL_ROLES)))
    if q: query = query.where(or_(User.username.ilike(f"%{q}%"), User.full_name.ilike(f"%{q}%")))
    if role: query = query.where(User.role.has(Role.code == role))
    if is_active is not None: query = query.where(User.is_active == is_active)
    result = page(query.order_by(User.username), db, page_number, page_size)
    result["items"] = [user_data(row) for row in result["items"]]
    return result

@router.get("/api/staff/{user_id}")
def get_staff(user_id: int, user: User = Depends(require("staff:read")), db: Session = Depends(get_db)):
    target = get_or_404(db, User, user_id, user.hospital_id)
    if target.role_code not in HOSPITAL_ROLES: raise HTTPException(404, "Not found")
    return user_data(target)

@router.post("/api/staff", status_code=201)
def create_staff(data: StaffCreate, request: Request, user: User = Depends(require("staff:manage")), db: Session = Depends(get_db)):
    username = data.username.lower(); role_code = data.role
    if role_code not in HOSPITAL_ROLES: raise HTTPException(422, "Select a hospital staff role")
    validate_password(data.password)
    if db.scalar(select(User.id).where(User.username == username)): raise HTTPException(409, "Username is already in use")
    role = db.scalar(select(Role).where(Role.code == role_code))
    target = User(hospital_id=user.hospital_id, role_id=role.id, username=username, password_hash=hash_password(data.password),
                  full_name=data.full_name, email=data.email, phone=data.phone)
    db.add(target); db.flush(); audit(db, user, "staff.create", "user", target.id, {"role": role_code}, request)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Username is already in use")
    return user_data(target)

@router.patch("/api/staff/{user_id}")
def update_staff(user_id: int, data: StaffUpdate, request: Request, user: User = Depends(require("staff:manage")), db: Session = Depends(get_db)):
    target = get_or_404(db, User, user_id, user.hospital_id)
    if target.role_code not in HOSPITAL_ROLES: raise HTTPException(404, "Not found")
    values = data.model_dump(exclude_unset=True); changes = sorted(values)
    reject_null(values, {"full_name", "role", "is_active", "password"})
    if target.id == user.id and (values.get("role", target.role_code) != target.role_code or values.get("is_active") is False):
        raise HTTPException(400, "You cannot change your own role or deactivate yourself")
    if "role" in values:
        if values["role"] not in HOSPITAL_ROLES: raise HTTPException(422, "Select a hospital staff role")
        new_role = values.pop("role")
        if target.role_code != new_role:
            target.role_id = db.scalar(select(Role.id).where(Role.code == new_role))
            revoke_tokens(db, target)
            role_changed = True
        else:
            role_changed = False
    else:
        role_changed = False
    profile_values = {key: values[key] for key in ("full_name", "email", "phone", "is_active") if key in values}
    fields = changed_fields(target, profile_values)
    if "password" in values:
        validate_password(values["password"]); target.password_hash = hash_password(values["password"]); revoke_tokens(db, target)
        values["password"] = "reset"
        fields.append("password")
    if "is_active" in profile_values and profile_values["is_active"] is False: revoke_tokens(db, target)
    if role_changed: fields.append("role")
    audit(db, user, "staff.update", "user", target.id, {"changes": {key: ("reset" if key == "password" else True) for key in fields}}, request)
    db.commit(); return user_data(target)

def check_doctor_link(db: Session, hospital_id: int, user_id: int | None, doctor_id: int | None = None) -> None:
    if user_id is None: return
    user = db.get(User, user_id)
    if not user or user.hospital_id != hospital_id or user.role_code != "doctor": raise HTTPException(422, "Linked login must be a doctor at this hospital")
    existing = db.scalar(select(Doctor).where(Doctor.user_id == user_id, Doctor.id != (doctor_id or 0)))
    if existing: raise HTTPException(409, "This login is already linked to a doctor")

@router.get("/api/doctors")
def list_doctors(q: str | None = None, is_active: bool | None = None, page_number: int = Query(1, alias="page", ge=1),
                 page_size: int = Query(20, ge=1, le=100), user: User = Depends(require("doctor:read")), db: Session = Depends(get_db)):
    query = select(Doctor).where(Doctor.hospital_id == user.hospital_id)
    if q: query = query.where(or_(Doctor.full_name.ilike(f"%{q}%"), Doctor.registration_number.ilike(f"%{q}%"), Doctor.specialization.ilike(f"%{q}%")))
    if is_active is not None: query = query.where(Doctor.is_active == is_active)
    result = page(query.order_by(Doctor.full_name), db, page_number, page_size); result["items"] = [doctor_data(row) for row in result["items"]]; return result

@router.get("/api/doctors/{doctor_id}")
def get_doctor(doctor_id: int, user: User = Depends(require("doctor:read")), db: Session = Depends(get_db)):
    return doctor_data(get_or_404(db, Doctor, doctor_id, user.hospital_id))

@router.post("/api/doctors", status_code=201)
def create_doctor(data: DoctorCreate, request: Request, user: User = Depends(require("doctor:manage")), db: Session = Depends(get_db)):
    check_doctor_link(db, user.hospital_id, data.user_id)
    doctor = Doctor(hospital_id=user.hospital_id, **data.model_dump()); db.add(doctor); db.flush()
    audit(db, user, "doctor.create", "doctor", doctor.id, {"fields": sorted(data.model_fields_set)}, request)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Registration number or login is already linked")
    return doctor_data(doctor)

@router.patch("/api/doctors/{doctor_id}")
def update_doctor(doctor_id: int, data: DoctorUpdate, request: Request, user: User = Depends(require("doctor:manage")), db: Session = Depends(get_db)):
    doctor = get_or_404(db, Doctor, doctor_id, user.hospital_id); values = data.model_dump(exclude_unset=True)
    check_doctor_link(db, user.hospital_id, values.get("user_id", doctor.user_id), doctor.id)
    fields = changed_fields(doctor, values)
    audit(db, user, "doctor.update", "doctor", doctor.id, {"fields": fields}, request)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Registration number or login is already linked")
    return doctor_data(doctor)

def hospital_stats(db: Session, hospital_id: int) -> dict:
    roles = {"hospital_admin", "doctor", "receptionist", "health_info_staff"}
    staff_query = select(func.count(User.id)).where(User.hospital_id == hospital_id, User.role.has(Role.code.in_(roles)))
    doctors = select(func.count(Doctor.id)).where(Doctor.hospital_id == hospital_id)
    admins = select(func.count(User.id)).where(User.hospital_id == hospital_id, User.role.has(Role.code == "hospital_admin"))
    patients = select(func.count(Patient.id)).where(Patient.hospital_id == hospital_id)
    return {"staff": db.scalar(staff_query) or 0, "active_staff": db.scalar(staff_query.where(User.is_active.is_(True))) or 0,
            "doctors": db.scalar(doctors) or 0, "patients": db.scalar(patients) or 0, "shared_records": 0,
            "admins": db.scalar(admins) or 0}

@router.get("/api/network/hospitals")
def network_hospitals(page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                      user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    result = page(select(Hospital).order_by(Hospital.code), db, page_number, page_size)
    result["items"] = [{**hospital_data(h), "stats": hospital_stats(db, h.id)} for h in result["items"]]
    return result

@router.get("/api/network/hospitals/{hospital_id}")
def network_hospital(hospital_id: int, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    h = get_or_404(db, Hospital, hospital_id); return {**hospital_data(h), "stats": hospital_stats(db, h.id)}

@router.post("/api/network/hospitals", status_code=201)
def create_hospital(data: HospitalCreate, request: Request, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    code = data.code.upper()
    if db.scalar(select(Hospital.id).where(Hospital.code == code)): raise HTTPException(409, "Hospital code is already in use")
    hospital = Hospital(**data.model_dump(exclude={"admin"}), code=code, abdm_hip_id=f"SIM_HIP_{code}", abdm_hiu_id=f"SIM_HIU_{code}")
    db.add(hospital); db.flush()
    if data.admin:
        validate_password(data.admin.password)
        username = data.admin.username.lower()
        if db.scalar(select(User.id).where(User.username == username)): raise HTTPException(409, "Username is already in use")
        role_id = db.scalar(select(Role.id).where(Role.code == "hospital_admin"))
        db.add(User(hospital_id=hospital.id, role_id=role_id, username=username, password_hash=hash_password(data.admin.password), full_name=data.admin.full_name))
    audit(db, user, "network.hospital_create", "hospital", hospital.id, {"fields": ["code", "name"]}, request, hospital_id=hospital.id)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Hospital identifier or username is already in use")
    return hospital_data(hospital)

@router.patch("/api/network/hospitals/{hospital_id}")
def update_network_hospital(hospital_id: int, data: HospitalAdminUpdate, request: Request, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    hospital = get_or_404(db, Hospital, hospital_id); values = data.model_dump(exclude_unset=True)
    reject_null(values, {"name", "is_active"})
    for field in ("hfr_id", "abdm_hip_id", "abdm_hiu_id"):
        value = values.get(field)
        if value and db.scalar(select(Hospital.id).where(getattr(Hospital, field) == value, Hospital.id != hospital_id)):
            raise HTTPException(409, f"{field} is already used by another hospital")
    deactivated = values.get("is_active") is False and hospital.is_active
    fields = changed_fields(hospital, values)
    if deactivated:
        for staff in db.scalars(select(User).where(User.hospital_id == hospital_id)): revoke_tokens(db, staff)
    audit(db, user, "network.hospital_update", "hospital", hospital.id, {"fields": fields}, request, hospital_id=hospital_id)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Hospital identifier is already in use")
    return hospital_data(hospital)

@router.get("/api/network/roles")
def network_roles(user: User = Depends(require("network:manage"))): return list_roles_for_network()

def list_roles_for_network() -> list[dict]:
    return [{"code": code, "name": ROLE_NAMES[code], "permissions": sorted(ROLE_PERMISSIONS[code])} for code in ROLE_NAMES]

@router.get("/api/network/hospitals/{hospital_id}/staff")
def network_staff(hospital_id: int, page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                  user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    get_or_404(db, Hospital, hospital_id)
    query = select(User).where(User.hospital_id == hospital_id, User.role.has(Role.code.in_(HOSPITAL_ROLES))).order_by(User.username)
    result = page(query, db, page_number, page_size)
    result["items"] = [user_data(row) for row in result["items"]]
    return result

@router.post("/api/network/hospitals/{hospital_id}/staff", status_code=201)
def network_create_staff(hospital_id: int, data: StaffCreate, request: Request, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    hospital = get_or_404(db, Hospital, hospital_id)
    if data.role not in HOSPITAL_ROLES: raise HTTPException(422, "Select a hospital staff role")
    validate_password(data.password); username = data.username.lower()
    if db.scalar(select(User.id).where(User.username == username)): raise HTTPException(409, "Username is already in use")
    role_id = db.scalar(select(Role.id).where(Role.code == data.role))
    target = User(hospital_id=hospital_id, role_id=role_id, username=username, password_hash=hash_password(data.password), full_name=data.full_name, email=data.email, phone=data.phone)
    db.add(target); db.flush(); audit(db, user, "network.staff_create", "user", target.id, {"role": data.role}, request, hospital_id=hospital_id)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Username is already in use")
    return user_data(target)

@router.patch("/api/network/hospitals/{hospital_id}/staff/{user_id}")
def network_update_staff(hospital_id: int, user_id: int, data: StaffUpdate, request: Request, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    target = get_or_404(db, User, user_id, hospital_id)
    if target.role_code not in HOSPITAL_ROLES: raise HTTPException(404, "Not found")
    values = data.model_dump(exclude_unset=True)
    reject_null(values, {"full_name", "role", "is_active", "password"})
    fields = []
    if "role" in values:
        if values["role"] not in HOSPITAL_ROLES: raise HTTPException(422, "Select a hospital staff role")
        new_role = values.pop("role")
        if target.role_code != new_role:
            target.role_id = db.scalar(select(Role.id).where(Role.code == new_role)); revoke_tokens(db, target)
            fields.append("role")
    profile_values = {key: values[key] for key in ("full_name", "email", "phone", "is_active") if key in values}
    fields.extend(changed_fields(target, profile_values))
    if values.get("is_active") is False: revoke_tokens(db, target)
    if "password" in values:
        validate_password(values.pop("password")); target.password_hash = hash_password(data.password); revoke_tokens(db, target)
        fields.append("password")
    if "is_active" in profile_values and profile_values["is_active"] is False: revoke_tokens(db, target)
    audit(db, user, "network.staff_update", "user", target.id, {"fields": fields}, request, hospital_id=hospital_id)
    db.commit(); return user_data(target)

@router.patch("/api/network/staff/{user_id}")
def network_update_staff_by_id(user_id: int, data: StaffUpdate, request: Request, user: User = Depends(require("network:manage")), db: Session = Depends(get_db)):
    target = get_or_404(db, User, user_id)
    if target.role_code not in HOSPITAL_ROLES: raise HTTPException(404, "Not found")
    return network_update_staff(target.hospital_id, user_id, data, request, user, db)

@router.get("/api/dashboard")
def dashboard(user: User = Depends(require("dashboard:view")), db: Session = Depends(get_db)):
    hospital_id = user.hospital_id
    if hospital_id is None: raise HTTPException(403, "This account does not belong to a hospital")
    staff_query = select(func.count(User.id)).where(User.hospital_id == hospital_id, User.role.has(Role.code.in_(HOSPITAL_ROLES)))
    doctor_count = db.scalar(select(func.count(Doctor.id)).where(Doctor.hospital_id == hospital_id, Doctor.is_active.is_(True))) or 0
    today = utcnow().date()
    patient_query = select(func.count(Patient.id)).where(Patient.hospital_id == hospital_id)
    consultation_query = select(func.count(Encounter.id)).where(Encounter.hospital_id == hospital_id,
                                                                 func.date(Encounter.visit_at) == today.isoformat())
    stats = {"total_patients": db.scalar(patient_query) or 0,
             "patients_today": db.scalar(patient_query.where(func.date(Patient.created_at) == today.isoformat())) or 0,
             "abha_verified_patients": db.scalar(patient_query.where(Patient.abha_verified.is_(True))) or 0,
             "active_doctors": doctor_count,
             "active_staff": db.scalar(staff_query.where(User.is_active.is_(True))) or 0,
             "consultations_today": db.scalar(consultation_query) or 0}
    recent = db.scalars(select(Patient).where(Patient.hospital_id == hospital_id)
                        .order_by(Patient.created_at.desc()).limit(5)).all()
    recent_activity = []
    if "audit:read" in permission_set(user):
        recent_activity = db.scalars(select(AuditLog).where(AuditLog.hospital_id == hospital_id).order_by(AuditLog.created_at.desc()).limit(10)).all()
    return {"stats": stats, "recent_patients": [{"patient_code": row.patient_code, "full_name": row.full_name,
            "gender": row.gender, "created_at": aware_utc(row.created_at)} for row in recent],
            "recent_activity": [audit_data(row) for row in recent_activity]}

def audit_data(row: AuditLog) -> dict:
    return {"id": row.id, "hospital_id": row.hospital_id, "user_id": row.user_id, "user_name": row.user_name,
            "action": row.action, "entity_type": row.entity_type, "entity_id": row.entity_id,
            "details": row.details, "ip_address": row.ip_address, "created_at": aware_utc(row.created_at)}

@router.get("/api/audit-logs")
def audit_logs(action: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
               user_id: int | None = None, page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=200),
               user: User = Depends(require("audit:read")), db: Session = Depends(get_db)):
    query = select(AuditLog).where(AuditLog.hospital_id == user.hospital_id)
    if action: query = query.where(AuditLog.action.startswith(action))
    if entity_type: query = query.where(AuditLog.entity_type == entity_type)
    if entity_id: query = query.where(AuditLog.entity_id == entity_id)
    if user_id: query = query.where(AuditLog.user_id == user_id)
    result = page(query.order_by(AuditLog.created_at.desc()), db, page_number, page_size, 200)
    result["items"] = [audit_data(row) for row in result["items"]]; return result
