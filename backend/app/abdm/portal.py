import re
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (ABHAProfileRequest, Doctor, Encounter, HIUConsentRequest, Hospital,
    Patient, Prescription, User, utcnow)
from app.security import require
from app.services import audit, get_or_404
from .common import DecisionInput, MODE, PURPOSES, ProfileDecision, ProfileInput, abha_of, registry
from .hiu import decide_consent, request_view, revoke_consent
router = APIRouter(tags=["ABDM patient portal simulation"])

@router.get("/api/portal/me")
def portal_me(user: User = Depends(require("portal:view")), db: Session = Depends(get_db)):
    address = abha_of(user)
    patients = db.scalars(select(Patient).join(Hospital).where(Patient.abha_address == address,
        Patient.abha_verified.is_(True), Hospital.is_active.is_(True))).all()
    records = []
    for patient in patients:
        hospital = db.get(Hospital, patient.hospital_id)
        visits = db.scalars(select(Encounter).where(Encounter.patient_id == patient.id,
            Encounter.status == "approved")).all()
        prescriptions = db.scalars(select(Prescription).where(Prescription.patient_id == patient.id,
            Prescription.status == "approved")).all()
        records.append({"hospital": hospital.name, "patient_id": patient.id, "patient_name": patient.full_name,
            "profile": {"gender": patient.gender, "year_of_birth": patient.year_of_birth,
                "mobile": patient.mobile},
            "visits": [{"id": v.id, "date": v.visit_at, "doctor": v.doctor.full_name,
                "complaint": v.chief_complaint,
                "findings": v.clinical_findings, "vitals": v.vitals, "plan": v.treatment_plan,
                "follow_up": v.follow_up_instructions,
                "conditions": [c.display for c in v.conditions]} for v in visits],
            "prescriptions": [{"id": p.id, "date": p.prescription_date, "doctor": p.doctor.full_name,
                "medicines": [{"name": i.medicine_name, "dosage": i.dosage,
                    "route": i.route, "frequency": i.frequency, "duration_days": i.duration_days,
                    "instructions": i.instructions} for i in p.items]} for p in prescriptions]})
    return {"mode": MODE, "abha_address": address, "hospitals": records}

@router.get("/api/portal/consents")
def portal_consents(user: User = Depends(require("portal:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(HIUConsentRequest).where(HIUConsentRequest.abha_address == abha_of(user))
        .order_by(HIUConsentRequest.created_at.desc())).all()
    return [{"hospital": db.get(Hospital, row.hospital_id).name,
        "requester_doctor": db.get(Doctor, row.requester_doctor_id).full_name,
        "purpose_label": PURPOSES.get(row.purpose_code, row.purpose_code),
        **request_view(row)} for row in rows]

@router.post("/api/portal/consents/{consent_id}/decide")
def portal_decide(consent_id: int, data: DecisionInput, request: Request,
                  user: User = Depends(require("portal:view")), db: Session = Depends(get_db)):
    row = db.scalar(select(HIUConsentRequest).where(HIUConsentRequest.id == consent_id,
        HIUConsentRequest.abha_address == abha_of(user)))
    if not row: raise HTTPException(404, "Consent request not found")
    if row.status != "pending_consent": raise HTTPException(409, "This consent request has already been decided")
    if data.grant:
        types = set(data.hi_types or row.hi_types)
        if not types or not types <= set(row.hi_types):
            raise HTTPException(422, "Granted record types must be within the request")
        count = decide_consent(db, row, types)
        action = "portal.consent_granted"
    else:
        row.status = "denied"
        row.status_message = "Patient denied consent"
        count = 0
        action = "portal.consent_denied"
    audit(db, user, action, "hiu_consent_request", row.id, {"record_count": count}, request,
          hospital_id=row.hospital_id)
    db.commit()
    return request_view(row)

@router.post("/api/portal/consents/{consent_id}/revoke")
def portal_revoke(consent_id: int, request: Request, user: User = Depends(require("portal:view")),
                  db: Session = Depends(get_db)):
    row = db.scalar(select(HIUConsentRequest).where(HIUConsentRequest.id == consent_id,
        HIUConsentRequest.abha_address == abha_of(user)))
    if not row: raise HTTPException(404, "Consent request not found")
    revoke_consent(db, row)
    audit(db, user, "portal.consent_revoked", "hiu_consent_request", row.id,
          {"artefact_count": len(row.artefacts)}, request, hospital_id=row.hospital_id)
    db.commit()
    return request_view(row)

@router.post("/api/abha-profile/requests", status_code=201)
def profile_request(data: ProfileInput, request: Request, user: User = Depends(require("patient:create")),
                    db: Session = Depends(get_db)):
    hospital = db.get(Hospital, user.hospital_id)
    if not hospital or not hospital.abdm_hip_id:
        raise HTTPException(409, "Configure this hospital's ABDM HIP ID before requesting an ABHA profile")
    identifier = data.identifier.strip().lower()
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9._]{2,49}@[a-z]+|\d{14})", identifier):
        raise HTTPException(422, "Enter an ABHA address or 14-digit ABHA number")
    profile = registry(identifier, db)
    if not profile:
        raise HTTPException(404, "No ABHA account found")
    row = ABHAProfileRequest(hospital_id=hospital.id, requested_by_id=user.id,
        abha_address=profile["abha_address"], expires_at=utcnow() + timedelta(minutes=10))
    db.add(row); db.flush()
    audit(db, user, "abha.profile_request", "abha_profile_request", row.id, {}, request)
    db.commit()
    return profile_view(row, db)

def profile_view(row, db):
    patient = db.scalar(select(Patient).where(Patient.hospital_id == row.hospital_id,
        Patient.abha_address == row.abha_address))
    return {"id": row.id, "status": row.status, "message": row.message,
        "expires_at": row.expires_at, "profile": row.profile if row.status == "approved" else None,
        "existing_patient_id": patient.id if patient else None}

@router.get("/api/abha-profile/requests/{profile_id}")
def get_profile_request(profile_id: int, user: User = Depends(require("patient:create")),
                        db: Session = Depends(get_db)):
    row = get_or_404(db, ABHAProfileRequest, profile_id, user.hospital_id)
    if row.status in {"pending", "approved"} and row.expires_at <= utcnow():
        row.status = "expired"; row.profile = None; row.message = "Profile sharing expired"; db.commit()
    return profile_view(row, db)

@router.get("/api/portal/profile-requests")
def portal_profile_requests(user: User = Depends(require("portal:view")), db: Session = Depends(get_db)):
    rows = db.scalars(select(ABHAProfileRequest).where(ABHAProfileRequest.abha_address == abha_of(user))
        .order_by(ABHAProfileRequest.created_at.desc())).all()
    for row in rows:
        if row.status in {"pending", "approved"} and row.expires_at <= utcnow():
            row.status = "expired"; row.profile = None; row.message = "Profile sharing expired"
    db.commit()
    return [{"hospital": db.get(Hospital, row.hospital_id).name, **profile_view(row, db)} for row in rows]

@router.post("/api/portal/profile-requests/{profile_id}/decide")
def portal_profile_decide(profile_id: int, data: ProfileDecision, request: Request,
                          user: User = Depends(require("portal:view")), db: Session = Depends(get_db)):
    row = db.scalar(select(ABHAProfileRequest).where(ABHAProfileRequest.id == profile_id,
        ABHAProfileRequest.abha_address == abha_of(user)))
    if not row: raise HTTPException(404, "Profile request not found")
    if row.status != "pending" or row.expires_at <= utcnow():
        raise HTTPException(409, "This profile request has expired or was already decided")
    profile = registry(row.abha_address, db) if data.approve else None
    if data.approve and not profile:
        raise HTTPException(409, "The ABHA profile is no longer available")
    row.status = "approved" if data.approve else "denied"
    row.decided_at = utcnow()
    row.expires_at = utcnow() + timedelta(minutes=30) if data.approve else row.expires_at
    row.profile = profile
    row.message = "Basic details shared for one registration" if data.approve else "Patient declined to share details"
    audit(db, user, "portal.profile_approved" if data.approve else "portal.profile_denied",
          "abha_profile_request", row.id, {}, request, hospital_id=row.hospital_id)
    db.commit()
    return profile_view(row, db)
