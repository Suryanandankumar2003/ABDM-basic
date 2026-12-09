"""ABDM simulation, shared parts and the HIP side (this hospital as a Health Information Provider).

HIP flow: verify the patient's ABHA -> turn valid FHIR records into care contexts -> link them to the ABHA
-> receive a consent artefact -> encrypt the consented records for the requesting HIU.
Transfers use the ABDM scheme: X25519 key agreement, HKDF-SHA256 key derivation and AES-GCM encryption.
"""
import base64
import hashlib
import json
import secrets
from datetime import datetime, timezone
from uuid import uuid4
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.config import PROJECT_ROOT, settings
from app.database import get_db
from app.demo import DEMO_PATIENTS
from app.fhir_records import current_source_approved, java_executable
from app.models import (AuditLog, CareContext, FHIRRecord, HIPConsent, HIPPatientLink, Hospital, Patient,
                        RetrievedRecord, User, utcnow)
from app.schemas import LinkInput, SimulationABHA, SimulationShare
from app.security import require
from app.services import audit, get_or_404, page_params, paginate

router = APIRouter(tags=["ABDM HIP simulation"])
MODE = "simulation"
# FHIR record type -> ABDM health information type
HI_TYPES = {"OPConsultRecord": "OPConsultation", "PrescriptionRecord": "Prescription",
            "DiagnosticReportRecord": "DiagnosticReport", "DischargeSummaryRecord": "DischargeSummary",
            "ImmunizationRecord": "ImmunizationRecord", "WellnessRecord": "WellnessRecord",
            "HealthDocumentRecord": "HealthDocumentRecord"}
HI_LABELS = {"OPConsultation": "OP consultation", "Prescription": "Prescription",
             "DiagnosticReport": "Lab report", "DischargeSummary": "Discharge summary",
             "ImmunizationRecord": "Immunization", "WellnessRecord": "Wellness record",
             "HealthDocumentRecord": "Health document"}
PURPOSES = {"CAREMGT": "Care Management", "BTG": "Break the Glass", "PUBHLTH": "Public Health",
            "HPAYMT": "Healthcare Payment", "DSRCH": "Disease Specific Healthcare Research",
            "PATRQT": "Self Requested"}


# ---------- Shared helpers ----------

def hip_id(hospital: Hospital) -> str:
    return hospital.abdm_hip_id or settings.abdm_hip_id or "SIM_HIP_001"


def hiu_id(hospital: Hospital) -> str:
    return hospital.abdm_hiu_id or settings.abdm_hiu_id or "SIM_HIU_LOCAL"


def naive_utc(value: datetime) -> datetime:
    """The database stores UTC times without a time zone."""
    if value.tzinfo:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def simulation_enabled() -> None:
    if not settings.allow_staff_consent_simulation:
        raise HTTPException(403, "Staff consent simulation is disabled")


def abha_of(user: User) -> str:
    """The ABHA address of a patient portal account."""
    if user.role_code != "patient" or user.hospital_id is not None:
        raise HTTPException(404, "ABHA account not found")
    return user.username.lower()


def registry(identifier: str, db: Session) -> dict | None:
    """Simulated ABHA registry: the demo patients, plus patients whose ABHA a hospital has verified."""
    address = identifier.lower()
    number = identifier.replace("-", "")
    for name, gender, birth, mobile, demo_address, demo_number, codes in DEMO_PATIENTS:
        if address == demo_address or number == demo_number:
            return {"name": name, "gender": gender, "date_of_birth": birth.isoformat(), "year_of_birth": birth.year,
                    "mobile": mobile, "abha_address": demo_address, "abha_number": demo_number,
                    "address_line": None, "city": None, "state": None, "pincode": None}
    patient = db.scalar(select(Patient).where(Patient.abha_verified.is_(True),
                                              (Patient.abha_address == address) | (Patient.abha_number == number)))
    if not patient:
        return None
    return {"name": patient.full_name, "gender": patient.gender,
            "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            "year_of_birth": patient.year_of_birth, "mobile": patient.mobile, "abha_address": patient.abha_address,
            "abha_number": patient.abha_number, "address_line": patient.address_line, "city": patient.city,
            "state": patient.state, "pincode": patient.pincode}


def enforce_retention(db: Session, hospital_id: int) -> None:
    """Erase received records whose consent "erase at" time has passed."""
    db.execute(delete(RetrievedRecord).where(RetrievedRecord.hospital_id == hospital_id,
                                             RetrievedRecord.erase_at <= utcnow()))
    db.commit()


# ---------- Transfer encryption (X25519 + HKDF-SHA256 + AES-GCM) ----------

def new_keys() -> tuple[X25519PrivateKey, str, str]:
    """A fresh key pair for one transfer: (private key, base64 public key, base64 32-byte nonce)."""
    private = X25519PrivateKey.generate()
    public = base64.b64encode(private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    nonce = base64.b64encode(secrets.token_bytes(32)).decode()
    return private, public, nonce


def exchange_key(private: X25519PrivateKey, peer_public: str, own_nonce: str, peer_nonce: str) -> tuple[bytes, bytes]:
    """Derive the AES key and IV both sides can compute: X25519 shared secret -> HKDF-SHA256.

    The two nonces are XOR-ed; the first 20 bytes are the HKDF salt and the last 12 bytes the AES-GCM IV.
    """
    try:
        public = base64.b64decode(peer_public, validate=True)
        first = base64.b64decode(own_nonce, validate=True)
        second = base64.b64decode(peer_nonce, validate=True)
        if len(public) != 32 or len(first) != 32 or len(second) != 32:
            raise ValueError("invalid key material")
        shared = private.exchange(X25519PublicKey.from_public_bytes(public))
        mixed = bytes(a ^ b for a, b in zip(first, second))
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=mixed[:20], info=None).derive(shared)
        return key, mixed[-12:]
    except (ValueError, TypeError) as error:
        raise HTTPException(422, "Invalid exchange key material") from error


def encrypt(plain: bytes, private, peer_public: str, own_nonce: str, peer_nonce: str) -> str:
    key, iv = exchange_key(private, peer_public, own_nonce, peer_nonce)
    return base64.b64encode(AESGCM(key).encrypt(iv, plain, None)).decode()


def decrypt(ciphertext: str, private, peer_public: str, own_nonce: str, peer_nonce: str) -> bytes:
    """Raises cryptography's InvalidTag when the ciphertext was changed."""
    key, iv = exchange_key(private, peer_public, own_nonce, peer_nonce)
    return AESGCM(key).decrypt(iv, base64.b64decode(ciphertext, validate=True), None)


# ---------- Reading a received bundle ----------

def first_of_type(resources: list[dict], kind: str) -> dict:
    for resource in resources:
        if resource.get("resourceType") == kind:
            return resource
    return {}


def observation_facts(item: dict) -> dict:
    code = item.get("code", {})
    first_coding = code.get("coding", [{}])[0]
    value = item.get("valueQuantity", {})
    return {"name": code.get("text") or first_coding.get("display"),
            "value": value.get("value", item.get("valueString")), "unit": value.get("unit"),
            "code": first_coding.get("code"), "category": item.get("category"),
            "reference_range": item.get("referenceRange", []), "interpretation": item.get("interpretation", []),
            "components": item.get("component", [])}


def describe(bundle: dict) -> dict:
    """A readable summary of a FHIR document bundle (conditions, medicines, results...) for the HIU pages."""
    resources = [row["resource"] for row in bundle.get("entry", [])]
    composition = first_of_type(resources, "Composition")
    organization = first_of_type(resources, "Organization")
    profile = composition.get("meta", {}).get("profile", [""])[0].rsplit("/", 1)[-1]
    facts = {"record_type": profile, "category": HI_LABELS.get(HI_TYPES.get(profile), "Health record"),
             "title": composition.get("title"), "date": composition.get("date"), "source": organization.get("name"),
             "authors": composition.get("author", []), "conditions": [], "medications": [], "observations": [],
             "reports": [], "immunizations": [], "allergies": [], "sections": []}
    for item in resources:
        kind = item.get("resourceType")
        if kind == "Condition":
            facts["conditions"].append({"text": item.get("code", {}).get("text"),
                                        "coding": item.get("code", {}).get("coding", []),
                                        "status": item.get("clinicalStatus")})
        elif kind == "MedicationRequest":
            facts["medications"].append({"name": item.get("medicationCodeableConcept", {}).get("text"),
                                         "status": item.get("status"), "dosage": item.get("dosageInstruction", [])})
        elif kind == "Observation":
            facts["observations"].append(observation_facts(item))
        elif kind == "DiagnosticReport":
            facts["reports"].append({"name": item.get("code", {}).get("text"), "conclusion": item.get("conclusion")})
        elif kind == "Immunization":
            facts["immunizations"].append(item.get("vaccineCode", {}).get("text"))
        elif kind == "AllergyIntolerance":
            facts["allergies"].append(item.get("code", {}).get("text"))
    for section in composition.get("section", []):
        facts["sections"].append(section.get("title"))
    return facts


# ---------- HIP: care contexts, consent and sharing ----------

def sync_contexts(db: Session, hospital_id: int, patient_id: int) -> None:
    """Create a care context for every valid FHIR record of an approved source that has none yet."""
    hospital = db.get(Hospital, hospital_id)
    records = db.scalars(select(FHIRRecord).where(FHIRRecord.hospital_id == hospital_id,
                                                  FHIRRecord.patient_id == patient_id,
                                                  FHIRRecord.validation_status == "valid")).all()
    for record in records:
        if not current_source_approved(db, record):
            continue
        if db.scalar(select(CareContext.id).where(CareContext.fhir_record_id == record.id)):
            continue
        composition = record.bundle["entry"][0]["resource"]
        date_text = composition.get("date") or record.generated_at.isoformat()
        record_date = naive_utc(datetime.fromisoformat(date_text.replace("Z", "+00:00")))
        hi_type = HI_TYPES[record.record_type]
        db.add(CareContext(hospital_id=hospital_id, patient_id=patient_id, fhir_record_id=record.id,
                           reference=f"{hospital.code}-{record.source_type.upper()}-{record.source_id}",
                           display=f"{HI_LABELS[hi_type]} - {record_date.date()}", hi_type=hi_type,
                           record_date=record_date))
    db.flush()


def context_view(context: CareContext) -> dict:
    return {"id": context.id, "patient_id": context.patient_id, "reference": context.reference,
            "display": context.display, "hi_type": context.hi_type, "record_date": context.record_date,
            "link_status": context.link_status, "linked_abha_address": context.linked_abha_address,
            "fhir_record_id": context.fhir_record_id}


def scope_dates(artefact: dict) -> tuple[datetime, datetime, datetime]:
    """(date from, date to, erase at) of a consent artefact."""
    try:
        permission = artefact["permission"]
        start = naive_utc(datetime.fromisoformat(permission["dateFrom"]))
        end = naive_utc(datetime.fromisoformat(permission["dateTo"]))
        erase = naive_utc(datetime.fromisoformat(permission["dataEraseAt"]))
    except (KeyError, ValueError, TypeError) as error:
        raise HTTPException(422, "Consent artefact has invalid dates") from error
    return start, end, erase


def consent_matches(hospital: Hospital, artefact: dict, contexts: list[CareContext], patient_ids: set,
                    start: datetime, end: datetime, erase: datetime) -> bool:
    """A consent is only granted when it names this HIP, only linked contexts of one patient, and a valid period."""
    if artefact["hipId"] != hip_id(hospital):
        return False
    if len(contexts) != len(set(artefact["careContexts"])) or len(patient_ids) != 1:
        return False
    for context in contexts:
        if context.link_status != "linked" or context.linked_abha_address != artefact["patientReference"]:
            return False
    if not artefact["hiTypes"] or not set(artefact["hiTypes"]) <= set(HI_LABELS):
        return False
    return start <= end and erase > utcnow()


def consent_notify(db: Session, hospital: Hospital, artefact: dict) -> HIPConsent | None:
    """Handle a consent notification: store a new consent, or record that one was revoked/expired/denied."""
    existing = db.scalar(select(HIPConsent).where(HIPConsent.hospital_id == hospital.id,
                                                  HIPConsent.consent_id == artefact.get("consentId")))
    if artefact.get("status", "GRANTED") != "GRANTED":
        if not existing or artefact["status"] not in {"REVOKED", "EXPIRED", "DENIED"}:
            return None
        existing.status = artefact["status"]
        existing.updated_at = utcnow()
        audit(db, None, "hip.consent_notify", "hip_consent", existing.id, {"status": existing.status},
              hospital_id=hospital.id)
        return existing
    if existing:
        # A repeated notification is only accepted when it is exactly the same artefact.
        return existing if existing.artefact == artefact else None
    start, end, erase = scope_dates(artefact)
    references = artefact["careContexts"]
    contexts = db.scalars(select(CareContext).where(CareContext.reference.in_(references),
                                                    CareContext.hospital_id == hospital.id)).all()
    patient_ids = {context.patient_id for context in contexts}
    valid = consent_matches(hospital, artefact, contexts, patient_ids, start, end, erase)
    status = "GRANTED" if valid else "REJECTED"
    # Built before the checks below so that an incomplete artefact always fails (KeyError -> 422).
    consent = HIPConsent(hospital_id=hospital.id, consent_id=artefact["consentId"],
                         patient_id=contexts[0].patient_id if contexts else 0,
                         abha_address=artefact["patientReference"], hiu_id=artefact["hiuId"],
                         purpose=artefact["purpose"], status=status,
                         status_reason=None if valid else "Consent scope or linked patient did not match",
                         hi_types=artefact["hiTypes"], care_contexts=references, date_from=start, date_to=end,
                         data_erase_at=erase, artefact=artefact)
    if not contexts or len(patient_ids) != 1:
        return None  # nothing at this hospital to record the consent against
    db.add(consent)
    db.flush()
    audit(db, None, "hip.consent_notify", "hip_consent", consent.id, {"status": status, "context_count": len(references)},
          hospital_id=hospital.id)
    return consent


def context_problem(db: Session, consent: HIPConsent, context: CareContext | None, date_from: datetime,
                    date_to: datetime) -> str | None:
    """Why a consented care context may not be sent (checked again at transfer time), or None."""
    if not context or context.link_status != "linked" or context.linked_abha_address != consent.abha_address:
        return "Care context is no longer linked"
    patient = db.get(Patient, context.patient_id)
    if not patient.abha_verified or patient.abha_address != consent.abha_address:
        return "Patient ABHA verification is no longer valid"
    if context.hi_type not in consent.hi_types or not date_from <= context.record_date <= date_to:
        return "Care context is outside the consent scope"
    if context.fhir_record.validation_status != "valid" or not current_source_approved(db, context.fhir_record):
        return "FHIR record is no longer valid"
    return None


def share(db: Session, consent: HIPConsent, date_from: datetime, date_to: datetime, hiu_public: str,
          hiu_nonce: str) -> dict:
    """Encrypt every consented record for the HIU. Each record gets its own HIP key pair and nonce."""
    if (consent.status != "GRANTED" or consent.data_erase_at <= utcnow() or date_from < consent.date_from
            or date_to > consent.date_to or date_from > date_to):
        raise HTTPException(409, "Consent does not allow this transfer")
    exchange_key(X25519PrivateKey.generate(), hiu_public, hiu_nonce, hiu_nonce)  # reject bad key material early
    entries = []
    responses = []
    for reference in consent.care_contexts:
        context = db.scalar(select(CareContext).where(CareContext.hospital_id == consent.hospital_id,
                                                      CareContext.reference == reference))
        reason = context_problem(db, consent, context, date_from, date_to)
        if reason:
            responses.append({"careContextReference": reference, "status": "ERRORED", "reason": reason})
            continue
        plain = json.dumps(context.fhir_record.bundle, separators=(",", ":")).encode()
        private, public, nonce = new_keys()
        entries.append({"careContextReference": reference, "content": encrypt(plain, private, hiu_public, nonce, hiu_nonce),
                        # ABDM's transfer format uses an MD5 checksum; tampering is detected by AES-GCM itself.
                        "checksum": hashlib.md5(plain).hexdigest(),
                        "keyMaterial": {"dhPublicKey": {"keyValue": public}, "nonce": nonce, "cryptoAlg": "ECDH",
                                        "curve": "Curve25519"}})
        responses.append({"careContextReference": reference, "status": "DELIVERED"})
    return {"transactionId": str(uuid4()), "sessionStatus": "TRANSFERRED" if entries else "FAILED",
            "hipId": hip_id(db.get(Hospital, consent.hospital_id)), "entries": entries, "statusResponses": responses,
            "message": f"{len(entries)} of {len(consent.care_contexts)} record(s) encrypted and sent to {consent.hiu_id}",
            "keyMaterial": entries[0]["keyMaterial"] if entries else None}


# ---------- HIP routes ----------

@router.get("/api/hip/status")
def hip_status(user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    hospital = db.get(Hospital, user.hospital_id)
    validator_ready = bool(java_executable() and (PROJECT_ROOT / settings.fhir_validator_jar).is_file())
    contexts = db.scalar(select(func.count(CareContext.id)).where(CareContext.hospital_id == hospital.id))
    consents = db.scalar(select(func.count(HIPConsent.id)).where(HIPConsent.hospital_id == hospital.id))
    return {"mode": MODE, "hip_id": hip_id(hospital), "hiu_id": hiu_id(hospital), "validator_available": validator_ready,
            "care_contexts": contexts, "consents": consents}


@router.get("/api/hip/network")
def hip_network(user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    hospitals = db.scalars(select(Hospital).where(Hospital.is_active.is_(True)).order_by(Hospital.name)).all()
    result = []
    for hospital in hospitals:
        result.append({"id": hospital.id, "name": hospital.name, "hip_id": hip_id(hospital),
                       "hiu_id": hiu_id(hospital), "current": hospital.id == user.hospital_id})
    return result


@router.get("/api/hip/patients/{patient_id}")
def hip_patient(patient_id: int, user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    sync_contexts(db, user.hospital_id, patient_id)
    contexts = db.scalars(select(CareContext).where(CareContext.patient_id == patient_id,
                                                    CareContext.hospital_id == user.hospital_id)
                          .order_by(CareContext.record_date.desc())).all()
    link = db.scalar(select(HIPPatientLink).where(HIPPatientLink.patient_id == patient_id))
    db.commit()
    return {"patient_id": patient.id, "patient_name": patient.full_name, "abha_address": patient.abha_address,
            "abha_verified": patient.abha_verified, "link_status": link.status if link else None,
            "link_message": link.message if link else None,
            "care_contexts": [context_view(context) for context in contexts]}


@router.post("/api/hip/patients/{patient_id}/link-token")
def link_token(patient_id: int, request: Request, user: User = Depends(require("hip:manage")),
               db: Session = Depends(get_db)):
    """Verify the patient against the ABHA registry. A match issues a link token and marks the ABHA verified."""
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
        link = HIPPatientLink(hospital_id=user.hospital_id, patient_id=patient_id, abha_address=patient.abha_address,
                              request_id=str(uuid4()))
        db.add(link)
    link.updated_at = utcnow()
    if same:
        link.status = "verified"
        link.message = "ABHA identity verified"
        link.link_token = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        patient.abha_number = profile["abha_number"]
        patient.abha_verified = True
        patient.abha_verified_at = utcnow()
        patient.abha_verified_by_id = user.id
        patient.abha_verification_method = "abdm_link_token"
    else:
        link.status = "failed"
        link.message = "ABHA account or demographic details do not match"
        link.link_token = None
        patient.abha_verified = False
        patient.abha_verified_at = None
        patient.abha_verified_by_id = None
        patient.abha_verification_method = None
    audit(db, user, "hip.link_token_request", "patient", patient.id, {"status": link.status}, request)
    db.commit()
    return {"status": link.status, "message": link.message, "request_id": link.request_id}


@router.post("/api/hip/patients/{patient_id}/care-contexts/link")
def link_contexts(patient_id: int, data: LinkInput, request: Request, user: User = Depends(require("hip:manage")),
                  db: Session = Depends(get_db)):
    patient = get_or_404(db, Patient, patient_id, user.hospital_id)
    link = db.scalar(select(HIPPatientLink).where(HIPPatientLink.patient_id == patient_id))
    if not link or link.status != "verified" or not link.link_token or not patient.abha_verified:
        raise HTTPException(409, "Verify the patient's ABHA link before linking care contexts")
    sync_contexts(db, user.hospital_id, patient_id)
    contexts = db.scalars(select(CareContext).where(CareContext.id.in_(data.care_context_ids),
                                                    CareContext.hospital_id == user.hospital_id,
                                                    CareContext.patient_id == patient_id)).all()
    if len(contexts) != len(set(data.care_context_ids)):
        raise HTTPException(409, "Choose only unlinked care contexts for this patient")
    for context in contexts:
        if context.link_status != "not_linked":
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
    return {"linked": len(contexts), "care_contexts": [context_view(context) for context in contexts]}


@router.get("/api/hip/care-contexts")
def hip_contexts(patient_id: int | None = None, paging: tuple = Depends(page_params),
                 user: User = Depends(require("hip:read")), db: Session = Depends(get_db)):
    query = select(CareContext).where(CareContext.hospital_id == user.hospital_id)
    if patient_id:
        query = query.where(CareContext.patient_id == patient_id)
    return paginate(db, query.order_by(CareContext.record_date.desc()), paging, context_view)


def hip_consent_view(consent: HIPConsent) -> dict:
    return {"id": consent.id, "consent_id": consent.consent_id, "status": consent.status, "hiu_id": consent.hiu_id,
            "hi_types": consent.hi_types, "care_contexts": consent.care_contexts,
            "data_erase_at": consent.data_erase_at}


@router.get("/api/hip/consents")
def hip_consents(paging: tuple = Depends(page_params), user: User = Depends(require("hip:read")),
                 db: Session = Depends(get_db)):
    query = select(HIPConsent).where(HIPConsent.hospital_id == user.hospital_id).order_by(HIPConsent.created_at.desc())
    result = paginate(db, query, paging, hip_consent_view)
    for item in result["items"]:
        name = db.scalar(select(Hospital.name).where(Hospital.abdm_hiu_id == item["hiu_id"]))
        item["hiu_name"] = name or item["hiu_id"]
    return result


def transfer_view(row: AuditLog) -> dict:
    return {"id": row.id, "consent_id": row.entity_id, "at": row.created_at, "counts": row.details}


@router.get("/api/hip/transactions")
def hip_transactions(paging: tuple = Depends(page_params), user: User = Depends(require("hip:read")),
                     db: Session = Depends(get_db)):
    query = select(AuditLog).where(AuditLog.hospital_id == user.hospital_id, AuditLog.action == "hip.data_transfer")
    return paginate(db, query.order_by(AuditLog.created_at.desc()), paging, transfer_view)


@router.post("/api/hip/simulate/abha")
def simulate_abha(data: SimulationABHA, request: Request, user: User = Depends(require("hip:manage")),
                  db: Session = Depends(get_db)):
    return link_token(data.patient_id, request, user, db)


@router.post("/api/hip/simulate/consent")
def simulate_hip_consent(artefact: dict, user: User = Depends(require("hip:manage")), db: Session = Depends(get_db)):
    simulation_enabled()
    hospital = db.get(Hospital, user.hospital_id)
    try:
        consent = consent_notify(db, hospital, artefact)
    except (KeyError, TypeError) as error:
        raise HTTPException(422, "Consent artefact is incomplete") from error
    db.commit()
    if not consent:
        raise HTTPException(409, "Consent notification failed scope checks")
    return {"id": consent.id, "status": consent.status}


@router.post("/api/hip/simulate/health-information")
def simulate_health_information(data: SimulationShare, user: User = Depends(require("hip:manage")),
                                db: Session = Depends(get_db)):
    simulation_enabled()
    consent = db.scalar(select(HIPConsent).where(HIPConsent.consent_id == data.consent_id,
                                                 HIPConsent.hospital_id == user.hospital_id))
    if not consent:
        raise HTTPException(404, "Consent not found")
    result = share(db, consent, naive_utc(data.date_from), naive_utc(data.date_to), data.public_key, data.nonce)
    audit(db, user, "hip.data_transfer", "hip_consent", consent.id,
          {"delivered": len(result["entries"]), "requested": len(consent.care_contexts)})
    db.commit()
    return result
