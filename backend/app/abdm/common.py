import base64
import secrets
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.config import settings
from app.demo import DEMO_PATIENTS
from app.models import Patient, RetrievedRecord, utcnow

MODE = "simulation"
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

class LinkInput(BaseModel):
    care_context_ids: list[int] = Field(min_length=1)

class RequestInput(BaseModel):
    patient_id: int
    requester_doctor_id: int | None = None
    purpose_code: str
    hi_types: list[str] = Field(min_length=1)
    date_from: datetime
    date_to: datetime
    erase_at: datetime | None = None
    reason: str | None = Field(None, max_length=500)

class DecisionInput(BaseModel):
    grant: bool
    hi_types: list[str] | None = None

class ProfileInput(BaseModel):
    identifier: str

class ProfileDecision(BaseModel):
    approve: bool

class SimulationABHA(BaseModel):
    patient_id: int

class SimulationShare(BaseModel):
    consent_id: str
    date_from: datetime
    date_to: datetime
    public_key: str
    nonce: str

def hip_id(hospital):
    return hospital.abdm_hip_id or settings.abdm_hip_id or "SIM_HIP_001"

def hiu_id(hospital):
    return hospital.abdm_hiu_id or settings.abdm_hiu_id or "SIM_HIU_LOCAL"

def naive_utc(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value

def registry(identifier, db):
    for name, gender, birth, mobile, address, number, codes in DEMO_PATIENTS:
        if identifier.lower() == address or identifier.replace("-", "") == number:
            return {"name": name, "gender": gender, "date_of_birth": birth.isoformat(),
                    "year_of_birth": birth.year, "mobile": mobile, "abha_address": address,
                    "abha_number": number, "address_line": None, "city": None,
                    "state": None, "pincode": None}
    patient = db.scalar(select(Patient).where(Patient.abha_verified.is_(True),
        (Patient.abha_address == identifier.lower()) | (Patient.abha_number == identifier.replace("-", ""))))
    if patient:
        return {"name": patient.full_name, "gender": patient.gender,
                "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
                "year_of_birth": patient.year_of_birth, "mobile": patient.mobile,
                "abha_address": patient.abha_address, "abha_number": patient.abha_number,
                "address_line": patient.address_line, "city": patient.city,
                "state": patient.state, "pincode": patient.pincode}
    return None

def new_keys():
    private = X25519PrivateKey.generate()
    public = base64.b64encode(private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    nonce = base64.b64encode(secrets.token_bytes(32)).decode()
    return private, public, nonce

def exchange_key(private, peer_public, own_nonce, peer_nonce):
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

def encrypt(plain, private, peer_public, own_nonce, peer_nonce):
    key, iv = exchange_key(private, peer_public, own_nonce, peer_nonce)
    return base64.b64encode(AESGCM(key).encrypt(iv, plain, None)).decode()

def decrypt(ciphertext, private, peer_public, own_nonce, peer_nonce):
    key, iv = exchange_key(private, peer_public, own_nonce, peer_nonce)
    return AESGCM(key).decrypt(iv, base64.b64decode(ciphertext, validate=True), None)

def describe(bundle):
    resources = [row["resource"] for row in bundle.get("entry", [])]
    composition = next((row for row in resources if row.get("resourceType") == "Composition"), {})
    organization = next((row for row in resources if row.get("resourceType") == "Organization"), {})
    profile = composition.get("meta", {}).get("profile", [""])[0].rsplit("/", 1)[-1]
    facts = {"record_type": profile, "category": HI_LABELS.get(HI_TYPES.get(profile), "Health record"),
        "title": composition.get("title"), "date": composition.get("date"), "source": organization.get("name"),
        "authors": composition.get("author", []), "conditions": [], "medications": [],
        "observations": [], "reports": [], "immunizations": [], "allergies": [], "sections": []}
    for item in resources:
        kind = item.get("resourceType")
        if kind == "Condition":
            facts["conditions"].append({"text": item.get("code", {}).get("text"),
                "coding": item.get("code", {}).get("coding", []), "status": item.get("clinicalStatus")})
        if kind == "MedicationRequest":
            facts["medications"].append({"name": item.get("medicationCodeableConcept", {}).get("text"),
                "status": item.get("status"), "dosage": item.get("dosageInstruction", [])})
        if kind == "Observation":
            value = item.get("valueQuantity", {})
            facts["observations"].append({"name": item.get("code", {}).get("text") or item.get("code", {}).get("coding", [{}])[0].get("display"),
                "value": value.get("value", item.get("valueString")), "unit": value.get("unit"),
                "code": item.get("code", {}).get("coding", [{}])[0].get("code"),
                "category": item.get("category"), "reference_range": item.get("referenceRange", []),
                "interpretation": item.get("interpretation", []), "components": item.get("component", [])})
        if kind == "DiagnosticReport":
            facts["reports"].append({"name": item.get("code", {}).get("text"),
                "conclusion": item.get("conclusion")})
        if kind == "Immunization": facts["immunizations"].append(item.get("vaccineCode", {}).get("text"))
        if kind == "AllergyIntolerance": facts["allergies"].append(item.get("code", {}).get("text"))
    facts["sections"] = [section.get("title") for section in composition.get("section", [])]
    return facts

def enforce_retention(db, hospital_id):
    db.execute(delete(RetrievedRecord).where(RetrievedRecord.hospital_id == hospital_id,
        RetrievedRecord.erase_at <= utcnow()))
    db.commit()

def abha_of(user):
    if user.role_code != "patient" or user.hospital_id is not None:
        raise HTTPException(404, "ABHA account not found")
    return user.username.lower()

def simulation_enabled():
    if not settings.allow_staff_consent_simulation:
        raise HTTPException(403, "Staff consent simulation is disabled")

