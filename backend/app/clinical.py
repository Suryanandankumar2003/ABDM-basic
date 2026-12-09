from datetime import date, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from app.database import get_db
from app.models import ABHAProfileRequest, Condition, Doctor, Encounter, Hospital, Patient, Prescription, PrescriptionItem, User, utcnow
from app.schemas import (AbhaVerify, ConsultationCreate, ConsultationUpdate, ConditionStatus, DuplicateCheck,
                         PatientCreate, PatientUpdate, PrescriptionCreate, PrescriptionUpdate, ReasonInput,
                         ROUTES, FREQUENCIES, VITAL_SIGNS)
from app.security import get_current_user, require
from app.services import (audit, aware_utc, changed_fields, current_doctor, find_duplicate_patients,
                          get_in_status, get_or_404, mark_approved, page)

def hospital_user(user: User = Depends(get_current_user)) -> User:
    if user.hospital_id is None: raise HTTPException(403, "This account does not belong to a hospital")
    return user

router = APIRouter(tags=["patients and clinical workflow"], dependencies=[Depends(hospital_user)])

def patient_data(patient: Patient) -> dict:
    return {"id": patient.id, "hospital_id": patient.hospital_id, "patient_code": patient.patient_code,
            "full_name": patient.full_name, "date_of_birth": patient.date_of_birth,
            "year_of_birth": patient.year_of_birth, "gender": patient.gender, "mobile": patient.mobile,
            "email": patient.email, "address_line": patient.address_line, "city": patient.city,
            "state": patient.state, "pincode": patient.pincode, "abha_number": patient.abha_number,
            "abha_address": patient.abha_address, "abha_verified": patient.abha_verified,
            "abha_verified_at": aware_utc(patient.abha_verified_at) if patient.abha_verified_at else None,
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

def encounter_data(encounter: Encounter) -> dict:
    return {"id": encounter.id, "hospital_id": encounter.hospital_id, "patient_id": encounter.patient_id,
            "patient_name": encounter.patient.full_name, "patient_code": encounter.patient.patient_code,
            "doctor_id": encounter.doctor_id, "doctor_name": encounter.doctor.full_name,
            "visit_at": aware_utc(encounter.visit_at), "chief_complaint": encounter.chief_complaint,
            "history_present_illness": encounter.history_present_illness, "clinical_findings": encounter.clinical_findings,
            "vitals": encounter.vitals or {}, "diagnoses": [condition_data(c) for c in encounter.conditions],
            "treatment_plan": encounter.treatment_plan, "follow_up_instructions": encounter.follow_up_instructions,
            "follow_up_date": encounter.follow_up_date, "doctor_notes": encounter.doctor_notes,
            "status": encounter.status, "status_reason": encounter.status_reason,
            "created_by_id": encounter.created_by_id, "created_by_name": encounter.created_by_name,
            "approved_by_id": encounter.approved_by_id, "approved_by_name": encounter.approved_by_name,
            "approved_at": aware_utc(encounter.approved_at) if encounter.approved_at else None,
            "created_at": aware_utc(encounter.created_at), "updated_at": aware_utc(encounter.updated_at)}

def prescription_data(prescription: Prescription) -> dict:
    return {"id": prescription.id, "hospital_id": prescription.hospital_id, "patient_id": prescription.patient_id,
            "patient_name": prescription.patient.full_name, "encounter_id": prescription.encounter_id,
            "doctor_id": prescription.doctor_id, "doctor_name": prescription.doctor.full_name,
            "prescription_date": prescription.prescription_date, "notes": prescription.notes,
            "items": [{"id": item.id, "medicine_name": item.medicine_name, "dosage": item.dosage,
                       "route": item.route, "frequency": item.frequency, "duration_days": item.duration_days,
                       "quantity": item.quantity, "instructions": item.instructions} for item in prescription.items],
            "status": prescription.status, "status_reason": prescription.status_reason,
            "created_by_id": prescription.created_by_id, "created_by_name": prescription.created_by_name,
            "approved_by_id": prescription.approved_by_id, "approved_by_name": prescription.approved_by_name,
            "approved_at": aware_utc(prescription.approved_at) if prescription.approved_at else None,
            "created_at": aware_utc(prescription.created_at), "updated_at": aware_utc(prescription.updated_at)}

def patient_input(data: PatientCreate, patient: Patient | None = None) -> dict:
    values = data.model_dump(exclude_unset=True, exclude={"age", "confirm_not_duplicate", "abha_profile_request_id"})
    if patient is None:
        values["year_of_birth"] = data.date_of_birth.year if data.date_of_birth else date.today().year - data.age
    elif "date_of_birth" in values and values["date_of_birth"]:
        values["year_of_birth"] = values["date_of_birth"].year
    elif "age" in data.model_fields_set and data.age is not None:
        values["year_of_birth"] = date.today().year - data.age
    return values

def duplicate_input(data: PatientCreate) -> PatientCreate:
    if data.date_of_birth is None and data.age is None:
        raise HTTPException(422, "Enter date of birth or age")
    return data

def replace_diagnoses(encounter: Encounter, patient_id: int, diagnoses: list) -> None:
    encounter.conditions.clear()
    for item in diagnoses:
        encounter.conditions.append(Condition(patient_id=patient_id, **item))

@router.get("/api/terminology")
def terminology(user: User = Depends(require("clinical:read"))):
    return {"routes": ROUTES, "frequencies": FREQUENCIES, "vital_signs": VITAL_SIGNS}

@router.get("/api/patients")
def list_patients(q: str | None = None, abha_verified: bool | None = None,
                  page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                  user: User = Depends(require("patient:read")), db: Session = Depends(get_db)):
    if user.hospital_id is None: raise HTTPException(403, "This account does not belong to a hospital")
    query = select(Patient).where(Patient.hospital_id == user.hospital_id)
    if abha_verified is not None: query = query.where(Patient.abha_verified == abha_verified)
    if q:
        term = q.strip()
        digits = "".join(char for char in term if char.isdigit())
        # ABHA identifiers only match through verified rows; names, codes and mobiles remain searchable.
        ordinary = or_(Patient.full_name.ilike(f"%{term}%"), Patient.patient_code.ilike(f"%{term}%"))
        if len(digits) >= 4: ordinary = or_(ordinary, Patient.mobile.ilike(f"%{digits}%"))
        verified_abha = Patient.abha_verified.is_(True) & or_(Patient.abha_number == digits if len(digits) == 14 else False,
                                                               Patient.abha_address.ilike(f"%{term.lower()}%") if "@" in term else False)
        query = query.where(or_(ordinary, verified_abha))
    result = page(query.order_by(Patient.created_at.desc(), Patient.id.desc()), db, page_number, page_size)
    result["items"] = [patient_data(patient) for patient in result["items"]]
    return result

@router.post("/api/patients/duplicate-check")
def duplicate_check(data: DuplicateCheck, user: User = Depends(require("patient:create")), db: Session = Depends(get_db)):
    value = duplicate_input(data)
    return {"duplicates": find_duplicate_patients(db, user.hospital_id, value)}

@router.post("/api/patients", status_code=201)
def create_patient(data: PatientCreate, request: Request, user: User = Depends(require("patient:create")), db: Session = Depends(get_db)):
    value = duplicate_input(data)
    profile_request = None
    if data.abha_profile_request_id:
        profile_request = get_or_404(db, ABHAProfileRequest, data.abha_profile_request_id, user.hospital_id)
        if profile_request.status != "approved" or profile_request.expires_at <= utcnow():
            raise HTTPException(409, "The patient's ABHA profile share is unavailable or expired")
        if (data.abha_address != profile_request.profile["abha_address"] or
            data.abha_number != profile_request.profile["abha_number"]):
            raise HTTPException(422, "ABHA number and address must match the patient's shared profile")
    duplicates = find_duplicate_patients(db, user.hospital_id, value)
    exact = [row for row in duplicates if row["level"] == "exact"]
    if exact: raise HTTPException(409, {"message": "An exact duplicate patient already exists", "duplicates": exact})
    if duplicates and not data.confirm_not_duplicate:
        raise HTTPException(409, {"message": "Review possible duplicate patients before registering", "duplicates": duplicates})
    hospital = db.get(Hospital, user.hospital_id)
    patient = Patient(hospital_id=user.hospital_id, patient_code="pending", registered_by_id=user.id,
                      **patient_input(value))
    if profile_request:
        patient.abha_verified = True
        patient.abha_verified_at = utcnow()
        patient.abha_verified_by_id = user.id
        patient.abha_verification_method = "abdm_profile_app"
    db.add(patient); db.flush()
    patient.patient_code = f"{hospital.code}-{patient.id:06d}"
    if profile_request:
        profile_request.status = "used"
        profile_request.used_by_patient_id = patient.id
    audit(db, user, "patient.create", "patient", patient.id,
          {"patient_code": patient.patient_code, "overridden_duplicates": [row["patient_code"] for row in duplicates]}, request)
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "ABHA number or address is already registered at this hospital")
    db.refresh(patient)
    return patient_data(patient)

@router.get("/api/patients/{patient_id}")
def get_patient(patient_id: int, request: Request, user: User = Depends(require("patient:read")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    audit(db, user, "patient.view", "patient", patient.id, {}, request); db.commit()
    return patient_data(patient)

@router.patch("/api/patients/{patient_id}")
def update_patient(patient_id: int, data: PatientUpdate, request: Request,
                   user: User = Depends(require("patient:update")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    values = patient_input(data, patient)
    abha_changed = any(values.get(field, getattr(patient, field)) != getattr(patient, field)
                       for field in ("abha_number", "abha_address"))
    if abha_changed:
        values.update(abha_verified=False, abha_verified_at=None, abha_verified_by_id=None, abha_verification_method=None)
    fields = changed_fields(patient, values)
    if "age" in data.model_fields_set and "year_of_birth" in values: fields.append("year_of_birth")
    if fields:
        audit(db, user, "patient.update", "patient", patient.id, {"fields": fields}, request)
        try: db.commit()
        except IntegrityError:
            db.rollback(); raise HTTPException(409, "ABHA number or address is already registered at this hospital")
        db.refresh(patient)
    return patient_data(patient)

@router.post("/api/patients/{patient_id}/abha/verify")
def verify_abha(patient_id: int, data: AbhaVerify, request: Request,
                user: User = Depends(require("abha:verify")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    if not patient.abha_number and not patient.abha_address: raise HTTPException(422, "Add an ABHA number or address before verification")
    patient.abha_verified = True; patient.abha_verified_at = utcnow(); patient.abha_verified_by_id = user.id
    patient.abha_verification_method = data.method
    audit(db, user, "patient.abha_verified", "patient", patient.id, {"method": data.method}, request)
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "ABHA number or address is already registered at this hospital")
    return patient_data(patient)

@router.delete("/api/patients/{patient_id}/abha/verify")
def unverify_abha(patient_id: int, request: Request, user: User = Depends(require("abha:verify")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    patient.abha_verified = False; patient.abha_verified_at = None
    patient.abha_verified_by_id = None; patient.abha_verification_method = None
    audit(db, user, "patient.abha_unverified", "patient", patient.id, {}, request); db.commit()
    return patient_data(patient)

@router.get("/api/consultations")
def list_consultations(patient_id: int | None = None, doctor_id: int | None = None, status: str | None = None,
                       page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    query = select(Encounter).options(selectinload(Encounter.conditions), selectinload(Encounter.patient), selectinload(Encounter.doctor)).where(Encounter.hospital_id == user.hospital_id)
    if patient_id: query = query.where(Encounter.patient_id == patient_id)
    if doctor_id: query = query.where(Encounter.doctor_id == doctor_id)
    if status: query = query.where(Encounter.status == status)
    if user.role_code == "doctor":
        doctor = current_doctor(db, user)
        query = query.where(or_(Encounter.doctor_id == doctor.id, Encounter.status == "approved"))
    result = page(query.order_by(Encounter.visit_at.desc()), db, page_number, page_size)
    result["items"] = [encounter_data(row) for row in result["items"]]
    return result

@router.post("/api/consultations", status_code=201)
def create_consultation(data: ConsultationCreate, request: Request, user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user); patient = get_or_404(db, Patient, data.patient_id, user.hospital_id)
    visit_at = data.visit_at or utcnow()
    if visit_at.tzinfo: visit_at = visit_at.astimezone(timezone.utc).replace(tzinfo=None)
    encounter = Encounter(hospital_id=user.hospital_id, patient_id=patient.id, doctor_id=doctor.id,
                          created_by_id=user.id, visit_at=visit_at)
    db.add(encounter); db.flush(); audit(db, user, "consultation.create", "encounter", encounter.id, {}, request)
    db.commit(); db.refresh(encounter)
    return encounter_data(encounter)

@router.get("/api/consultations/{encounter_id}")
def get_consultation(encounter_id: int, request: Request, user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    encounter = get_or_404(db, Encounter, encounter_id, user.hospital_id)
    if user.role_code == "doctor" and encounter.status != "approved" and encounter.doctor.user_id != user.id:
        raise HTTPException(403, "You cannot view another doctor's draft consultation")
    audit(db, user, "consultation.view", "encounter", encounter.id, {}, request); db.commit()
    return encounter_data(encounter)

@router.put("/api/consultations/{encounter_id}")
def update_consultation(encounter_id: int, data: ConsultationUpdate, request: Request,
                        user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    encounter = get_in_status(db, Encounter, encounter_id, user.hospital_id, "draft", action="edit")
    if encounter.doctor_id != doctor.id: raise HTTPException(403, "Only the consultation's doctor can edit it")
    values = data.model_dump(exclude_unset=True)
    diagnoses = values.pop("diagnoses", None)
    if "vitals" in values: values["vitals"] = {key: value for key, value in (values["vitals"] or {}).items() if value is not None}
    fields = changed_fields(encounter, values)
    if diagnoses is not None:
        replace_diagnoses(encounter, encounter.patient_id, diagnoses); fields.append("diagnoses")
    audit(db, user, "consultation.update", "encounter", encounter.id, {"fields": fields}, request)
    db.commit(); db.refresh(encounter)
    return encounter_data(encounter)

@router.post("/api/consultations/{encounter_id}/finalize")
def finalize_consultation(encounter_id: int, request: Request,
                          user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    encounter = get_in_status(db, Encounter, encounter_id, user.hospital_id, "draft", action="finalize")
    if encounter.doctor_id != doctor.id: raise HTTPException(403, "Only the consultation's doctor can finalize it")
    if not encounter.chief_complaint: raise HTTPException(422, "Chief complaint is required before finalizing")
    mark_approved(encounter, user)
    audit(db, user, "consultation.finalize", "encounter", encounter.id, {}, request)
    db.commit(); return encounter_data(encounter)

@router.post("/api/consultations/{encounter_id}/cancel")
def cancel_consultation(encounter_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    encounter = get_in_status(db, Encounter, encounter_id, user.hospital_id, "draft", "pending_approval", "rejected", action="cancel")
    if encounter.doctor_id != doctor.id: raise HTTPException(403, "Only the consultation's doctor can cancel it")
    old_status = encounter.status
    encounter.status = "cancelled"; encounter.status_reason = data.reason
    audit(db, user, "consultation.cancel", "encounter", encounter.id, {"previous_status": old_status}, request)
    db.commit(); return encounter_data(encounter)

@router.patch("/api/conditions/{condition_id}")
def update_condition(condition_id: int, data: ConditionStatus, request: Request,
                     user: User = Depends(require("consultation:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    condition = db.scalar(select(Condition).join(Encounter).where(Condition.id == condition_id,
                          Encounter.hospital_id == user.hospital_id, Encounter.doctor_id == doctor.id))
    if condition is None: raise HTTPException(404, "Condition not found")
    old_status = condition.clinical_status; condition.clinical_status = data.clinical_status
    audit(db, user, "condition.update", "condition", condition.id,
          {"old_status": old_status, "new_status": condition.clinical_status}, request)
    db.commit(); return condition_data(condition)

@router.get("/api/patients/{patient_id}/history")
def patient_history(patient_id: int, request: Request, user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    encounters = db.scalars(select(Encounter).options(selectinload(Encounter.conditions), selectinload(Encounter.patient),
                            selectinload(Encounter.doctor)).where(Encounter.hospital_id == user.hospital_id,
                            Encounter.patient_id == patient_id, Encounter.status == "approved").order_by(Encounter.visit_at.desc())).all()
    prescriptions = db.scalars(select(Prescription).options(selectinload(Prescription.items), selectinload(Prescription.patient),
                               selectinload(Prescription.doctor)).where(Prescription.hospital_id == user.hospital_id,
                               Prescription.patient_id == patient_id, Prescription.status == "approved").order_by(Prescription.prescription_date.desc())).all()
    active = [condition_data(c) for encounter in encounters for c in encounter.conditions
              if c.clinical_status in {"active", "recurrence"}]
    audit(db, user, "patient.history_view", "patient", patient.id, {}, request); db.commit()
    return {"patient": patient_data(patient), "active_conditions": active,
            "consultations": [encounter_data(row) for row in encounters],
            "prescriptions": [prescription_data(row) for row in prescriptions]}

@router.get("/api/prescriptions")
def list_prescriptions(patient_id: int | None = None, encounter_id: int | None = None,
                      doctor_id: int | None = None, status: str | None = None,
                       page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    query = select(Prescription).options(selectinload(Prescription.items), selectinload(Prescription.patient), selectinload(Prescription.doctor)).where(Prescription.hospital_id == user.hospital_id)
    if patient_id: query = query.where(Prescription.patient_id == patient_id)
    if encounter_id: query = query.where(Prescription.encounter_id == encounter_id)
    if doctor_id: query = query.where(Prescription.doctor_id == doctor_id)
    if status: query = query.where(Prescription.status == status)
    if user.role_code == "doctor":
        doctor = current_doctor(db, user)
        query = query.where(or_(Prescription.doctor_id == doctor.id, Prescription.status == "approved"))
    result = page(query.order_by(Prescription.prescription_date.desc()), db, page_number, page_size)
    result["items"] = [prescription_data(row) for row in result["items"]]
    return result

@router.post("/api/prescriptions", status_code=201)
def create_prescription(data: PrescriptionCreate, request: Request, user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    encounter = get_or_404(db, Encounter, data.encounter_id, user.hospital_id)
    if encounter.status == "cancelled": raise HTTPException(409, "Cannot prescribe from a cancelled consultation")
    if encounter.doctor_id != doctor.id: raise HTTPException(403, "Only the consultation's doctor can prescribe")
    prescription = Prescription(hospital_id=user.hospital_id, patient_id=encounter.patient_id, encounter_id=encounter.id,
                                doctor_id=doctor.id, created_by_id=user.id, notes=data.notes,
                                items=[PrescriptionItem(**item.model_dump()) for item in data.items])
    db.add(prescription); db.flush(); audit(db, user, "prescription.create", "prescription", prescription.id,
                                            {"item_count": len(prescription.items)}, request)
    db.commit(); db.refresh(prescription)
    return prescription_data(prescription)

@router.get("/api/prescriptions/{prescription_id}")
def get_prescription(prescription_id: int, request: Request, user: User = Depends(require("clinical:read")), db: Session = Depends(get_db)):
    prescription = get_or_404(db, Prescription, prescription_id, user.hospital_id)
    if user.role_code == "doctor" and prescription.status != "approved" and prescription.doctor.user_id != user.id:
        raise HTTPException(403, "You cannot view another doctor's draft prescription")
    audit(db, user, "prescription.view", "prescription", prescription.id, {}, request); db.commit()
    return prescription_data(prescription)

@router.put("/api/prescriptions/{prescription_id}")
def update_prescription(prescription_id: int, data: PrescriptionUpdate, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    prescription = get_in_status(db, Prescription, prescription_id, user.hospital_id, "draft", "rejected", action="edit")
    if prescription.doctor_id != doctor.id: raise HTTPException(403, "Only the prescribing doctor can edit this prescription")
    prescription.items.clear()
    prescription.items.extend(PrescriptionItem(**item.model_dump()) for item in data.items)
    prescription.notes = data.notes; prescription.status = "draft"; prescription.status_reason = None
    audit(db, user, "prescription.update", "prescription", prescription.id,
          {"fields": ["items", "notes"], "item_count": len(data.items)}, request)
    db.commit(); db.refresh(prescription)
    return prescription_data(prescription)

@router.post("/api/prescriptions/{prescription_id}/submit")
def submit_prescription(prescription_id: int, request: Request, user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    prescription = get_in_status(db, Prescription, prescription_id, user.hospital_id, "draft", "rejected", action="submit")
    if prescription.doctor_id != doctor.id: raise HTTPException(403, "Only the prescribing doctor can submit this prescription")
    prescription.status = "pending_approval"; prescription.status_reason = None
    audit(db, user, "prescription.submit", "prescription", prescription.id, {}, request); db.commit()
    return prescription_data(prescription)

@router.post("/api/prescriptions/{prescription_id}/approve")
def approve_prescription(prescription_id: int, request: Request, user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    prescription = get_in_status(db, Prescription, prescription_id, user.hospital_id, "pending_approval", action="approve")
    if prescription.doctor_id != doctor.id: raise HTTPException(403, "Only the prescribing doctor can approve this prescription")
    mark_approved(prescription, user)
    audit(db, user, "prescription.approve", "prescription", prescription.id, {}, request); db.commit()
    return prescription_data(prescription)

@router.post("/api/prescriptions/{prescription_id}/reject")
def reject_prescription(prescription_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    prescription = get_in_status(db, Prescription, prescription_id, user.hospital_id, "pending_approval", action="reject")
    if prescription.doctor_id != doctor.id: raise HTTPException(403, "Only the prescribing doctor can return this prescription")
    prescription.status = "rejected"; prescription.status_reason = data.reason
    audit(db, user, "prescription.reject", "prescription", prescription.id, {}, request); db.commit()
    return prescription_data(prescription)

@router.post("/api/prescriptions/{prescription_id}/cancel")
def cancel_prescription(prescription_id: int, data: ReasonInput, request: Request,
                        user: User = Depends(require("prescription:write")), db: Session = Depends(get_db)):
    doctor = current_doctor(db, user)
    prescription = get_in_status(db, Prescription, prescription_id, user.hospital_id,
                                 "draft", "pending_approval", "rejected", "approved", action="cancel")
    if prescription.doctor_id != doctor.id: raise HTTPException(403, "Only the prescribing doctor can cancel this prescription")
    old_status = prescription.status; prescription.status = "cancelled"; prescription.status_reason = data.reason
    audit(db, user, "prescription.cancel", "prescription", prescription.id, {"previous_status": old_status}, request)
    db.commit(); return prescription_data(prescription)
