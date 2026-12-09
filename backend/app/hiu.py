"""ABDM simulation, HIU side: this hospital requests a patient's records from other hospitals.

Flow: consent request -> patient (or staff simulation) grants it -> each provider HIP checks the consent
artefact and sends encrypted records -> records are checked, sealed at rest and erased at "erase at" time
or when consent is revoked.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from uuid import uuid4
from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.abdm import (HI_LABELS, HI_TYPES, MODE, PURPOSES, consent_notify, decrypt, describe, encrypt,
                      enforce_retention, hip_id, hiu_id, naive_utc, new_keys, scope_dates, share, simulation_enabled)
from app.config import settings
from app.database import get_db
from app.fhir_records import has_errors, precheck_bundle, validate_bundle
from app.models import (CareContext, Doctor, HIPConsent, HIUConsentArtefact, HIUConsentRequest, HIUDataRequest,
                        Hospital, Patient, RetrievedRecord, User, utcnow)
from app.schemas import DecisionInput, RequestInput
from app.security import require, seal, unseal
from app.services import audit, current_doctor, get_or_404, page_params, paginate

router = APIRouter(tags=["ABDM HIU simulation"])
SIMULATED_HIP = "SIM_HIP_SUNRISE"
SIMULATED_NAME = "Sunrise Clinic (SIMULATED)"
# Records the simulated external clinic can send: (record type, date, content)
SUNRISE_SAMPLES = [
    ("OPConsultRecord", "2025-02-01", {"conditions": [{"text": "Type 2 diabetes mellitus"}],
                                       "text": {"chief_complaint": "Synthetic diabetes review"}}),
    ("PrescriptionRecord", "2025-02-01", {"medications": [{"name": "Metformin", "dosage": "500 mg", "route": "oral",
                                                           "frequency": "BD", "duration_days": 30}]}),
    ("DiagnosticReportRecord", "2025-02-01", {"reports": [{"name": "HbA1c", "conclusion": "Synthetic elevated result",
                                                           "results": [{"test_name": "HbA1c", "value": 8.1,
                                                                        "unit": "%"}]}]}),
    ("DiagnosticReportRecord", "2025-05-01", {"reports": [{"name": "HbA1c", "conclusion": "Synthetic follow-up result",
                                                           "results": [{"test_name": "HbA1c", "value": 7.2,
                                                                        "unit": "%"}]}]}),
    ("DischargeSummaryRecord", "2025-06-01", {"encounter": {"start": "2025-05-28", "end": "2025-06-01", "inpatient": True},
                                              "conditions": [{"text": "Pneumonia"}],
                                              "text": {"chief_complaint": "Synthetic fever",
                                                       "hospital_course": "Synthetic inpatient care"}}),
]


def request_view(row: HIUConsentRequest) -> dict:
    return {"id": row.id, "patient_id": row.patient_id, "abha_address": row.abha_address,
            "purpose_code": row.purpose_code, "hi_types": row.hi_types, "date_from": row.date_from,
            "date_to": row.date_to, "data_erase_at": row.data_erase_at, "reason": row.reason, "status": row.status,
            "status_message": row.status_message, "created_at": row.created_at}


def accept_artefact(request: HIUConsentRequest, hospital: Hospital, artefact: dict) -> bool:
    """The HIU only accepts an artefact that stays inside what it asked for."""
    start, end, erase = scope_dates(artefact)
    return (artefact["hiuId"] == hiu_id(hospital) and artefact["patientReference"] == request.abha_address
            and artefact["purpose"] == request.purpose_code and set(artefact["hiTypes"]) <= set(request.hi_types)
            and bool(artefact["careContexts"]) and request.date_from <= start and end <= request.date_to
            and erase <= request.data_erase_at and erase > utcnow())


# ---------- Receiving records ----------

def new_transfer(db: Session, artefact_id: int, public: str, nonce: str) -> tuple[HIUDataRequest, str]:
    """A data request with a one-time push token. Only the token's hash is stored."""
    token = secrets.token_urlsafe(32)
    transfer = HIUDataRequest(artefact_id=artefact_id, request_id=str(uuid4()), transaction_id=str(uuid4()),
                              push_token=hashlib.sha256(token.encode()).hexdigest(),
                              key_material={"dhPublicKey": {"keyValue": public}, "nonce": nonce},
                              status="pending", expires_at=utcnow() + timedelta(hours=24))
    db.add(transfer)
    db.flush()
    return transfer, token


def use_transfer_token(transfer: HIUDataRequest, token: str) -> None:
    """Accept a push only once, before it expires, and only with the right token (replay protection)."""
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    if (transfer.status != "pending" or transfer.expires_at <= utcnow()
            or not secrets.compare_digest(token_hash, transfer.push_token)):
        raise HTTPException(409, "The one-time transfer token expired")
    transfer.status = "used"


def store_received(db: Session, row: HIUConsentRequest, artefact: HIUConsentArtefact, transfer: HIUDataRequest,
                   item: dict, private, nonce: str, record_date: datetime, source_id: str, source_name: str) -> bool:
    """Decrypt and check one received record, then store it sealed. Returns False if it is rejected."""
    if item.get("careContextReference") not in artefact.care_contexts:
        return False
    material = item.get("keyMaterial", {})
    try:
        plain = decrypt(item["content"], private, material["dhPublicKey"]["keyValue"], nonce, material["nonce"])
        bundle = json.loads(plain)
    except (ValueError, KeyError, TypeError, InvalidTag):
        return False
    if (bundle.get("resourceType") != "Bundle" or bundle.get("type") != "document"
            or hashlib.md5(plain).hexdigest() != item.get("checksum")):
        return False
    facts = describe(bundle)
    issues = precheck_bundle(bundle)
    db.add(RetrievedRecord(hospital_id=row.hospital_id, patient_id=row.patient_id, data_request_id=transfer.id,
                           consent_artefact_id=artefact.id, source_hip_id=source_id, source_name=source_name,
                           care_context_reference=item["careContextReference"], record_type=facts["record_type"],
                           category=facts["category"], record_date=record_date, content=seal(plain.decode()),
                           checksum_ok=True, validation_status="invalid" if has_errors(issues) else "not_validated",
                           validation_issues=issues, erase_at=row.data_erase_at))
    return True


def finish_request(db: Session, row: HIUConsentRequest, received: int, provider_count: int) -> None:
    if received:
        row.status = "received"
        row.status_message = f"{received} record(s) received from {provider_count} provider(s)"
    else:
        row.status = "failed"
        row.status_message = "No records passed secure transfer checks"
    row.updated_at = utcnow()
    audit(db, None, "hiu.data_received", "hiu_consent_request", row.id,
          {"record_count": received, "provider_count": provider_count}, hospital_id=row.hospital_id)


def external_demo(db: Session, row: HIUConsentRequest, granted_types: set[str]) -> int:
    """With only one hospital in the network, a simulated external clinic sends synthetic records instead."""
    from app.fhir import ClinicalContent, build_bundle  # imported here: only needed for this simulation
    selected = []
    for number, (kind, date, extra) in enumerate(SUNRISE_SAMPLES):
        in_range = row.date_from.date() <= datetime.fromisoformat(date).date() <= row.date_to.date()
        if HI_TYPES[kind] in granted_types and in_range:
            selected.append((number, kind, date, extra))
    if not selected:
        raise HTTPException(409, "No simulated external records match the consent scope")
    references = [f"SUNRISE-{number}" for number, kind, date, extra in selected]
    artefact = HIUConsentArtefact(consent_request_id=row.id, artefact_id=str(uuid4()), status="valid",
                                  hip_id=SIMULATED_HIP, hi_types=sorted(granted_types), care_contexts=references,
                                  date_from=row.date_from, date_to=row.date_to, data_erase_at=row.data_erase_at,
                                  detail={"mode": MODE, "source": SIMULATED_NAME, "careContexts": references})
    db.add(artefact)
    db.flush()
    hiu_private, hiu_public, hiu_nonce = new_keys()
    transfer, token = new_transfer(db, artefact.id, hiu_public, hiu_nonce)
    use_transfer_token(transfer, token)
    count = 0
    for number, kind, date, extra in selected:
        content = ClinicalContent(record_type=kind, key=f"sunrise-{number}", title=f"Synthetic {kind}", date=date,
                                  patient={"patient_code": "SUNRISE-1", "name": "Synthetic Patient", "gender": "U"},
                                  doctor={"name": "Synthetic Doctor", "registration_number": "SUN-REG-1"},
                                  organization={"name": SIMULATED_NAME, "code": "SUNRISE"}, **extra)
        bundle = build_bundle(content)
        if kind == "DiagnosticReportRecord":
            # Give the HbA1c results a LOINC code so the lab trend view can compare them.
            for entry in bundle["entry"]:
                if entry["resource"]["resourceType"] == "Observation":
                    entry["resource"]["code"]["coding"] = [{"system": "http://loinc.org", "code": "4548-4",
                                                            "display": "Hemoglobin A1c/Hemoglobin.total in Blood"}]
        plain = json.dumps(bundle, separators=(",", ":")).encode()
        hip_private, hip_public, hip_nonce = new_keys()
        item = {"careContextReference": f"SUNRISE-{number}",
                "content": encrypt(plain, hip_private, hiu_public, hip_nonce, hiu_nonce),
                "checksum": hashlib.md5(plain).hexdigest(),
                "keyMaterial": {"dhPublicKey": {"keyValue": hip_public}, "nonce": hip_nonce}}
        if store_received(db, row, artefact, transfer, item, hiu_private, hiu_nonce, datetime.fromisoformat(date),
                          SIMULATED_HIP, SIMULATED_NAME):
            count += 1
    transfer.pages_received = 1
    artefact.fetched_at = utcnow()
    finish_request(db, row, count, 1)
    return count


def decide_consent(db: Session, row: HIUConsentRequest, granted_types: set[str]) -> int:
    """The patient granted consent: fetch the records from every other hospital that has linked ones."""
    hospital = db.get(Hospital, row.hospital_id)
    contexts = db.scalars(select(CareContext).where(
        CareContext.link_status == "linked", CareContext.linked_abha_address == row.abha_address,
        CareContext.hi_type.in_(granted_types), CareContext.record_date >= row.date_from,
        CareContext.record_date <= row.date_to, CareContext.hospital_id != row.hospital_id)).all()
    providers = {}  # hospital id -> its care contexts
    for context in contexts:
        if db.get(Hospital, context.hospital_id).is_active:
            providers.setdefault(context.hospital_id, []).append(context)
    if not settings.record_sealing_key:
        raise HTTPException(503, "Configure RECORD_SEALING_KEY before receiving health records")
    if not providers:
        active = db.scalars(select(Hospital.id).where(Hospital.is_active.is_(True))).all()
        if len(active) == 1:
            return external_demo(db, row, granted_types)
        raise HTTPException(409, "No other hospital has linked records in this consent scope. "
                                 "Link them on that hospital's ABDM HIP page first.")
    received = 0
    for provider_id, provider_contexts in providers.items():
        provider = db.get(Hospital, provider_id)
        artefact = {"consentId": str(uuid4()), "hipId": hip_id(provider), "hiuId": hiu_id(hospital),
                    "patientReference": row.abha_address, "purpose": row.purpose_code,
                    "hiTypes": sorted({context.hi_type for context in provider_contexts}),
                    "careContexts": [context.reference for context in provider_contexts],
                    "permission": {"accessMode": "VIEW", "dateFrom": row.date_from.isoformat(),
                                   "dateTo": row.date_to.isoformat(), "dataEraseAt": row.data_erase_at.isoformat()}}
        # Both sides check the artefact: the HIP when notified, the HIU before asking for data.
        consent = consent_notify(db, provider, artefact)
        valid = bool(consent and consent.status == "GRANTED" and accept_artefact(row, hospital, artefact))
        stored = HIUConsentArtefact(consent_request_id=row.id, artefact_id=artefact["consentId"],
                                    status="valid" if valid else "invalid",
                                    status_message=None if valid else "Consent artefact did not match the request",
                                    hip_id=hip_id(provider), hi_types=artefact["hiTypes"],
                                    care_contexts=artefact["careContexts"], date_from=row.date_from,
                                    date_to=row.date_to, data_erase_at=row.data_erase_at, detail=artefact)
        db.add(stored)
        db.flush()
        if not valid:
            continue
        private, public, nonce = new_keys()
        transfer, token = new_transfer(db, stored.id, public, nonce)
        response = share(db, consent, row.date_from, row.date_to, public, nonce)
        audit(db, None, "hip.data_transfer", "hip_consent", consent.id,
              {"delivered": len(response["entries"]), "requested": len(consent.care_contexts)}, hospital_id=provider.id)
        use_transfer_token(transfer, token)
        transfer.pages_received = 1
        transfer.status_message = response["message"]
        contexts_by_reference = {}
        for context in provider_contexts:
            contexts_by_reference.setdefault(context.reference, context)
        for item in response["entries"]:
            context = contexts_by_reference.get(item.get("careContextReference"))
            if context and store_received(db, row, stored, transfer, item, private, nonce, context.record_date,
                                          hip_id(provider), provider.name):
                received += 1
        stored.fetched_at = utcnow()
    finish_request(db, row, received, len(providers))
    return received


def revoke_consent(db: Session, row: HIUConsentRequest) -> None:
    """Revoke at both ends and erase every copy received under the consent."""
    if row.status not in {"granted", "retrieving", "received"}:
        raise HTTPException(409, "Only an active consent can be revoked")
    for artefact in row.artefacts:
        artefact.status = "revoked"
        consent = db.scalar(select(HIPConsent).where(HIPConsent.consent_id == artefact.artefact_id))
        if consent:
            consent_notify(db, db.get(Hospital, consent.hospital_id), {"consentId": consent.consent_id, "status": "REVOKED"})
        db.execute(delete(RetrievedRecord).where(RetrievedRecord.consent_artefact_id == artefact.id))
    row.status = "revoked"
    row.status_message = "Consent revoked and received copies erased"


# ---------- Routes ----------

@router.post("/api/hiu/requests", status_code=201)
def new_request(data: RequestInput, request: Request, user: User = Depends(require("hiu:request")),
                db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, data.patient_id, user.hospital_id)
    if not patient.abha_verified or not patient.abha_address:
        raise HTTPException(409, "Verify the patient's ABHA before requesting records")
    if data.purpose_code not in PURPOSES or not set(data.hi_types) <= set(HI_LABELS):
        raise HTTPException(422, "Choose a supported purpose and record type")
    start, end = naive_utc(data.date_from), naive_utc(data.date_to)
    erase = naive_utc(data.erase_at or utcnow() + timedelta(days=30))
    if start > end or end > utcnow() + timedelta(days=1) or erase <= utcnow():
        raise HTTPException(422, "Choose a valid record date range and a future erase date")
    if data.requester_doctor_id:
        doctor = get_or_404(db, Doctor, data.requester_doctor_id, user.hospital_id)
    else:
        doctor = current_doctor(db, user)
    if not doctor.is_active:
        raise HTTPException(422, "Requester doctor must be active")
    hi_types = []
    for hi_type in data.hi_types:  # remove duplicates, keep the order
        if hi_type not in hi_types:
            hi_types.append(hi_type)
    row = HIUConsentRequest(hospital_id=user.hospital_id, patient_id=patient.id, requested_by_id=user.id,
                            requester_doctor_id=doctor.id, abha_address=patient.abha_address,
                            purpose_code=data.purpose_code, hi_types=hi_types, date_from=start, date_to=end,
                            data_erase_at=erase, reason=data.reason, request_id=str(uuid4()),
                            consent_request_id=str(uuid4()), status="pending_consent",
                            status_message="Waiting for the patient to grant or deny consent in their ABHA app")
    db.add(row)
    db.flush()
    audit(db, user, "hiu.consent_request", "hiu_consent_request", row.id,
          {"hi_type_count": len(row.hi_types), "purpose": row.purpose_code}, request)
    db.commit()
    return request_view(row)


@router.get("/api/hiu/dashboard")
def hiu_dashboard(user: User = Depends(require("hiu:read")), db: Session = Depends(get_db)):
    enforce_retention(db, user.hospital_id)
    requests = db.scalars(select(HIUConsentRequest).where(HIUConsentRequest.hospital_id == user.hospital_id)).all()
    counts = {}
    for row in requests:
        counts[row.status] = counts.get(row.status, 0) + 1
    records = db.scalar(select(func.count(RetrievedRecord.id)).where(RetrievedRecord.hospital_id == user.hospital_id))
    return {"mode": MODE, "staff_simulation_enabled": settings.allow_staff_consent_simulation, "requests": counts,
            "records": records, "purposes": PURPOSES, "hi_types": HI_LABELS}


@router.get("/api/hiu/requests")
def hiu_requests(status: str | None = None, patient_id: int | None = None, paging: tuple = Depends(page_params),
                 user: User = Depends(require("hiu:read")), db: Session = Depends(get_db)):
    enforce_retention(db, user.hospital_id)
    query = select(HIUConsentRequest).where(HIUConsentRequest.hospital_id == user.hospital_id)
    if status:
        query = query.where(HIUConsentRequest.status == status)
    if patient_id:
        query = query.where(HIUConsentRequest.patient_id == patient_id)
    return paginate(db, query.order_by(HIUConsentRequest.created_at.desc()), paging, request_view)


@router.get("/api/hiu/requests/{request_id}")
def hiu_request_detail(request_id: int, user: User = Depends(require("hiu:read")), db: Session = Depends(get_db)):
    enforce_retention(db, user.hospital_id)
    row = get_or_404(db, HIUConsentRequest, request_id, user.hospital_id)
    result = request_view(row)
    result["artefacts"] = []
    result["data_requests"] = []
    events = [{"event": "request_created", "at": row.created_at}, {"event": row.status, "at": row.updated_at}]
    for artefact in row.artefacts:
        hip_name = db.scalar(select(Hospital.name).where(Hospital.abdm_hip_id == artefact.hip_id))
        result["artefacts"].append({"id": artefact.id, "hip_id": artefact.hip_id, "hip_name": hip_name or artefact.hip_id,
                                    "status": artefact.status, "care_contexts": artefact.care_contexts,
                                    "status_message": artefact.status_message})
        transfers = db.scalars(select(HIUDataRequest).where(HIUDataRequest.artefact_id == artefact.id)).all()
        for transfer in transfers:
            result["data_requests"].append({"id": transfer.id, "status": transfer.status,
                                            "message": transfer.status_message, "created_at": transfer.created_at})
        if artefact.fetched_at:
            events.append({"event": f"data_fetched_from_{artefact.hip_id}", "at": artefact.fetched_at})
    result["events"] = sorted(events, key=lambda event: event["at"])
    return result


@router.post("/api/hiu/simulate/requests/{request_id}/decide")
def simulate_request_decision(request_id: int, data: DecisionInput, request: Request,
                              user: User = Depends(require("hiu:request")), db: Session = Depends(get_db)):
    simulation_enabled()
    row = get_or_404(db, HIUConsentRequest, request_id, user.hospital_id)
    if row.status != "pending_consent":
        raise HTTPException(409, "Consent was already decided")
    if data.grant:
        types = set(data.hi_types or row.hi_types)
        if not types or not types <= set(row.hi_types):
            raise HTTPException(422, "Invalid granted categories")
        decide_consent(db, row, types)
    else:
        row.status = "denied"
        row.status_message = "Consent denied in staff simulation"
    audit(db, user, "hiu.staff_simulation_decision", "hiu_consent_request", row.id, {"grant": data.grant}, request)
    db.commit()
    return request_view(row)


@router.post("/api/hiu/simulate/requests/{request_id}/revoke")
def simulate_request_revoke(request_id: int, request: Request, user: User = Depends(require("hiu:request")),
                            db: Session = Depends(get_db)):
    simulation_enabled()
    row = get_or_404(db, HIUConsentRequest, request_id, user.hospital_id)
    revoke_consent(db, row)
    audit(db, user, "hiu.staff_simulation_revoke", "hiu_consent_request", row.id, {}, request)
    db.commit()
    return request_view(row)


def lab_trends(points: dict) -> list[dict]:
    """Observations measured at least twice. A change is only given when units match and values are numbers."""
    trends = []
    for key, values in points.items():
        if len(values) < 2:
            continue
        values.sort(key=lambda item: item["date"])
        units = {item["unit"] for item in values}
        comparable = len(units) == 1
        for item in values:
            if not isinstance(item["value"], (int, float)):
                comparable = False
        change = values[-1]["value"] - values[0]["value"] if comparable else None
        trends.append({"key": key, "points": values, "comparable": comparable, "change": change})
    return trends


@router.get("/api/hiu/patients/{patient_id}/records")
def hiu_patient_records(patient_id: int, request: Request, user: User = Depends(require("hiu:records")),
                        db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    enforce_retention(db, user.hospital_id)
    rows = db.scalars(select(RetrievedRecord).where(RetrievedRecord.hospital_id == user.hospital_id,
                                                    RetrievedRecord.patient_id == patient_id)
                      .order_by(RetrievedRecord.record_date.desc())).all()
    records = []
    timeline = []
    points = {}  # observation code -> its values over time
    for row in rows:
        facts = describe(json.loads(unseal(row.content)))
        summary = {"id": row.id, "source_name": row.source_name, "category": row.category,
                   "record_date": row.record_date, "checksum_ok": row.checksum_ok,
                   "validation_status": row.validation_status, "erase_at": row.erase_at}
        records.append(summary)
        event = dict(summary)
        event.update(conditions=facts["conditions"][:3], medications=facts["medications"][:3],
                     reports=facts["reports"][:2])
        timeline.append(event)
        for item in facts["observations"]:
            if item["value"] is not None:
                key = item["code"] or str(item["name"]).lower()
                points.setdefault(key, []).append({"date": row.record_date, "value": item["value"], "unit": item["unit"]})
    audit(db, user, "hiu.records_view", "patient", patient.id, {"record_count": len(rows)}, request)
    db.commit()
    return {"patient": {"id": patient.id, "name": patient.full_name}, "records": records, "timeline": timeline,
            "lab_trends": lab_trends(points)}


@router.get("/api/hiu/records/{record_id}")
def hiu_record(record_id: int, request: Request, user: User = Depends(require("hiu:records")),
               db: Session = Depends(get_db)):
    enforce_retention(db, user.hospital_id)
    row = get_or_404(db, RetrievedRecord, record_id, user.hospital_id)
    bundle = json.loads(unseal(row.content))
    audit(db, user, "hiu.record_view", "retrieved_record", row.id, {}, request)
    db.commit()
    return {"record": {"id": row.id, "source_name": row.source_name, "category": row.category,
                       "record_date": row.record_date, "validation_status": row.validation_status,
                       "checksum_ok": row.checksum_ok},
            "facts": describe(bundle), "validation_issues": row.validation_issues, "original": bundle}


@router.post("/api/hiu/records/{record_id}/validate")
def hiu_validate(record_id: int, request: Request, user: User = Depends(require("hiu:records")),
                 db: Session = Depends(get_db)):
    enforce_retention(db, user.hospital_id)
    row = get_or_404(db, RetrievedRecord, record_id, user.hospital_id)
    bundle = json.loads(unseal(row.content))
    fingerprint = hashlib.sha256(row.content.encode()).hexdigest()
    db.commit()  # do not hold the database while the validator runs
    status, issues, validator = validate_bundle(bundle)
    local_issues = precheck_bundle(bundle)
    if status == "valid" and has_errors(local_issues):
        status = "invalid"
    # The record may have been erased (revoked consent, retention) while the validator was running.
    db.expire_all()
    row = db.scalar(select(RetrievedRecord).where(RetrievedRecord.id == record_id,
                                                  RetrievedRecord.hospital_id == user.hospital_id,
                                                  RetrievedRecord.erase_at > utcnow()))
    if not row or hashlib.sha256(row.content.encode()).hexdigest() != fingerprint:
        raise HTTPException(409, "The received record changed or was erased during validation")
    row.validation_status = status
    row.validation_issues = local_issues + issues
    audit(db, user, "hiu.record_validate", "retrieved_record", row.id, {"status": status, "issue_count": len(issues)},
          request)
    db.commit()
    return {"id": row.id, "validation_status": status, "validation_issues": issues, "validator": validator}
