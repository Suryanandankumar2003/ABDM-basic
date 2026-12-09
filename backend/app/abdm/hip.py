import hashlib
import json
import secrets
from datetime import datetime
from uuid import uuid4
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import PROJECT_ROOT, settings
from app.database import get_db
from app.fhir.records import current_source_approved
from app.models import AuditLog, CareContext, FHIRRecord, HIPConsent, HIPPatientLink, Hospital, Patient, User, utcnow
from app.security import require
from app.services import audit, get_or_404, page
from .common import (HI_LABELS, HI_TYPES, LinkInput, MODE, SimulationABHA, SimulationShare,
    encrypt, exchange_key, hip_id, hiu_id, naive_utc, new_keys, registry,
    simulation_enabled)
router = APIRouter(tags=["ABDM HIP simulation"])

def sync_contexts(db, hospital_id, patient_id):
    hospital = db.get(Hospital, hospital_id)
    records = db.scalars(select(FHIRRecord).where(FHIRRecord.hospital_id == hospital_id,
        FHIRRecord.patient_id == patient_id, FHIRRecord.validation_status == "valid")).all()
    for record in records:
        if not current_source_approved(db, record):
            continue
        if db.scalar(select(CareContext.id).where(CareContext.fhir_record_id == record.id)):
            continue
        composition = record.bundle["entry"][0]["resource"]
        date_text = composition.get("date") or record.generated_at.isoformat()
        record_date = naive_utc(datetime.fromisoformat(date_text.replace("Z", "+00:00")))
        db.add(CareContext(hospital_id=hospital_id, patient_id=patient_id, fhir_record_id=record.id,
            reference=f"{hospital.code}-{record.source_type.upper()}-{record.source_id}",
            display=f"{HI_LABELS[HI_TYPES[record.record_type]]} - {record_date.date()}",
            hi_type=HI_TYPES[record.record_type], record_date=record_date))
    db.flush()

def context_view(context):
    return {"id": context.id, "patient_id": context.patient_id, "reference": context.reference,
            "display": context.display, "hi_type": context.hi_type, "record_date": context.record_date,
            "link_status": context.link_status, "linked_abha_address": context.linked_abha_address,
            "fhir_record_id": context.fhir_record_id}

def scope_dates(artefact):
    try:
        scope = artefact["permission"]
        return tuple(naive_utc(datetime.fromisoformat(scope[key]))
            for key in ("dateFrom", "dateTo", "dataEraseAt"))
    except (KeyError, ValueError, TypeError) as error:
        raise HTTPException(422, "Consent artefact has invalid dates") from error

def consent_notify(db, hospital, artefact):
    existing = db.scalar(select(HIPConsent).where(HIPConsent.hospital_id == hospital.id,
        HIPConsent.consent_id == artefact.get("consentId")))
    if artefact.get("status", "GRANTED") != "GRANTED":
        if not existing: return None
        if artefact["status"] not in {"REVOKED", "EXPIRED", "DENIED"}: return None
        existing.status = artefact["status"]
        existing.updated_at = utcnow()
        audit(db, None, "hip.consent_notify", "hip_consent", existing.id,
              {"status": existing.status}, hospital_id=hospital.id)
        return existing
    if existing:
        return existing if existing.artefact == artefact else None
    start, end, erase = scope_dates(artefact)
    refs = artefact["careContexts"]
    contexts = db.scalars(select(CareContext).where(CareContext.reference.in_(refs),
        CareContext.hospital_id == hospital.id)).all()
    patient_ids = {context.patient_id for context in contexts}
    valid = (artefact["hipId"] == hip_id(hospital) and len(contexts) == len(set(refs))
        and len(patient_ids) == 1 and all(context.link_status == "linked" and
            context.linked_abha_address == artefact["patientReference"] for context in contexts)
        and bool(artefact["hiTypes"]) and set(artefact["hiTypes"]) <= set(HI_LABELS) and
        start <= end and erase > utcnow())
    status = "GRANTED" if valid else "REJECTED"
    consent = HIPConsent(hospital_id=hospital.id, consent_id=artefact["consentId"],
        patient_id=contexts[0].patient_id if contexts else 0, abha_address=artefact["patientReference"],
        hiu_id=artefact["hiuId"], purpose=artefact["purpose"], status=status,
        status_reason=None if valid else "Consent scope or linked patient did not match",
        hi_types=artefact["hiTypes"], care_contexts=refs,
        date_from=start, date_to=end, data_erase_at=erase, artefact=artefact)
    if contexts and len(patient_ids) == 1:
        db.add(consent); db.flush()
        audit(db, None, "hip.consent_notify", "hip_consent", consent.id,
              {"status": status, "context_count": len(refs)}, hospital_id=hospital.id)
        return consent
    return None

def share(db, consent, date_from, date_to, hiu_public, hiu_nonce):
    if (consent.status != "GRANTED" or consent.data_erase_at <= utcnow()
        or date_from < consent.date_from or date_to > consent.date_to or date_from > date_to):
        raise HTTPException(409, "Consent does not allow this transfer")
    exchange_key(X25519PrivateKey.generate(), hiu_public, hiu_nonce, hiu_nonce)
    entries, responses = [], []
    for ref in consent.care_contexts:
        context = db.scalar(select(CareContext).where(CareContext.hospital_id == consent.hospital_id,
            CareContext.reference == ref))
        patient = db.get(Patient, context.patient_id) if context else None
        reason = None
        if not context or context.link_status != "linked" or context.linked_abha_address != consent.abha_address:
            reason = "Care context is no longer linked"
        elif not patient.abha_verified or patient.abha_address != consent.abha_address:
            reason = "Patient ABHA verification is no longer valid"
        elif context.hi_type not in consent.hi_types or not date_from <= context.record_date <= date_to:
            reason = "Care context is outside the consent scope"
        elif context.fhir_record.validation_status != "valid" or not current_source_approved(db, context.fhir_record):
            reason = "FHIR record is no longer valid"
        if reason:
            responses.append({"careContextReference": ref, "status": "ERRORED", "reason": reason})
            continue
        plain = json.dumps(context.fhir_record.bundle, separators=(",", ":")).encode()
        private, public, nonce = new_keys()
        entries.append({"careContextReference": ref, "content": encrypt(plain, private, hiu_public, nonce, hiu_nonce),
            "checksum": hashlib.md5(plain).hexdigest(), "keyMaterial": {"dhPublicKey": {"keyValue": public},
            "nonce": nonce, "cryptoAlg": "ECDH", "curve": "Curve25519"}})
        responses.append({"careContextReference": ref, "status": "DELIVERED"})
    return {"transactionId": str(uuid4()), "sessionStatus": "TRANSFERRED" if entries else "FAILED",
        "hipId": hip_id(db.get(Hospital, consent.hospital_id)), "entries": entries,
        "statusResponses": responses, "message": f"{len(entries)} of {len(consent.care_contexts)} record(s) encrypted and sent to {consent.hiu_id}",
        "keyMaterial": entries[0]["keyMaterial"] if entries else None}

@router.get("/api/hip/status")
def hip_status(user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    from app.fhir.records import java_executable
    hospital = db.get(Hospital, user.hospital_id)
    return {"mode": MODE, "hip_id": hip_id(hospital), "hiu_id": hiu_id(hospital),
        "validator_available": bool(java_executable() and
            (PROJECT_ROOT / settings.fhir_validator_jar).is_file()),
        "care_contexts": db.query(CareContext).filter_by(hospital_id=hospital.id).count(),
        "consents": db.query(HIPConsent).filter_by(hospital_id=hospital.id).count()}

@router.get("/api/hip/network")
def hip_network(user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    hospitals = db.scalars(select(Hospital).where(Hospital.is_active.is_(True)).order_by(Hospital.name)).all()
    return [{"id": h.id, "name": h.name, "hip_id": hip_id(h), "hiu_id": hiu_id(h),
             "current": h.id == user.hospital_id} for h in hospitals]

@router.get("/api/hip/patients/{patient_id}")
def hip_patient(patient_id: int, user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    sync_contexts(db, user.hospital_id, patient_id)
    contexts = db.scalars(select(CareContext).where(CareContext.patient_id == patient_id,
        CareContext.hospital_id == user.hospital_id).order_by(CareContext.record_date.desc())).all()
    link = db.scalar(select(HIPPatientLink).where(HIPPatientLink.patient_id == patient_id))
    db.commit()
    return {"patient_id": patient.id, "patient_name": patient.full_name, "abha_address": patient.abha_address,
            "abha_verified": patient.abha_verified, "link_status": link.status if link else None,
            "link_message": link.message if link else None, "care_contexts": [context_view(c) for c in contexts]}

@router.post("/api/hip/patients/{patient_id}/link-token")
def link_token(patient_id: int, request: Request, user: User = Depends(require("hip:manage")),
               db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    if not patient.abha_address or patient.gender not in {"M", "F", "O"}:
        raise HTTPException(422, "Patient needs an ABHA address and gender before linking")
    profile = registry(patient.abha_address, db)
    same = bool(profile and profile["name"].casefold() == patient.full_name.casefold()
        and profile["gender"] == patient.gender and profile["year_of_birth"] == patient.year_of_birth)
    if same and patient.abha_number and patient.abha_number != profile["abha_number"]:
        same = False
    link = db.scalar(select(HIPPatientLink).where(HIPPatientLink.patient_id == patient_id))
    if not link:
        link = HIPPatientLink(hospital_id=user.hospital_id, patient_id=patient_id,
            abha_address=patient.abha_address, request_id=str(uuid4()))
        db.add(link)
    link.status = "verified" if same else "failed"
    link.message = "ABHA identity verified" if same else "ABHA account or demographic details do not match"
    link.link_token = hashlib.sha256(secrets.token_bytes(32)).hexdigest() if same else None
    link.updated_at = utcnow()
    if same:
        patient.abha_number = profile["abha_number"]
        patient.abha_verified = True
        patient.abha_verified_at = utcnow()
        patient.abha_verified_by_id = user.id
        patient.abha_verification_method = "abdm_link_token"
    else:
        patient.abha_verified = False
        patient.abha_verified_at = None
        patient.abha_verified_by_id = None
        patient.abha_verification_method = None
    audit(db, user, "hip.link_token_request", "patient", patient.id, {"status": link.status}, request)
    db.commit()
    return {"status": link.status, "message": link.message, "request_id": link.request_id}

@router.post("/api/hip/patients/{patient_id}/care-contexts/link")
def link_contexts(patient_id: int, data: LinkInput, request: Request,
                  user: User = Depends(require("hip:manage")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    link = db.scalar(select(HIPPatientLink).where(HIPPatientLink.patient_id == patient_id))
    if not link or link.status != "verified" or not link.link_token or not patient.abha_verified:
        raise HTTPException(409, "Verify the patient's ABHA link before linking care contexts")
    sync_contexts(db, user.hospital_id, patient_id)
    contexts = db.scalars(select(CareContext).where(CareContext.id.in_(data.care_context_ids),
        CareContext.hospital_id == user.hospital_id, CareContext.patient_id == patient_id)).all()
    if len(contexts) != len(set(data.care_context_ids)) or any(c.link_status != "not_linked" for c in contexts):
        raise HTTPException(409, "Choose only unlinked care contexts for this patient")
    for context in contexts:
        if context.fhir_record.validation_status != "valid" or not current_source_approved(db, context.fhir_record):
            raise HTTPException(409, "A care context no longer has a valid approved FHIR record")
        context.link_status = "linked"
        context.linked_abha_address = patient.abha_address
        context.link_method = "hip_initiated"
        context.linked_at = utcnow()
        context.request_id = str(uuid4())
    audit(db, user, "hip.care_context_link", "patient", patient_id, {"count": len(contexts)}, request)
    db.commit()
    return {"linked": len(contexts), "care_contexts": [context_view(c) for c in contexts]}

@router.get("/api/hip/care-contexts")
def hip_contexts(patient_id: int | None = None, page_number: int = Query(1, alias="page", ge=1),
                 page_size: int = Query(20, ge=1, le=100), user: User = Depends(require("hip:read")),
                 db: Session = Depends(get_db)):
    query = select(CareContext).where(CareContext.hospital_id == user.hospital_id)
    if patient_id: query = query.where(CareContext.patient_id == patient_id)
    result = page(query.order_by(CareContext.record_date.desc()), db, page_number, page_size)
    result["items"] = [context_view(c) for c in result["items"]]
    return result

@router.get("/api/hip/consents")
def hip_consents(page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                 user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    result = page(select(HIPConsent).where(HIPConsent.hospital_id == user.hospital_id)
        .order_by(HIPConsent.created_at.desc()), db, page_number, page_size)
    result["items"] = [{"id": c.id, "consent_id": c.consent_id, "status": c.status,
        "hiu_id": c.hiu_id, "hiu_name": (db.scalar(select(Hospital.name)
            .where(Hospital.abdm_hiu_id == c.hiu_id)) or c.hiu_id),
        "hi_types": c.hi_types, "care_contexts": c.care_contexts,
        "data_erase_at": c.data_erase_at} for c in result["items"]]
    return result

@router.get("/api/hip/transactions")
def hip_transactions(page_number: int = Query(1, alias="page", ge=1),
                     page_size: int = Query(20, ge=1, le=100),
                     user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    result = page(select(AuditLog).where(AuditLog.hospital_id == user.hospital_id,
        AuditLog.action == "hip.data_transfer").order_by(AuditLog.created_at.desc()),
        db, page_number, page_size)
    result["items"] = [{"id": row.id, "consent_id": row.entity_id,
        "at": row.created_at, "counts": row.details} for row in result["items"]]
    return result

@router.post("/api/hip/simulate/abha")
def simulate_abha(data: SimulationABHA, request: Request,
                  user: User = Depends(require("hip:manage")), db: Session = Depends(get_db)):
    return link_token(data.patient_id, request, user, db)

@router.post("/api/hip/simulate/consent")
def simulate_hip_consent(artefact: dict, user: User = Depends(require("hip:manage")),
                         db: Session = Depends(get_db)):
    simulation_enabled()
    hospital = db.get(Hospital, user.hospital_id)
    try:
        consent = consent_notify(db, hospital, artefact)
    except (KeyError, TypeError) as error:
        raise HTTPException(422, "Consent artefact is incomplete") from error
    db.commit()
    if not consent: raise HTTPException(409, "Consent notification failed scope checks")
    return {"id": consent.id, "status": consent.status}

@router.post("/api/hip/simulate/health-information")
def simulate_health_information(data: SimulationShare, user: User = Depends(require("hip:manage")),
                                db: Session = Depends(get_db)):
    simulation_enabled()
    consent = db.scalar(select(HIPConsent).where(HIPConsent.consent_id == data.consent_id,
        HIPConsent.hospital_id == user.hospital_id))
    if not consent: raise HTTPException(404, "Consent not found")
    result = share(db, consent, naive_utc(data.date_from), naive_utc(data.date_to),
        data.public_key, data.nonce)
    audit(db, user, "hip.data_transfer", "hip_consent", consent.id,
          {"delivered": len(result["entries"]), "requested": len(consent.care_contexts)})
    db.commit()
    return result

