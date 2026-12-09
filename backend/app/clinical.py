"""Patients, duplicate detection, ABHA verification, consultations, prescriptions and medical history."""
from datetime import date, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload
from app.database import get_db
from app.models import (ABHAProfileRequest, Condition, Encounter, Hospital, Patient, Prescription,
                        PrescriptionItem, User, utcnow)
from app.schemas import (FREQUENCIES, ROUTES, VITAL_SIGNS, AbhaVerify, ConditionStatus, ConsultationCreate,
                         ConsultationUpdate, PatientCreate, PatientUpdate, PrescriptionCreate, PrescriptionUpdate,
                         ReasonInput)
from app.security import get_session_user, require
from app.services import (audit, aware_utc, changed_fields, commit_or_409, current_doctor, get_in_status,
                          get_or_404, hospital_only, mark_approved, name_similarity, page_params, paginate)


def hospital_user(user: User = Depends(get_session_user)) -> User:
    hospital_only(user)
    return user


router = APIRouter(tags=["patients and clinical workflow"], dependencies=[Depends(hospital_user)])
ABHA_IN_USE = "ABHA number or address is already registered at this hospital"
DUPLICATE_ORDER = {"exact": 0, "likely": 1, "possible": 2}


# ---------- Response shapes ----------

def patient_data(patient: Patient) -> dict:
    return {"id": patient.id, "hospital_id": patient.hospital_id, "patient_code": patient.patient_code,
            "full_name": patient.full_name, "date_of_birth": patient.date_of_birth,
            "year_of_birth": patient.year_of_birth, "gender": patient.gender, "mobile": patient.mobile,
            "email": patient.email, "address_line": patient.address_line, "city": patient.city,
            "state": patient.state, "pincode": patient.pincode, "abha_number": patient.abha_number,
            "abha_address": patient.abha_address, "abha_verified": patient.abha_verified,
            "abha_verified_at": aware_utc(patient.abha_verified_at),
            "abha_verified_by_id": patient.abha_verified_by_id, "abha_verified_by_name": patient.abha_verified_by_name,
            "abha_verification_method": patient.abha_verification_method,
            "emergency_contact_name": patient.emergency_contact_name,
            "emergency_contact_phone": patient.emergency_contact_phone,
            "emergency_contact_relation": patient.emergency_contact_relation,
            "registered_by_id": patient.registered_by_id, "registered_by_name": patient.registered_by_name,
            "created_at": aware_utc(patient.created_at), "updated_at": aware_utc(patient.updated_at)}


def condition_data(condition: Condition) -> dict:
    return {"id": condition.id, "display": condition.display, "code": condition.code,
            "clinical_status": condition.clinical_status, "verification_status": condition.verification_status,
            "onset_date": condition.onset_date, "note": condition.note}


def workflow_data(record) -> dict:
    """Status and approval fields shared by consultations and prescriptions."""
    return {"status": record.status, "status_reason": record.status_reason,
            "created_by_id": record.created_by_id, "created_by_name": record.created_by_name,
            "approved_by_id": record.approved_by_id, "approved_by_name": record.approved_by_name,
            "approved_at": aware_utc(record.approved_at),
            "created_at": aware_utc(record.created_at), "updated_at": aware_utc(record.updated_at)}


def encounter_data(encounter: Encounter) -> dict:
    result = {"id": encounter.id, "hospital_id": encounter.hospital_id, "patient_id": encounter.patient_id,
              "patient_name": encounter.patient.full_name, "patient_code": encounter.patient.patient_code,
              "doctor_id": encounter.doctor_id, "doctor_name": encounter.doctor.full_name,
              "visit_at": aware_utc(encounter.visit_at), "chief_complaint": encounter.chief_complaint,
              "history_present_illness": encounter.history_present_illness,
              "clinical_findings": encounter.clinical_findings, "vitals": encounter.vitals or {},
              "diagnoses": [condition_data(condition) for condition in encounter.conditions],
              "treatment_plan": encounter.treatment_plan, "follow_up_instructions": encounter.follow_up_instructions,
              "follow_up_date": encounter.follow_up_date, "doctor_notes": encounter.doctor_notes}
    result.update(workflow_data(encounter))
    return result


def prescription_data(prescription: Prescription) -> dict:
    items = []
    for item in prescription.items:
        items.append({"id": item.id, "medicine_name": item.medicine_name, "dosage": item.dosage,
                      "route": item.route, "frequency": item.frequency, "duration_days": item.duration_days,
                      "quantity": item.quantity, "instructions": item.instructions})
    result = {"id": prescription.id, "hospital_id": prescription.hospital_id, "patient_id": prescription.patient_id,
              "patient_name": prescription.patient.full_name, "encounter_id": prescription.encounter_id,
              "doctor_id": prescription.doctor_id, "doctor_name": prescription.doctor.full_name,
              "prescription_date": prescription.prescription_date, "notes": prescription.notes, "items": items}
    result.update(workflow_data(prescription))
    return result


# ---------- Patient helpers ----------

def birth_year(data: PatientCreate) -> int:
    if data.date_of_birth:
        return data.date_of_birth.year
    return date.today().year - data.age


def find_duplicate_patients(db: Session, hospital_id: int, data: PatientCreate) -> list[dict]:
    """Find registered patients that look like the new one.

    exact:    same ABHA number or ABHA address (cannot be overridden)
    likely:   same mobile and a similar name
    possible: same gender, birth year within one year and a similar name
    """
    year = birth_year(data)
    filters = [Patient.mobile == data.mobile,
               (Patient.gender == data.gender) & Patient.year_of_birth.between(year - 1, year + 1)]
    if data.abha_number:
        filters.append(Patient.abha_number == data.abha_number)
    if data.abha_address:
        filters.append(Patient.abha_address == data.abha_address)
    candidates = db.scalars(select(Patient).where(Patient.hospital_id == hospital_id, or_(*filters))).all()
    matches = []
    for patient in candidates:
        same_abha_number = bool(data.abha_number) and patient.abha_number == data.abha_number
        same_abha_address = bool(data.abha_address) and patient.abha_address == data.abha_address
        same_mobile = patient.mobile == data.mobile
        same_birth = patient.gender == data.gender and abs(patient.year_of_birth - year) <= 1
        similar_name = name_similarity(data.full_name, patient.full_name) >= 0.85
        reasons = []
        if same_abha_number:
            reasons.append("same ABHA number")
        if same_abha_address:
            reasons.append("same ABHA address")
        if same_mobile:
            reasons.append("same mobile")
        if same_birth:
            reasons.append("same gender and year of birth")
        if similar_name:
            reasons.append("similar name")
        if same_abha_number or same_abha_address:
            level = "exact"
        elif same_mobile and similar_name:
            level = "likely"
        elif same_birth and similar_name:
            level = "possible"
        else:
            continue
        matches.append({"id": patient.id, "patient_code": patient.patient_code, "full_name": patient.full_name,
                        "level": level, "reasons": reasons})
    matches.sort(key=lambda match: (DUPLICATE_ORDER[match["level"]], match["patient_code"]))
    return matches


def require_birth_info(data: PatientCreate) -> None:
    if data.date_of_birth is None and data.age is None:
        raise HTTPException(422, "Enter date of birth or age")


def set_abha_verified(patient: Patient, user: User | None, method: str | None) -> None:
    """Mark the patient's ABHA as verified by user with method, or clear the verification when user is None."""
    patient.abha_verified = user is not None
    patient.abha_verified_at = utcnow() if user else None
    patient.abha_verified_by_id = user.id if user else None
    patient.abha_verification_method = method if user else None


def check_profile_share(db: Session, request_id: int, hospital_id: int, data: PatientCreate) -> ABHAProfileRequest:
    """A registration that uses a patient's ABHA profile share must match the shared identifiers."""
    profile_request = get_or_404(db, ABHAProfileRequest, request_id, hospital_id)
    if profile_request.status != "approved" or profile_request.expires_at <= utcnow():
        raise HTTPException(409, "The patient's ABHA profile share is unavailable or expired")
    profile = profile_request.profile
    if data.abha_address != profile["abha_address"] or data.abha_number != profile["abha_number"]:
        raise HTTPException(422, "ABHA number and address must match the patient's shared profile")
    return profile_request


# ---------- Consultation and prescription helpers ----------

def own_record(db: Session, user: User, model, record_id: int, allowed: set[str], action: str, message: str):
    """Load a consultation or prescription in an allowed status that belongs to the signed-in doctor."""
    doctor = current_doctor(db, user)
    record = get_in_status(db, model, record_id, user.hospital_id, allowed, action)
    if record.doctor_id != doctor.id:
        raise HTTPException(403, message)
    return record


def check_draft_access(user: User, record, label: str) -> None:
    """Doctors may read approved records and their own drafts, but not another doctor's drafts."""
    if user.role_code == "doctor" and record.status != "approved" and record.doctor.user_id != user.id:
        raise HTTPException(403, f"You cannot view another doctor's draft {label}")


def new_items(data: PrescriptionUpdate) -> list[PrescriptionItem]:
    return [PrescriptionItem(**item.model_dump()) for item in data.items]


# ---------- Patient routes ----------

@router.get("/api/terminology")
def terminology(user: User = Depends(require("clinical:read"))):
    return {"routes": ROUTES, "frequencies": FREQUENCIES, "vital_signs": VITAL_SIGNS}


@router.get("/api/patients")
def list_patients(q: str | None = None, abha_verified: bool | None = None, paging: tuple = Depends(page_params),
                  user: User = Depends(require("patient:read")), db: Session = Depends(get_db)):
    query = select(Patient).where(Patient.hospital_id == user.hospital_id)
    if abha_verified is not None:
        query = query.where(Patient.abha_verified == abha_verified)
    if q:
        term = q.strip()
        digits = "".join(char for char in term if char.isdigit())
        conditions = [Patient.full_name.ilike(f"%{term}%"), Patient.patient_code.ilike(f"%{term}%")]
        if len(digits) >= 4:
            conditions.append(Patient.mobile.ilike(f"%{digits}%"))
        # ABHA identifiers only find patients whose ABHA has been verified.
        if len(digits) == 14:
            conditions.append(Patient.abha_verified.is_(True) & (Patient.abha_number == digits))
        if "@" in term:
            conditions.append(Patient.abha_verified.is_(True) & Patient.abha_address.ilike(f"%{term.lower()}%"))
        query = query.where(or_(*conditions))
    query = query.order_by(Patient.created_at.desc(), Patient.id.desc())
    return paginate(db, query, paging, patient_data)


@router.post("/api/patients/duplicate-check")
def duplicate_check(data: PatientCreate, user: User = Depends(require("patient:create")), db: Session = Depends(get_db)):
    require_birth_info(data)
    return {"duplicates": find_duplicate_patients(db, user.hospital_id, data)}


@router.post("/api/patients", status_code=201)
def create_patient(data: PatientCreate, request: Request, user: User = Depends(require("patient:create")),
                   db: Session = Depends(get_db)):
    require_birth_info(data)
    profile_request = None
    if data.abha_profile_request_id:
        profile_request = check_profile_share(db, data.abha_profile_request_id, user.hospital_id, data)
    duplicates = find_duplicate_patients(db, user.hospital_id, data)
    exact = [row for row in duplicates if row["level"] == "exact"]
    if exact:
        raise HTTPException(409, {"message": "An exact duplicate patient already exists", "duplicates": exact})
    if duplicates and not data.confirm_not_duplicate:
        raise HTTPException(409, {"message": "Review possible duplicate patients before registering",
                                  "duplicates": duplicates})
    values = data.model_dump(exclude_unset=True, exclude={"age", "confirm_not_duplicate", "abha_profile_request_id"})
    patient = Patient(hospital_id=user.hospital_id, patient_code="pending", registered_by_id=user.id,
                      year_of_birth=birth_year(data), **values)
    if profile_request:
        set_abha_verified(patient, user, "abdm_profile_app")
    db.add(patient)
    db.flush()
    patient.patient_code = f"{db.get(Hospital, user.hospital_id).code}-{patient.id:06d}"
    if profile_request:
        profile_request.status = "used"
        profile_request.used_by_patient_id = patient.id
    audit(db, user, "patient.create", "patient", patient.id,
          {"patient_code": patient.patient_code,
           "overridden_duplicates": [row["patient_code"] for row in duplicates]}, request)
    commit_or_409(db, ABHA_IN_USE)
    db.refresh(patient)
    return patient_data(patient)


@router.get("/api/patients/{patient_id}")
def get_patient(patient_id: int, request: Request, user: User = Depends(require("patient:read")),
                db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    audit(db, user, "patient.view", "patient", patient.id, {}, request)
    db.commit()
    return patient_data(patient)


@router.patch("/api/patients/{patient_id}")
def update_patient(patient_id: int, data: PatientUpdate, request: Request,
                   user: User = Depends(require("patient:update")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    values = data.model_dump(exclude_unset=True, exclude={"age", "confirm_not_duplicate", "abha_profile_request_id"})
    if values.get("date_of_birth"):
        values["year_of_birth"] = values["date_of_birth"].year
    elif "age" in data.model_fields_set and data.age is not None:
        values["year_of_birth"] = date.today().year - data.age
    # Changing an ABHA identifier removes the old verification.
    for field in ("abha_number", "abha_address"):
        if field in values and values[field] != getattr(patient, field):
            values.update(abha_verified=False, abha_verified_at=None, abha_verified_by_id=None,
                          abha_verification_method=None)
    fields = changed_fields(patient, values)
    if "age" in data.model_fields_set and "year_of_birth" in values:
        fields.append("year_of_birth")
    if fields:
        audit(db, user, "patient.update", "patient", patient.id, {"fields": fields}, request)
        commit_or_409(db, ABHA_IN_USE)
        db.refresh(patient)
    return patient_data(patient)


@router.post("/api/patients/{patient_id}/abha/verify")
def verify_abha(patient_id: int, data: AbhaVerify, request: Request,
                user: User = Depends(require("abha:verify")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    if not patient.abha_number and not patient.abha_address:
        raise HTTPException(422, "Add an ABHA number or address before verification")
    set_abha_verified(patient, user, data.method)
    audit(db, user, "patient.abha_verified", "patient", patient.id, {"method": data.method}, request)
    commit_or_409(db, ABHA_IN_USE)
    return patient_data(patient)


@router.delete("/api/patients/{patient_id}/abha/verify")
def unverify_abha(patient_id: int, request: Request, user: User = Depends(require("abha:verify")),
                  db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    set_abha_verified(patient, None, None)
    audit(db, user, "patient.abha_unverified", "patient", patient.id, {}, request)
    db.commit()
    return patient_data(patient)


@router.get("/api/patients/{patient_id}/history")
def patient_history(patient_id: int, request: Request, user: User = Depends(require("clinical:read")),
                    db: Session = Depends(get_db)):
    """Approved consultations and prescriptions only; drafts never appear in the medical history."""
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    encounters = db.scalars(
        select(Encounter)
        .options(selectinload(Encounter.conditions), selectinload(Encounter.patient), selectinload(Encounter.doctor))
        .where(Encounter.hospital_id == user.hospital_id, Encounter.patient_id == patient_id,
               Encounter.status == "approved")
        .order_by(Encounter.visit_at.desc())).all()
    prescriptions = db.scalars(
        select(Prescription)
        .options(selectinload(Prescription.items), selectinload(Prescription.patient),
                 selectinload(Prescription.doctor))
        .where(Prescription.hospital_id == user.hospital_id, Prescription.patient_id == patient_id,
               Prescription.status == "approved")
        .order_by(Prescription.prescription_date.desc())).all()
    active_conditions = []
    for encounter in encounters:
        for condition in encounter.conditions:
            if condition.clinical_status in {"active", "recurrence"}:
                active_conditions.append(condition_data(condition))
    audit(db, user, "patient.history_view", "patient", patient.id, {}, request)
    db.commit()
    return {"patient": patient_data(patient), "active_conditions": active_conditions,
            "consultations": [encounter_data(row) for row in encounters],
            "prescriptions": [prescription_data(row) for row in prescriptions]}


# ---------- Consultations ----------

@router.get("/api/consultations")
def list_consultations(patient_id: int | None = None, doctor_id: int | None = None, status: str | None = None,
                       paging: tuple = Depends(page_params), user: User = Depends(require("clinical:read")),
                       db: Session = Depends(get_db)):
    query = (select(Encounter)
             .options(selectinload(Encounter.conditions), selectinload(Encounter.patient), selectinload(Encounter.doctor))
             .where(Encounter.hospital_id == user.hospital_id))
    if patient_id:
        query = query.where(Encounter.patient_id == patient_id)
    if doctor_id:
        query = query.where(Encounter.doctor_id == doctor_id)
    if status:
        query = query.where(Encounter.status == status)
    if user.role_code == "doctor":
        doctor = current_doctor(db, user)
        query = query.where(or_(Encounter.doctor_id == doctor.id, Encounter.status == "approved"))
    return paginate(db, query.order_by(Encounter.visit_at.desc()), paging, encounter_data)


@router.post("/api/consultations", status_code=201)
def create_consultation(data: ConsultationCreate, request: Request, user: User = Depends(require("consultation:write")),
                        db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    patient = get_or_404(db, Patient, data.patient_id, user.hospital_id)
    visit_at = data.visit_at or utcnow()
    if visit_at.tzinfo:
        visit_at = visit_at.astimezone(timezone.utc).replace(tzinfo=None)
    encounter = Encounter(hospital_id=user.hospital_id, patient_id=patient.id, doctor_id=doctor.id,
                          created_by_id=user.id, visit_at=visit_at)
    db.add(encounter)
    db.flush()
    audit(db, user, "consultation.create", "encounter", encounter.id, {}, request)
    db.commit()
    db.refresh(encounter)
    return encounter_data(encounter)


@router.get("/api/consultations/{encounter_id}")
def get_consultation(encounter_id: int, request: Request, user: User = Depends(require("clinical:read")),
                     db: Session = Depends(get_db)):
    encounter = get_or_404(db, Encounter, encounter_id, user.hospital_id)
    check_draft_access(user, encounter, "consultation")
    audit(db, user, "consultation.view", "encounter", encounter.id, {}, request)
    db.commit()
    return encounter_data(encounter)


@router.put("/api/consultations/{encounter_id}")
def update_consultation(encounter_id: int, data: ConsultationUpdate, request: Request,
                        user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    encounter = own_record(db, user, Encounter, encounter_id, {"draft"}, "edit",
                           "Only the consultation's doctor can edit it")
    values = data.model_dump(exclude_unset=True)
    diagnoses = values.pop("diagnoses", None)
    if "vitals" in values and values["vitals"] is None:
        values["vitals"] = {}
    fields = changed_fields(encounter, values)
    if diagnoses is not None:
        encounter.conditions.clear()
        for item in diagnoses:
            encounter.conditions.append(Condition(patient_id=encounter.patient_id, **item))
        fields.append("diagnoses")
    audit(db, user, "consultation.update", "encounter", encounter.id, {"fields": fields}, request)
    db.commit()
    db.refresh(encounter)
    return encounter_data(encounter)


@router.post("/api/consultations/{encounter_id}/finalize")
def finalize_consultation(encounter_id: int, request: Request, user: User = Depends(require("consultation:write")),
                          db: Session = Depends(get_db)):
    encounter = own_record(db, user, Encounter, encounter_id, {"draft"}, "finalize",
                           "Only the consultation's doctor can finalize it")
    if not encounter.chief_complaint:
        raise HTTPException(422, "Chief complaint is required before finalizing")
    mark_approved(encounter, user)
    audit(db, user, "consultation.finalize", "encounter", encounter.id, {}, request)
    db.commit()
    return encounter_data(encounter)


@router.post("/api/consultations/{encounter_id}/cancel")
def cancel_consultation(encounter_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    encounter = own_record(db, user, Encounter, encounter_id, {"draft", "pending_approval", "rejected"}, "cancel",
                           "Only the consultation's doctor can cancel it")
    previous_status = encounter.status
    encounter.status = "cancelled"
    encounter.status_reason = data.reason
    audit(db, user, "consultation.cancel", "encounter", encounter.id, {"previous_status": previous_status}, request)
    db.commit()
    return encounter_data(encounter)


@router.patch("/api/conditions/{condition_id}")
def update_condition(condition_id: int, data: ConditionStatus, request: Request,
                     user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    condition = db.scalar(select(Condition).join(Encounter).where(
        Condition.id == condition_id, Encounter.hospital_id == user.hospital_id, Encounter.doctor_id == doctor.id))
    if condition is None:
        raise HTTPException(404, "Condition not found")
    old_status = condition.clinical_status
    condition.clinical_status = data.clinical_status
    audit(db, user, "condition.update", "condition", condition.id,
          {"old_status": old_status, "new_status": condition.clinical_status}, request)
    db.commit()
    return condition_data(condition)


# ---------- Prescriptions ----------

@router.get("/api/prescriptions")
def list_prescriptions(patient_id: int | None = None, encounter_id: int | None = None, doctor_id: int | None = None,
                       status: str | None = None, paging: tuple = Depends(page_params),
                       user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    query = (select(Prescription)
             .options(selectinload(Prescription.items), selectinload(Prescription.patient),
                      selectinload(Prescription.doctor))
             .where(Prescription.hospital_id == user.hospital_id))
    if patient_id:
        query = query.where(Prescription.patient_id == patient_id)
    if encounter_id:
        query = query.where(Prescription.encounter_id == encounter_id)
    if doctor_id:
        query = query.where(Prescription.doctor_id == doctor_id)
    if status:
        query = query.where(Prescription.status == status)
    if user.role_code == "doctor":
        doctor = current_doctor(db, user)
        query = query.where(or_(Prescription.doctor_id == doctor.id, Prescription.status == "approved"))
    return paginate(db, query.order_by(Prescription.prescription_date.desc()), paging, prescription_data)


@router.post("/api/prescriptions", status_code=201)
def create_prescription(data: PrescriptionCreate, request: Request, user: User = Depends(require("prescription:write")),
                        db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    encounter = get_or_404(db, Encounter, data.encounter_id, user.hospital_id)
    if encounter.status == "cancelled":
        raise HTTPException(409, "Cannot prescribe from a cancelled consultation")
    if encounter.doctor_id != doctor.id:
        raise HTTPException(403, "Only the consultation's doctor can prescribe")
    prescription = Prescription(hospital_id=user.hospital_id, patient_id=encounter.patient_id, encounter_id=encounter.id,
                                doctor_id=doctor.id, created_by_id=user.id, notes=data.notes, items=new_items(data))
    db.add(prescription)
    db.flush()
    audit(db, user, "prescription.create", "prescription", prescription.id,
          {"item_count": len(prescription.items)}, request)
    db.commit()
    db.refresh(prescription)
    return prescription_data(prescription)


@router.get("/api/prescriptions/{prescription_id}")
def get_prescription(prescription_id: int, request: Request, user: User = Depends(require("clinical:read")),
                     db: Session = Depends(get_db)):
    prescription = get_or_404(db, Prescription, prescription_id, user.hospital_id)
    check_draft_access(user, prescription, "prescription")
    audit(db, user, "prescription.view", "prescription", prescription.id, {}, request)
    db.commit()
    return prescription_data(prescription)


@router.put("/api/prescriptions/{prescription_id}")
def update_prescription(prescription_id: int, data: PrescriptionUpdate, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    prescription = own_record(db, user, Prescription, prescription_id, {"draft", "rejected"}, "edit",
                              "Only the prescribing doctor can edit this prescription")
    prescription.items.clear()
    prescription.items.extend(new_items(data))
    prescription.notes = data.notes
    prescription.status = "draft"
    prescription.status_reason = None
    audit(db, user, "prescription.update", "prescription", prescription.id,
          {"fields": ["items", "notes"], "item_count": len(data.items)}, request)
    db.commit()
    db.refresh(prescription)
    return prescription_data(prescription)


# action: (statuses it is allowed from, new status, verb used in the 403 message)
PRESCRIPTION_ACTIONS = {
    "submit": ({"draft", "rejected"}, "pending_approval", "submit"),
    "approve": ({"pending_approval"}, "approved", "approve"),
    "reject": ({"pending_approval"}, "rejected", "return"),
    "cancel": ({"draft", "pending_approval", "rejected", "approved"}, "cancelled", "cancel"),
}


def change_prescription_status(db: Session, user: User, prescription_id: int, action: str, request: Request,
                               reason: str | None = None) -> dict:
    """Move a prescription through draft -> pending_approval -> approved (or rejected / cancelled)."""
    allowed, new_status, verb = PRESCRIPTION_ACTIONS[action]
    prescription = own_record(db, user, Prescription, prescription_id, allowed, action,
                              f"Only the prescribing doctor can {verb} this prescription")
    details = {}
    if action == "cancel":
        details["previous_status"] = prescription.status
    if action == "approve":
        mark_approved(prescription, user)
    else:
        prescription.status = new_status
        prescription.status_reason = reason
    audit(db, user, f"prescription.{action}", "prescription", prescription.id, details, request)
    db.commit()
    return prescription_data(prescription)


@router.post("/api/prescriptions/{prescription_id}/submit")
def submit_prescription(prescription_id: int, request: Request, user: User = Depends(require("prescription:write")),
                        db: Session = Depends(get_db)):
    return change_prescription_status(db, user, prescription_id, "submit", request)


@router.post("/api/prescriptions/{prescription_id}/approve")
def approve_prescription(prescription_id: int, request: Request, user: User = Depends(require("prescription:write")),
                         db: Session = Depends(get_db)):
    return change_prescription_status(db, user, prescription_id, "approve", request)


@router.post("/api/prescriptions/{prescription_id}/reject")
def reject_prescription(prescription_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    return change_prescription_status(db, user, prescription_id, "reject", request, data.reason)


@router.post("/api/prescriptions/{prescription_id}/cancel")
def cancel_prescription(prescription_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    return change_prescription_status(db, user, prescription_id, "cancel", request, data.reason)
