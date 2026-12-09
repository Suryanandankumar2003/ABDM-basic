"""Request bodies (Pydantic models) and the clinical code lists they validate against."""
import re
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

# name: (display, LOINC code, UCUM unit, lowest allowed, highest allowed)
VITAL_SIGNS = {
    "temperature": ("Body temperature", "8310-5", "Cel", 30, 45),
    "pulse": ("Heart rate", "8867-4", "/min", 20, 250),
    "respiratory_rate": ("Respiratory rate", "9279-1", "/min", 4, 80),
    "systolic_bp": ("Systolic blood pressure", "8480-6", "mm[Hg]", 50, 260),
    "diastolic_bp": ("Diastolic blood pressure", "8462-4", "mm[Hg]", 30, 160),
    "spo2": ("Oxygen saturation", "2708-6", "%", 50, 100),
    "weight": ("Body weight", "29463-7", "kg", 0.3, 400),
    "height": ("Body height", "8302-2", "cm", 20, 250),
}
# code: (label, SNOMED CT code, SNOMED display)
ROUTES = {
    "oral": ("Oral", "26643006", "Oral route"), "iv": ("Intravenous", "47625008", "Intravenous route"),
    "im": ("Intramuscular", "78421000", "Intramuscular route"), "sc": ("Subcutaneous", "34206005", "Subcutaneous route"),
    "topical": ("Topical", "6064005", "Topical route"), "sublingual": ("Sublingual", "37839007", "Sublingual route"),
    "inhalation": ("Inhalation", "447694001", "Respiratory tract route"), "nasal": ("Nasal", "46713006", "Nasal route"),
    "ophthalmic": ("Eye", "54485002", "Ophthalmic route"), "otic": ("Ear", "10547007", "Otic route"),
    "rectal": ("Rectal", "37161004", "Rectal route"),
}
# code: (label, FHIR Timing.repeat or None when the medicine is taken only when needed)
FREQUENCIES = {
    "OD": ("Once daily", {"frequency": 1, "period": 1, "periodUnit": "d"}),
    "BD": ("Twice daily", {"frequency": 2, "period": 1, "periodUnit": "d"}),
    "TDS": ("Three times daily", {"frequency": 3, "period": 1, "periodUnit": "d"}),
    "QID": ("Four times daily", {"frequency": 4, "period": 1, "periodUnit": "d"}),
    "Q6H": ("Every 6 hours", {"frequency": 1, "period": 6, "periodUnit": "h"}),
    "Q8H": ("Every 8 hours", {"frequency": 1, "period": 8, "periodUnit": "h"}),
    "HS": ("At bedtime", {"frequency": 1, "period": 1, "periodUnit": "d", "when": ["HS"]}),
    "WEEKLY": ("Once a week", {"frequency": 1, "period": 1, "periodUnit": "wk"}),
    "SOS": ("When required", None),
    "STAT": ("Immediately, once", {"count": 1}),
}
DOCUMENT_TYPES = {"prescription", "lab_report", "opd_consultation", "discharge_summary",
                  "immunization", "wellness", "clinical_note", "other"}
CLINICAL_STATUS = r"^(active|recurrence|inactive|resolved)$"


class CleanInput(BaseModel):
    """Base model that trims every text value and turns empty text into None."""

    @field_validator("*", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value


# ---------- Authentication and administration ----------

class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class HospitalUpdate(BaseModel):
    name: str | None = Field(None, max_length=200)
    facility_type: str | None = Field(None, max_length=100)
    hfr_id: str | None = Field(None, max_length=50)
    abdm_hip_id: str | None = Field(None, max_length=50)
    abdm_hiu_id: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=300)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
    pincode: str | None = Field(None, pattern=r"^\d{6}$")
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=200)


class HospitalAdminUpdate(HospitalUpdate):
    name: str | None = Field(None, min_length=1, max_length=200)
    is_active: bool | None = None


class AdminCreate(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._-]{3,50}$")
    password: str = Field(max_length=256)
    full_name: str = Field(min_length=1, max_length=200)


class HospitalCreate(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9]{2,10}$")
    name: str = Field(min_length=1, max_length=200)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
    address: str | None = Field(None, max_length=300)
    facility_type: str | None = Field(None, max_length=100)
    admin: AdminCreate | None = None


class StaffCreate(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,50}$")
    password: str = Field(max_length=256)
    full_name: str = Field(min_length=1, max_length=200)
    role: str
    email: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=30)


class StaffUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=200)
    email: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=30)
    role: str | None = None
    is_active: bool | None = None
    password: str | None = Field(None, max_length=256)


class DoctorCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    registration_number: str = Field(min_length=3, max_length=100)
    hpr_id: str | None = Field(None, max_length=100)
    specialization: str | None = Field(None, max_length=120)
    qualification: str | None = Field(None, max_length=120)
    department: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=200)
    user_id: int | None = None


class DoctorUpdate(DoctorCreate):
    is_active: bool = True


# ---------- Patients ----------

class PatientCreate(CleanInput):
    full_name: str = Field(min_length=2, max_length=200)
    date_of_birth: date | None = None
    age: int | None = Field(None, ge=0, le=130)
    gender: str = Field(pattern=r"^[MFOU]$")
    mobile: str
    email: str | None = Field(None, max_length=200)
    address_line: str | None = Field(None, max_length=300)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
    pincode: str | None = None
    abha_number: str | None = None
    abha_address: str | None = Field(None, max_length=100)
    emergency_contact_name: str | None = Field(None, max_length=200)
    emergency_contact_phone: str | None = None
    emergency_contact_relation: str | None = Field(None, max_length=50)
    confirm_not_duplicate: bool = False
    abha_profile_request_id: int | None = None

    @field_validator("full_name", "emergency_contact_name")
    @classmethod
    def check_names(cls, value):
        if value is not None and len(value) < 2:
            raise ValueError("Name must be 2-200 characters")
        return value

    @field_validator("mobile", "emergency_contact_phone")
    @classmethod
    def check_mobile(cls, value):
        """Accept +91, 91 or 0 prefixes and spaces/dashes, and store the plain 10 digits."""
        if value is None:
            return None
        value = re.sub(r"[\s\-()]", "", value)
        if value.startswith("+91"):
            value = value[3:]
        elif value.startswith("91") and len(value) > 10:
            value = value[2:]
        elif value.startswith("0") and len(value) > 10:
            value = value[1:]
        if not re.fullmatch(r"[6-9]\d{9}", value):
            raise ValueError("Enter a valid 10-digit Indian mobile number")
        return value

    @field_validator("mobile")
    @classmethod
    def require_mobile(cls, value):
        if not value:
            raise ValueError("Enter a valid 10-digit Indian mobile number")
        return value

    @field_validator("abha_number")
    @classmethod
    def check_abha_number(cls, value):
        if value is None:
            return None
        value = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"\d{14}", value):
            raise ValueError("ABHA number must have 14 digits (e.g. 91-1234-5678-9012)")
        return value

    @field_validator("abha_address")
    @classmethod
    def check_abha_address(cls, value):
        if value is None:
            return None
        value = value.lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9._]{2,49}@[a-z]+", value):
            raise ValueError("ABHA address must look like name@abdm")
        return value

    @field_validator("pincode")
    @classmethod
    def check_pincode(cls, value):
        if value is not None and not re.fullmatch(r"[1-9]\d{5}", value):
            raise ValueError("Enter a valid 6-digit Indian pincode")
        return value

    @field_validator("email")
    @classmethod
    def check_email(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value

    @model_validator(mode="after")
    def check_birth_date(self):
        if self.date_of_birth and self.date_of_birth > date.today():
            raise ValueError("Date of birth cannot be in the future")
        return self


class PatientUpdate(PatientCreate):
    """Every field is optional when editing a patient."""
    year_of_birth: int | None = Field(None, ge=1890, le=2100)
    full_name: str | None = Field(None, min_length=2, max_length=200)
    gender: str | None = Field(None, pattern=r"^[MFOU]$")
    mobile: str | None = None

    @field_validator("year_of_birth")
    @classmethod
    def check_year_of_birth(cls, value):
        if value is not None and value > date.today().year:
            raise ValueError("Year of birth cannot be in the future")
        return value


class AbhaVerify(CleanInput):
    method: str = Field(pattern=r"^(staff_check|abdm_link_token|abdm_profile_share)$")
    note: str = Field(min_length=5, max_length=300)


# ---------- Consultations and prescriptions ----------

class Diagnosis(CleanInput):
    display: str = Field(min_length=1, max_length=300)
    code: str | None = None
    clinical_status: str = Field("active", pattern=CLINICAL_STATUS)
    verification_status: str = Field("provisional", pattern=r"^(provisional|confirmed|differential)$")
    onset_date: date | None = None
    note: str | None = Field(None, max_length=500)

    @field_validator("code")
    @classmethod
    def check_code(cls, value):
        if value is None:
            return None
        value = value.upper()
        if not re.fullmatch(r"[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?", value):
            raise ValueError("Enter a valid ICD-10 code")
        return value


class ConsultationCreate(BaseModel):
    patient_id: int
    visit_at: datetime | None = None


class ConsultationUpdate(CleanInput):
    chief_complaint: str | None = Field(None, max_length=4000)
    history_present_illness: str | None = Field(None, max_length=4000)
    clinical_findings: str | None = Field(None, max_length=4000)
    vitals: dict[str, float | None] | None = None
    diagnoses: list[Diagnosis] | None = None
    treatment_plan: str | None = Field(None, max_length=4000)
    follow_up_instructions: str | None = Field(None, max_length=2000)
    follow_up_date: date | None = None
    doctor_notes: str | None = Field(None, max_length=4000)

    @field_validator("vitals")
    @classmethod
    def check_vitals(cls, vitals):
        """Keep known vital signs that have a value, and check each one is in a plausible range."""
        if vitals is None:
            return None
        cleaned = {}
        for name, value in vitals.items():
            if name not in VITAL_SIGNS or value is None:
                continue
            label, code, unit, low, high = VITAL_SIGNS[name]
            if not low <= value <= high:
                raise ValueError(f"{label} must be between {low} and {high} {unit}")
            cleaned[name] = value
        return cleaned


class ConditionStatus(BaseModel):
    clinical_status: str = Field(pattern=CLINICAL_STATUS)


class ReasonInput(CleanInput):
    reason: str = Field(min_length=3, max_length=500)


class PrescriptionItemInput(CleanInput):
    medicine_name: str = Field(min_length=1, max_length=200)
    dosage: str = Field(min_length=1, max_length=100)
    route: str
    frequency: str
    duration_days: int = Field(ge=1, le=365)
    quantity: int | None = Field(None, ge=1, le=10000)
    instructions: str | None = Field(None, max_length=300)

    @field_validator("route")
    @classmethod
    def check_route(cls, value):
        if value not in ROUTES:
            raise ValueError("Select a valid medicine route")
        return value

    @field_validator("frequency")
    @classmethod
    def check_frequency(cls, value):
        if value not in FREQUENCIES:
            raise ValueError("Select a valid medicine frequency")
        return value


class PrescriptionUpdate(CleanInput):
    items: list[PrescriptionItemInput] = Field(min_length=1)
    notes: str | None = Field(None, max_length=4000)


class PrescriptionCreate(PrescriptionUpdate):
    encounter_id: int


# ---------- Documents and FHIR ----------

class DocumentUpdate(CleanInput):
    document_type: str | None = None
    patient_id: int | None = None
    author_doctor_id: int | None = None
    data: dict | None = None

    @field_validator("document_type")
    @classmethod
    def check_document_type(cls, value):
        if value is not None and value not in DOCUMENT_TYPES:
            raise ValueError("Choose a valid document type")
        return value


class FHIRGenerateInput(BaseModel):
    source_type: Literal["consultation", "prescription", "document"]
    source_id: int = Field(gt=0)


# ---------- ABDM (HIP, HIU and patient portal) ----------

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
