from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import AuditLog, Doctor, User, utcnow

def audit(db: Session, user: User | None, action: str, entity_type: str, entity_id=None,
          details: dict | None = None, request: Request | None = None, hospital_id: int | None = None) -> None:
    db.add(AuditLog(hospital_id=hospital_id if hospital_id is not None else (user.hospital_id if user else None),
                    user_id=user.id if user else None, action=action, entity_type=entity_type,
                    entity_id=str(entity_id) if entity_id is not None else None,
                    details=details or {}, ip_address=request.client.host if request and request.client else None))

def get_or_404(db: Session, model, object_id: int, hospital_id: int | None = None):
    obj = db.get(model, object_id)
    if obj is None or (hospital_id is not None and getattr(obj, "hospital_id", None) != hospital_id):
        raise HTTPException(404, f"{model.__name__} not found")
    return obj

def page(query, db: Session, page_number: int = 1, page_size: int = 20, max_page_size: int = 100) -> dict:
    page_number = max(page_number, 1)
    page_size = min(max(page_size, 1), max_page_size)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    items = db.scalars(query.offset((page_number - 1) * page_size).limit(page_size)).all()
    return {"items": items, "total": total, "page": page_number, "page_size": page_size}

def changed_fields(obj, values: dict) -> list[str]:
    changed = []
    for field, value in values.items():
        if getattr(obj, field) != value:
            setattr(obj, field, value)
            changed.append(field)
    return changed

def revoke_tokens(db: Session, user: User) -> None:
    from app.models import UserSession
    user.token_version += 1
    for session in db.scalars(select(UserSession).where(UserSession.user_id == user.id,
                                                        UserSession.revoked_at.is_(None))):
        session.revoked_at = utcnow()

def aware_utc(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat()

def current_doctor(db: Session, user: User) -> Doctor:
    doctor = db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.hospital_id == user.hospital_id,
                                  Doctor.is_active.is_(True)))
    if doctor is None: raise HTTPException(403, "Your account is not linked to an active doctor profile")
    return doctor

def mark_approved(record, user: User) -> None:
    record.status = "approved"
    record.status_reason = None
    record.approved_by_id = user.id
    record.approved_at = utcnow()

def get_in_status(db: Session, model, object_id: int, hospital_id: int, *allowed: str, action: str):
    record = get_or_404(db, model, object_id, hospital_id)
    if record.status not in allowed:
        raise HTTPException(409, f"Cannot {action}: record is {record.status}")
    return record

def name_similarity(first: str, second: str) -> float:
    first_name = " ".join(first.casefold().split())
    second_name = " ".join(second.casefold().split())
    direct = SequenceMatcher(None, first_name, second_name).ratio()
    sorted_tokens = SequenceMatcher(None, " ".join(sorted(first_name.split())),
                                     " ".join(sorted(second_name.split()))).ratio()
    return max(direct, sorted_tokens)

def find_duplicate_patients(db: Session, hospital_id: int, data) -> list[dict]:
    from app.models import Patient
    from sqlalchemy import or_
    filters = [Patient.mobile == data.mobile]
    if data.abha_number: filters.append(Patient.abha_number == data.abha_number)
    if data.abha_address: filters.append(Patient.abha_address == data.abha_address)
    year_of_birth = data.date_of_birth.year if data.date_of_birth else date.today().year - data.age
    filters.append((Patient.gender == data.gender) & (Patient.year_of_birth.between(year_of_birth - 1, year_of_birth + 1)))
    candidates = db.scalars(select(Patient).where(Patient.hospital_id == hospital_id,
                                                   or_(*filters))).all()
    matches = []
    for patient in candidates:
        reasons = []
        exact = False
        if data.abha_number and patient.abha_number == data.abha_number:
            reasons.append("same ABHA number"); exact = True
        if data.abha_address and patient.abha_address == data.abha_address:
            reasons.append("same ABHA address"); exact = True
        similarity = name_similarity(data.full_name, patient.full_name)
        if patient.mobile == data.mobile: reasons.append("same mobile")
        if patient.gender == data.gender and abs(patient.year_of_birth - year_of_birth) <= 1:
            reasons.append("same gender and year of birth")
        if similarity >= 0.85: reasons.append("similar name")
        level = "exact" if exact else "likely" if patient.mobile == data.mobile and similarity >= 0.85 else \
                "possible" if patient.gender == data.gender and abs(patient.year_of_birth - year_of_birth) <= 1 and similarity >= 0.85 else None
        if level:
            matches.append({"id": patient.id, "patient_code": patient.patient_code, "full_name": patient.full_name,
                            "level": level, "reasons": reasons})
    order = {"exact": 0, "likely": 1, "possible": 2}
    return sorted(matches, key=lambda patient: (order[patient["level"]], patient["patient_code"]))
