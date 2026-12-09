"""Turning approved clinical data into FHIR R4 document bundles (NRCES ABDM profiles).

Two steps:
1. get_clinical_content() reads an approved consultation, prescription or document from the database
   and collects everything needed into one ClinicalContent object.
2. build_bundle() turns that ClinicalContent into a FHIR "document" Bundle (plain dicts, ready for JSON).
"""
import base64
import html
import re
from datetime import date, datetime, timezone
from uuid import NAMESPACE_URL, uuid5
import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.config import settings
from app.documents import stored_file
from app.models import ClinicalDocument, Doctor, Encounter, Hospital, Patient, Prescription
from app.schemas import FREQUENCIES, ROUTES, VITAL_SIGNS

FHIR_VERSION = "4.0.1"
IG_PACKAGE = "ndhm.in#6.5.0"
PROFILE_BASE = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/"
SNOMED = "http://snomed.info/sct"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
ICD10 = "http://hl7.org/fhir/sid/icd-10"
HL7_CODE = "http://terminology.hl7.org/CodeSystem/"
ABHA_TYPE = "https://nrces.in/ndhm/fhir/r4/CodeSystem/ndhm-identifier-type-code"
# Document type chosen during review -> ABDM health information type
ABDM_TYPES = {"opd_consultation": "OPConsultRecord", "prescription": "PrescriptionRecord",
              "lab_report": "DiagnosticReportRecord", "discharge_summary": "DischargeSummaryRecord",
              "immunization": "ImmunizationRecord", "wellness": "WellnessRecord", "other": "HealthDocumentRecord",
              "clinical_note": "HealthDocumentRecord"}
# ABDM record type -> SNOMED code and display of the Composition type
COMPOSITION_TYPES = {"OPConsultRecord": ("371530004", "Clinical consultation report"),
                     "PrescriptionRecord": ("440545006", "Prescription record"),
                     "DiagnosticReportRecord": ("721981007", "Diagnostic studies report"),
                     "DischargeSummaryRecord": ("373942005", "Discharge summary"),
                     "ImmunizationRecord": ("41000179103", "Immunization record"),
                     "HealthDocumentRecord": ("419891008", "Record artifact"),
                     "WellnessRecord": (None, "Wellness Record")}
ROUTE_ALIASES = {"po": "oral", "by mouth": "oral", "intravenous": "iv", "i.v.": "iv",
                 "intramuscular": "im", "s/c": "sc", "subcutaneous": "sc", "eye": "ophthalmic"}
FREQUENCY_ALIASES = {"TID": "TDS", "BID": "BD", "PRN": "SOS", "1-0-1": "BD", "1-1-1": "TDS",
                     "1-0-0": "OD", "0-0-1": "HS", "ONCE DAILY": "OD", "TWICE DAILY": "BD"}
VITAL_ALIASES = {"hr": "pulse", "heart_rate": "pulse", "oxygen_saturation": "spo2", "rr": "respiratory_rate",
                 "blood_pressure_systolic": "systolic_bp", "blood_pressure_diastolic": "diastolic_bp"}
LAB_FLAGS = {"H": "H", "HIGH": "H", "↑": "H", "L": "L", "LOW": "L", "↓": "L",
             "*": "A", "A": "A", "ABNORMAL": "A", "N": "N", "NORMAL": "N"}
SECTION_TYPES = {"chief": ("422843007", "Chief complaints"), "allergy": ("722446000", "Allergies"),
                 "physical": ("425044008", "Physical examination"), "advice": ("721963009", "Investigation advice"),
                 "medication": ("721912009", "Medications"), "followup": ("390906007", "Follow up"),
                 "history": ("1003642006", "Medical history"), "investigations": ("721981007", "Investigations"),
                 "discharge_medications": ("1003606003", "Medications"), "careplan": ("734163000", "Care plan")}
ICD_CACHE = {}  # ICD-10 code -> (verified, display), so each code is looked up only once


class ClinicalContent(BaseModel):
    """Everything one FHIR bundle is built from, collected from the database or from test data."""
    record_type: str
    key: str  # a stable name such as "consultation-7", used to derive resource ids
    title: str
    date: str
    encounter: dict | None = None
    conditions: list[dict] = Field(default_factory=list)
    allergies: list[dict] = Field(default_factory=list)
    observations: list[dict] = Field(default_factory=list)
    medications: list[dict] = Field(default_factory=list)
    orders: list[dict] = Field(default_factory=list)
    reports: list[dict] = Field(default_factory=list)
    immunizations: list[dict] = Field(default_factory=list)
    attachment: dict | None = None
    text: dict = Field(default_factory=dict)
    patient: dict = Field(default_factory=dict)
    doctor: dict = Field(default_factory=dict)
    organization: dict = Field(default_factory=dict)


# ---------- Small helpers ----------

def resource_id(kind: str, key: str) -> str:
    """The same source always gets the same id, so regenerating a record updates the same resources."""
    return str(uuid5(NAMESPACE_URL, f"abdm-hospital/{kind}/{key}"))


def reference(resource: dict) -> dict:
    return {"reference": f"urn:uuid:{resource['id']}"}


def is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def clean(value):
    """Remove empty values (None, "", [], {}) from nested dicts and lists, because FHIR does not allow them."""
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items() if not is_empty(item)}
    if isinstance(value, list):
        return [clean(item) for item in value if not is_empty(item)]
    return value


def narrative(title: str, values: list[str] | None = None) -> dict:
    parts = [title] + (values or [])
    text = " ".join(part for part in parts if part)
    return {"status": "generated", "div": f'<div xmlns="http://www.w3.org/1999/xhtml"><p>{html.escape(text)}</p></div>'}


def make_resource(kind: str, key: str, title: str, data: dict, profile: str | None = None) -> dict:
    """Create a resource with a stable id, its NRCES profile and a readable narrative."""
    if profile is None:
        profile = "DiagnosticReportLab" if kind == "DiagnosticReport" else kind
    text_values = [item for item in data.values() if isinstance(item, str)]
    resource = {"resourceType": kind, "id": resource_id(kind, key), "meta": {"profile": [PROFILE_BASE + profile]},
                "text": narrative(title, text_values)}
    resource.update(data)
    return clean(resource)


def iso_date(value) -> str | None:
    """A date or date-time in ISO format. A year or year-month is kept; anything unreadable becomes None."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.isoformat() + ("Z" if value.tzinfo is None else "")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    try:
        if "T" in text:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError:
        if re.fullmatch(r"\d{4}(?:-\d{2})?(?:-\d{2})?", text):
            return text
        return None


def reviewed(field):
    """The value of a document field, but only if staff accepted or edited it."""
    if isinstance(field, dict) and "value" in field:
        if field.get("review") not in {"accepted", "edited"}:
            return None
        return field.get("value")
    return field


def reviewed_data(data):
    """Replace every document field in nested data with its reviewed value."""
    if isinstance(data, dict) and "value" in data:
        return reviewed(data)
    if isinstance(data, dict):
        return {key: reviewed_data(value) for key, value in data.items()}
    if isinstance(data, list):
        return [reviewed_data(value) for value in data]
    return data


def to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def quantity(value: float, unit) -> dict:
    return {"value": value, "unit": unit, "system": UCUM, "code": unit}


def snomed_code(code: str, display: str) -> dict:
    return {"coding": [{"system": SNOMED, "code": code, "display": display}]}


def category(code: str) -> list[dict]:
    return [{"coding": [{"system": HL7_CODE + "observation-category", "code": code}]}]


def encounter_reference(encounter: dict | None) -> dict | None:
    return reference(encounter) if encounter else None


# ---------- Collecting content from the database ----------

def verify_icd10(code: str) -> tuple[bool, str | None]:
    """Look an ICD-10 code up on the terminology server. Unverified codes are exported as text only."""
    code = (code or "").strip().upper()
    if not code:
        return False, None
    if code in ICD_CACHE:
        return ICD_CACHE[code]
    if settings.fhir_tx_server.strip().lower() == "n/a":
        return False, None
    try:
        response = httpx.get(f"{settings.fhir_tx_server.rstrip('/')}/r4/CodeSystem/$lookup",
                             params={"system": ICD10, "code": code}, timeout=20)
        response.raise_for_status()
        result = response.json()
        display = None
        for item in result.get("parameter", []):
            if item.get("name") == "display" and item.get("valueString"):
                display = item["valueString"]
                break
        ICD_CACHE[code] = (bool(display), display)
    except (httpx.HTTPError, ValueError, TypeError):
        return False, None
    return ICD_CACHE[code]


def hospital_content(hospital: Hospital) -> dict:
    return {"id": hospital.id, "name": hospital.name, "code": hospital.code, "hfr_id": hospital.hfr_id,
            "address": hospital.address, "city": hospital.city, "state": hospital.state,
            "pincode": hospital.pincode, "phone": hospital.phone, "email": hospital.email}


def patient_content(patient: Patient) -> dict:
    # The ABHA number is only exported once it has been verified.
    return {"id": patient.id, "patient_code": patient.patient_code, "name": patient.full_name,
            "gender": patient.gender, "birth_date": patient.date_of_birth or patient.year_of_birth,
            "mobile": patient.mobile, "abha_number": patient.abha_number if patient.abha_verified else None,
            "abha_verified": patient.abha_verified}


def doctor_content(doctor: Doctor | None) -> dict:
    if not doctor:
        return {}
    return {"id": doctor.id, "name": doctor.full_name, "registration_number": doctor.registration_number,
            "hpr_id": doctor.hpr_id, "qualification": doctor.qualification,
            "specialization": doctor.specialization, "department": doctor.department}


def encounter_content(encounter: Encounter, inpatient: bool = False) -> dict:
    return {"id": encounter.id, "start": encounter.visit_at.isoformat(),
            "end": encounter.approved_at.isoformat() if encounter.approved_at else None,
            "reason": encounter.chief_complaint, "inpatient": inpatient,
            "status": "finished" if encounter.status == "approved" else "in-progress"}


def row_value(row, name: str):
    """Read a value from a database row or from a dict."""
    if isinstance(row, dict):
        return row.get(name)
    return getattr(row, name, None)


def condition_content(rows: list, warnings: list[str]) -> list[dict]:
    """Diagnoses from database rows or reviewed document data. Only verified ICD-10 codes are kept."""
    conditions = []
    for row in rows:
        item = {"text": row_value(row, "display") or row_value(row, "text"),
                "clinical_status": row_value(row, "clinical_status"),
                "verification_status": row_value(row, "verification_status"),
                "onset": row_value(row, "onset_date") or row_value(row, "onset"), "note": row_value(row, "note")}
        code = row_value(row, "code") or row_value(row, "icd10_code")
        if code:
            verified, display = verify_icd10(str(code))
            if verified:
                item["code"] = code
                item["code_display"] = display
            else:
                warnings.append(f"ICD-10 code {code} could not be verified; diagnosis exported as text")
        conditions.append(clean(item))
    return conditions


def split_blood_pressure(value) -> tuple | None:
    """'120/80' -> ('120', '80')"""
    if isinstance(value, str) and "/" in value:
        systolic, diastolic = value.split("/", 1)
        return systolic.strip(), diastolic.strip()
    return None


def observation_content(values: dict | list) -> list[dict]:
    """Vital signs from a consultation (a dict like {"pulse": 72}) or from reviewed document rows (a list)."""
    rows = []
    if isinstance(values, dict):
        for name, value in values.items():
            if name == "systolic_bp":
                rows.append({"name": "blood_pressure", "systolic_bp": value, "diastolic_bp": values.get("diastolic_bp")})
            elif name != "diastolic_bp":
                rows.append({"name": name, "value": value})
    else:
        for item in values:
            name = reviewed(item.get("name"))
            value = reviewed(item.get("value"))
            systolic = reviewed(item.get("systolic_bp"))
            if name and systolic is not None:
                rows.append({"name": name, "systolic_bp": systolic, "diastolic_bp": reviewed(item.get("diastolic_bp"))})
            elif name and value is not None:
                rows.append({"name": name, "value": value, "unit": reviewed(item.get("unit"))})
    result = []
    for item in rows:
        name = str(item.get("name", "")).casefold().replace(" ", "_")
        pressure = split_blood_pressure(item.get("value"))
        if name in {"blood_pressure", "bp"} and pressure:
            result.append({"name": "blood_pressure", "systolic_bp": pressure[0], "diastolic_bp": pressure[1]})
        elif name == "blood_pressure" and item.get("systolic_bp") is not None:
            result.append({"name": name, "systolic_bp": item["systolic_bp"], "diastolic_bp": item.get("diastolic_bp")})
        else:
            result.append({"name": name, "value": item.get("value"), "unit": item.get("unit")})
    return result


def medication_content(rows: list, warnings: list[str] | None = None) -> list[dict]:
    """Medicines from prescription items or reviewed document rows. Uncoded routes/frequencies give a warning."""
    medicines = []
    for item in rows:
        if hasattr(item, "medicine_name"):  # a PrescriptionItem row
            medicines.append({"name": item.medicine_name, "dosage": item.dosage, "route": item.route,
                              "frequency": item.frequency, "duration_days": item.duration_days,
                              "quantity": item.quantity, "instructions": item.instructions})
        else:
            values = {key: reviewed(value) for key, value in item.items()}
            medicines.append({"name": values.get("name"), "dosage": values.get("dosage"), "route": values.get("route"),
                              "frequency": values.get("frequency"), "duration": values.get("duration"),
                              "duration_days": values.get("duration_days"), "quantity": values.get("quantity"),
                              "instructions": values.get("instructions")})
    medicines = [item for item in medicines if item.get("name")]
    if warnings is not None:
        for item in medicines:
            route = str(item.get("route") or "").strip().lower()
            frequency = str(item.get("frequency") or "").strip().upper()
            if route and ROUTE_ALIASES.get(route, route) not in ROUTES:
                warnings.append(f"Medicine route '{route}' was kept as text because it has no verified code")
            if frequency and FREQUENCY_ALIASES.get(frequency, frequency) not in FREQUENCIES:
                warnings.append(f"Medicine frequency '{frequency}' was kept as text because it has no verified code")
    return medicines


def document_file(document: ClinicalDocument) -> dict | None:
    """The uploaded file as base64, so it can be attached to the bundle."""
    path = stored_file(document)
    if path is None:
        return None
    return {"content_type": document.content_type, "data": base64.b64encode(path.read_bytes()).decode("ascii"),
            "title": document.file_name}


def consultation_content(db: Session, source_id: int, hospital_id: int) -> ClinicalContent:
    query = select(Encounter).options(selectinload(Encounter.patient), selectinload(Encounter.doctor),
                                      selectinload(Encounter.conditions))
    source = db.scalar(query.where(Encounter.id == source_id, Encounter.hospital_id == hospital_id))
    if not source:
        raise HTTPException(404, "Consultation not found")
    if source.status != "approved":
        raise HTTPException(409, "Only approved consultations can generate FHIR")
    patient, doctor = source.patient, source.doctor
    if not doctor:
        raise HTTPException(422, "The consultation needs a responsible doctor")
    warnings = []
    conditions = condition_content(source.conditions, warnings)
    # Medicines come from the approved prescriptions this doctor wrote during the consultation.
    prescriptions = db.scalars(select(Prescription).options(selectinload(Prescription.items)).where(
        Prescription.hospital_id == hospital_id, Prescription.encounter_id == source.id,
        Prescription.doctor_id == doctor.id, Prescription.status == "approved")).all()
    medications = []
    for prescription in prescriptions:
        medications.extend(medication_content(prescription.items, warnings))
    record_date = source.approved_at or source.visit_at
    return ClinicalContent(
        record_type="OPConsultRecord", key=f"consultation-{source.id}", title=f"Consultation · {patient.full_name}",
        date=record_date.isoformat(), encounter=encounter_content(source), conditions=conditions,
        observations=observation_content(source.vitals or {}), medications=medications,
        text={"chief_complaint": source.chief_complaint, "history": source.history_present_illness,
              "findings": source.clinical_findings, "plan": source.treatment_plan,
              "follow_up": source.follow_up_instructions, "notes": source.doctor_notes, "warnings": warnings},
        patient=patient_content(patient), doctor=doctor_content(doctor),
        organization=hospital_content(db.get(Hospital, hospital_id)))


def prescription_content(db: Session, source_id: int, hospital_id: int) -> ClinicalContent:
    query = select(Prescription).options(selectinload(Prescription.patient), selectinload(Prescription.doctor),
                                         selectinload(Prescription.items), selectinload(Prescription.encounter))
    source = db.scalar(query.where(Prescription.id == source_id, Prescription.hospital_id == hospital_id))
    if not source:
        raise HTTPException(404, "Prescription not found")
    if source.status != "approved":
        raise HTTPException(409, "Only approved prescriptions can generate FHIR")
    if not source.doctor:
        raise HTTPException(422, "The prescription needs a responsible doctor")
    warnings = []
    record_date = source.approved_at or source.prescription_date
    return ClinicalContent(
        record_type="PrescriptionRecord", key=f"prescription-{source.id}",
        title=f"Prescription · {source.patient.full_name}", date=record_date.isoformat(),
        encounter=encounter_content(source.encounter), medications=medication_content(source.items, warnings),
        text={"notes": source.notes}, patient=patient_content(source.patient), doctor=doctor_content(source.doctor),
        organization=hospital_content(db.get(Hospital, hospital_id)))


def document_content(db: Session, source_id: int, hospital_id: int) -> ClinicalContent:
    query = select(ClinicalDocument).options(selectinload(ClinicalDocument.patient),
                                             selectinload(ClinicalDocument.author_doctor),
                                             selectinload(ClinicalDocument.approved_by_doctor))
    document = db.scalar(query.where(ClinicalDocument.id == source_id, ClinicalDocument.hospital_id == hospital_id))
    if not document:
        raise HTTPException(404, "Clinical document not found")
    if document.status != "approved":
        raise HTTPException(409, "Only approved documents can generate FHIR")
    if not document.patient:
        raise HTTPException(422, "The document needs a registered patient")
    doctor = document.author_doctor
    if not doctor:
        raise HTTPException(422, "The document needs a responsible doctor")
    warnings = []
    data = reviewed_data(document.data or {})  # only values staff accepted or edited are exported
    visit = data.get("encounter", {})
    for label in ("visit", "admission", "discharge"):
        value = visit.get(f"{label}_date")
        if value and not iso_date(value):
            warnings.append(f"The {label} date could not be normalized and was omitted")
    encounter = {"start": iso_date(visit.get("visit_date") or visit.get("admission_date")),
                 "end": iso_date(visit.get("discharge_date")), "reason": visit.get("chief_complaint"),
                 "inpatient": document.document_type == "discharge_summary", "status": "finished"}
    conditions = condition_content(data.get("diagnoses", []), warnings)
    reports = []
    if data.get("lab_results"):
        panel_name = None
        for item in data["lab_results"]:
            if item.get("panel_name"):
                panel_name = item["panel_name"]
                break
        reports.append({"name": panel_name, "conclusion": data.get("report_conclusion"), "results": data["lab_results"]})
    attachment = document_file(document)
    if not attachment:
        warnings.append("Original document file was unavailable for attachment")
    date_value = (data.get("document_date") or visit.get("visit_date") or visit.get("admission_date")
                  or visit.get("discharge_date"))
    document_date = iso_date(date_value)
    if date_value and not document_date:
        warnings.append("The document date could not be normalized; approval time was used")
    if not document_date:
        document_date = (document.approved_at or document.created_at).isoformat()
    medications = medication_content(data.get("medications", []), warnings)
    return ClinicalContent(
        record_type=ABDM_TYPES.get(document.document_type, "HealthDocumentRecord"), key=f"document-{document.id}",
        title=document.file_name, date=document_date, encounter=encounter, conditions=conditions,
        allergies=data.get("allergies", []), observations=observation_content(data.get("vitals", [])),
        medications=medications, orders=data.get("orders", []), reports=reports,
        immunizations=data.get("immunizations", []), attachment=attachment,
        text={"chief_complaint": visit.get("chief_complaint"), "history": visit.get("history_of_present_illness"),
              "findings": visit.get("examination_findings"), "plan": visit.get("treatment_plan"),
              "follow_up": visit.get("follow_up"), "notes": data.get("notes"),
              "hospital_course": visit.get("hospital_course"),
              "approving_doctor": doctor_content(document.approved_by_doctor), "warnings": warnings},
        patient=patient_content(document.patient), doctor=doctor_content(doctor),
        organization=hospital_content(db.get(Hospital, hospital_id)))


def get_clinical_content(db: Session, source_type: str, source_id: int, hospital_id: int) -> ClinicalContent:
    if source_type == "consultation":
        return consultation_content(db, source_id, hospital_id)
    if source_type == "prescription":
        return prescription_content(db, source_id, hospital_id)
    return document_content(db, source_id, hospital_id)


# ---------- FHIR resources ----------

def organization_resource(content: ClinicalContent) -> dict:
    hospital = content.organization
    code = hospital.get("code", "local")
    if hospital.get("hfr_id"):
        identifier = {"system": "https://facility.ndhm.gov.in", "value": hospital["hfr_id"]}
    else:
        identifier = {"system": f"urn:abdm-hospital:{code}:organization", "value": code}
    address = {"line": [hospital.get("address")], "city": hospital.get("city"), "state": hospital.get("state"),
               "postalCode": hospital.get("pincode"), "country": "India"}
    telecom = [{"system": "phone", "value": hospital.get("phone")}, {"system": "email", "value": hospital.get("email")}]
    return make_resource("Organization", content.key, hospital.get("name", "Hospital"), {
        "identifier": [identifier], "active": True, "name": hospital.get("name"), "telecom": telecom,
        "address": [address]})


def patient_resource(content: ClinicalContent) -> dict:
    patient = content.patient
    identifiers = [{"use": "usual",
                    "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "MR"}]},
                    "system": f"urn:abdm-hospital:{content.organization.get('code', 'local')}:patient",
                    "value": patient.get("patient_code")}]
    if patient.get("abha_verified") and patient.get("abha_number"):
        digits = re.sub(r"\D", "", patient["abha_number"])
        if len(digits) == 14:
            identifiers.append({"type": {"coding": [{"system": ABHA_TYPE, "code": "ABHA", "display": "ABHA number"}]},
                                "system": "https://healthid.ndhm.gov.in",
                                "value": f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:14]}"})
    birth = patient.get("birth_date")
    if isinstance(birth, int):  # only the year of birth is known
        birth = str(birth)
    genders = {"M": "male", "F": "female", "O": "other", "U": "unknown"}
    gender = genders.get(str(patient.get("gender", "U")).upper(), "unknown")
    telecom = []
    if patient.get("mobile"):
        telecom.append({"system": "phone", "value": "+91" + str(patient["mobile"]), "use": "mobile"})
    return make_resource("Patient", content.key, patient.get("name", "Patient"), {
        "identifier": identifiers, "active": True, "name": [{"text": patient.get("name")}],
        "telecom": telecom, "gender": gender, "birthDate": birth})


def practitioner_resources(content: ClinicalContent, key: str, doctor: dict) -> tuple[dict, dict]:
    """A Practitioner (the doctor) and a PractitionerRole (the doctor at this hospital)."""
    identifiers = []
    if doctor.get("hpr_id"):
        identifiers.append({"system": "https://doctor.ndhm.gov.in", "value": doctor["hpr_id"]})
    identifiers.append({"system": f"urn:abdm-hospital:{content.organization.get('code', 'local')}:doctor-registration",
                        "value": doctor.get("registration_number")})
    suffix = [doctor["qualification"]] if doctor.get("qualification") else []
    practitioner = make_resource("Practitioner", key, doctor.get("name", "Doctor"), {
        "identifier": identifiers, "active": True, "name": [{"text": doctor.get("name"), "suffix": suffix}]})
    specialty = [{"text": doctor["specialization"]}] if doctor.get("specialization") else []
    role = make_resource("PractitionerRole", key, doctor.get("name", "Doctor"), {
        "active": True, "practitioner": reference(practitioner),
        "organization": {"reference": f"urn:uuid:{resource_id('Organization', content.key)}"}, "specialty": specialty})
    return practitioner, role


def encounter_resource(content: ClinicalContent, patient: dict, doctor_role: dict, organization: dict) -> dict | None:
    encounter = content.encounter
    if not encounter:
        return None
    if encounter.get("inpatient"):
        encounter_class = {"system": HL7_CODE + "v3-ActCode", "code": "IMP", "display": "inpatient encounter"}
    else:
        encounter_class = {"system": HL7_CODE + "v3-ActCode", "code": "AMB", "display": "ambulatory"}
    participant = [{"individual": reference(doctor_role)}] if doctor_role else []
    reason = [{"text": encounter["reason"]}] if encounter.get("reason") else []
    return make_resource("Encounter", content.key, "Clinical encounter", {
        "status": encounter.get("status") or "finished", "class": encounter_class, "subject": reference(patient),
        "participant": participant, "period": {"start": encounter.get("start"), "end": encounter.get("end")},
        "reasonCode": reason, "serviceProvider": reference(organization)})


def condition_resource(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None, index: int) -> dict:
    coding = []
    if item.get("code"):
        coding.append({"system": ICD10, "code": item["code"], "display": item.get("code_display")})
    clinical_status = item.get("clinical_status") or "active"
    verification_status = item.get("verification_status") or "provisional"
    return make_resource("Condition", f"{content.key}-{index}", item.get("text") or "Condition", {
        "clinicalStatus": {"coding": [{"system": HL7_CODE + "condition-clinical", "code": clinical_status}]},
        "verificationStatus": {"coding": [{"system": HL7_CODE + "condition-ver-status", "code": verification_status}]},
        "code": {"coding": coding, "text": item.get("text")}, "subject": reference(patient),
        "encounter": encounter_reference(encounter), "onsetDateTime": iso_date(item.get("onset")),
        "note": [{"text": item["note"]}] if item.get("note") else []})


def allergy_resource(content: ClinicalContent, item: dict, patient: dict, index: int) -> dict:
    reaction = [{"manifestation": [{"text": item["reaction"]}]}] if item.get("reaction") else []
    return make_resource("AllergyIntolerance", f"{content.key}-{index}", item.get("substance") or "Allergy", {
        "clinicalStatus": {"coding": [{"system": HL7_CODE + "allergyintolerance-clinical", "code": "active"}]},
        "patient": reference(patient), "code": {"text": item.get("substance")}, "reaction": reaction})


def blood_pressure_resource(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None,
                            index: int) -> dict:
    components = []
    for key in ("systolic_bp", "diastolic_bp"):
        value = to_float(item.get(key))
        if value is not None:
            title, code, unit = VITAL_SIGNS[key][:3]
            components.append({"code": {"coding": [{"system": LOINC, "code": code, "display": title}]},
                               "valueQuantity": quantity(value, unit)})
    return make_resource("Observation", f"{content.key}-bp-{index}", "Blood pressure", {
        "status": "final", "category": category("vital-signs"),
        "code": {"coding": [{"system": LOINC, "code": "85354-9", "display": "Blood pressure panel"}]},
        "subject": reference(patient), "encounter": encounter_reference(encounter),
        "effectiveDateTime": content.date, "component": components}, "ObservationVitalSigns")


def vital_resource(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None, index: int) -> dict:
    name = item.get("name")
    if name == "blood_pressure":
        return blood_pressure_resource(content, item, patient, encounter, index)
    name = VITAL_ALIASES.get(name, name)
    if name in VITAL_SIGNS:
        title, code, unit = VITAL_SIGNS[name][:3]
        observation_code = {"coding": [{"system": LOINC, "code": code, "display": title}]}
    else:  # a measurement without a known LOINC code is exported as text
        title, unit = str(name).replace("_", " ").title(), item.get("unit")
        observation_code = {"text": title}
    value = to_float(item.get("value"))
    value_quantity = None
    value_string = None
    if value is not None:
        value_quantity = quantity(value, unit or item.get("unit"))
    elif item.get("value") is not None:
        value_string = str(item["value"])
    profile = "ObservationBodyMeasurement" if name in {"weight", "height"} else "ObservationVitalSigns"
    return make_resource("Observation", f"{content.key}-obs-{index}", title, {
        "status": "final", "category": category("vital-signs"), "code": observation_code,
        "subject": reference(patient), "encounter": encounter_reference(encounter), "effectiveDateTime": content.date,
        "valueQuantity": value_quantity, "valueString": value_string}, profile)


def duration_in_days(item: dict) -> int | None:
    if item.get("duration_days") is not None:
        return int(item["duration_days"])
    match = re.search(r"(\d+)\s*(day|week)s?", str(item.get("duration") or ""), re.I)
    if not match:
        return None
    if match.group(2).lower() == "week":
        return int(match.group(1)) * 7
    return int(match.group(1))


def medication_resource(content: ClinicalContent, item: dict, patient: dict, doctor_role: dict,
                        encounter: dict | None, index: int) -> dict:
    route = str(item.get("route") or "").strip().lower()
    route_info = ROUTES.get(ROUTE_ALIASES.get(route, route))
    frequency = str(item.get("frequency") or "").strip().upper()
    frequency = FREQUENCY_ALIASES.get(frequency, frequency)
    # A coded route/frequency is exported as code; anything else is kept as text.
    if route_info:
        route_value = {"coding": [{"system": SNOMED, "code": route_info[1], "display": route_info[0]}]}
    elif item.get("route"):
        route_value = {"text": item["route"]}
    else:
        route_value = None
    repeat = {}
    if frequency in FREQUENCIES and FREQUENCIES[frequency][1]:
        repeat = dict(FREQUENCIES[frequency][1])
    duration = duration_in_days(item)
    if duration is not None:
        repeat["boundsDuration"] = {"value": duration, "unit": "days", "system": UCUM, "code": "d"}
    if repeat:
        timing = {"repeat": repeat}
    elif frequency:
        timing = {"code": {"text": frequency}}
    else:
        timing = None
    dosage = {"text": item.get("dosage"), "patientInstruction": item.get("instructions"), "route": route_value,
              "timing": timing, "asNeededBoolean": frequency == "SOS"}
    amount = to_float(item.get("quantity"))
    return make_resource("MedicationRequest", f"{content.key}-{index}", item.get("name", "Medication"), {
        "status": "active", "intent": "order", "medicationCodeableConcept": {"text": item.get("name")},
        "subject": reference(patient), "encounter": encounter_reference(encounter), "authoredOn": content.date,
        "requester": reference(doctor_role), "dosageInstruction": [dosage],
        "dispenseRequest": {"quantity": {"value": amount}} if amount is not None else None})


def lab_observation(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None,
                    index: str, panel: str | None) -> dict:
    raw_value = item.get("value")
    unit = item.get("unit")
    value_quantity = None
    if raw_value not in (None, "") and to_float(raw_value) is not None:
        value_quantity = quantity(to_float(raw_value), unit)
    value_string = str(raw_value) if raw_value is not None and value_quantity is None else None
    reference_range = None
    if item.get("reference_range"):
        text = str(item["reference_range"])
        match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*", text)
        if match:
            reference_range = {"low": quantity(float(match.group(1)), unit), "high": quantity(float(match.group(2)), unit)}
        else:
            reference_range = {"text": text}
    interpretation = []
    flag = LAB_FLAGS.get(str(item.get("flag", "")).upper())
    if flag:
        interpretation.append({"coding": [{"system": HL7_CODE + "v3-ObservationInterpretation", "code": flag}]})
    return make_resource("Observation", f"{content.key}-lab-{index}", item.get("test_name", "Laboratory result"), {
        "status": "final", "category": category("laboratory"), "code": {"text": item.get("test_name")},
        "subject": reference(patient), "encounter": encounter_reference(encounter), "effectiveDateTime": content.date,
        "valueQuantity": value_quantity, "valueString": value_string,
        "referenceRange": [reference_range] if reference_range else [], "interpretation": interpretation,
        "note": [{"text": panel}] if panel else []}, "ObservationLab")


def report_resources(content: ClinicalContent, report: dict, patient: dict, doctor_role: dict,
                     encounter: dict | None, index: int) -> list[dict]:
    """One lab Observation per result, followed by the DiagnosticReport that lists them."""
    resources = []
    for number, item in enumerate(report.get("results", [])):
        resources.append(lab_observation(content, item, patient, encounter, f"{index}-{number}", report.get("name")))
    name = report.get("name") or "Laboratory report"
    resources.append(make_resource("DiagnosticReport", f"{content.key}-{index}", name, {
        "status": "final", "category": [snomed_code("15220000", "Laboratory test")], "code": {"text": name},
        "subject": reference(patient), "encounter": encounter_reference(encounter), "effectiveDateTime": content.date,
        "result": [reference(result) for result in resources], "conclusion": report.get("conclusion"),
        "resultsInterpreter": [reference(doctor_role)]}))
    return resources


def immunization_resource(content: ClinicalContent, item: dict, patient: dict, doctor_role: dict,
                          encounter: dict | None, index: int) -> dict:
    dose = str(item["dose_number"]) if item.get("dose_number") is not None else None
    return make_resource("Immunization", f"{content.key}-{index}", item.get("vaccine", "Immunization"), {
        "status": "completed", "vaccineCode": {"text": item.get("vaccine")}, "patient": reference(patient),
        "encounter": encounter_reference(encounter), "occurrenceDateTime": iso_date(item.get("date")),
        "doseNumberString": dose, "lotNumber": item.get("lot_number"),
        "performer": [{"actor": reference(doctor_role)}] if doctor_role else []})


def attachment_resource(content: ClinicalContent) -> dict | None:
    """The original file: a Binary for prescriptions, a DocumentReference for everything else."""
    attachment = content.attachment
    if not attachment or not attachment.get("data"):
        return None
    key = f"{content.key}-0"
    if content.record_type == "PrescriptionRecord":
        return {"resourceType": "Binary", "id": resource_id("Binary", key),
                "contentType": attachment.get("content_type"), "data": attachment.get("data")}
    file = {"contentType": attachment.get("content_type"), "data": attachment.get("data"),
            "title": attachment.get("title"), "size": len(base64.b64decode(attachment["data"]))}
    return make_resource("DocumentReference", key, attachment.get("title", "Clinical document"), {
        "status": "current", "subject": {"reference": f"urn:uuid:{resource_id('Patient', content.key)}"},
        "date": content.date, "content": [{"attachment": file}]})


# ---------- Composition and Bundle ----------

def make_section(name: str, title: str, entries: list | None = None, text: str | None = None) -> dict | None:
    """A Composition section, or None when it would be empty."""
    if not entries and not text:
        return None
    if name in SECTION_TYPES:
        code = snomed_code(SECTION_TYPES[name][0], SECTION_TYPES[name][1])
    else:
        code = {"text": title}
    section = {"title": title, "code": code}
    if entries:
        section["entry"] = entries
    if text:
        section["text"] = narrative(title, [text])
    return clean(section)


def build_sections(content: ClinicalContent, groups: dict) -> list[dict]:
    """The Composition sections each ABDM record type expects, filled with references from groups."""
    text = content.text
    if content.record_type in {"OPConsultRecord", "DischargeSummaryRecord"}:
        sections = [make_section("chief", "Chief complaints", groups["conditions"], text.get("chief_complaint")),
                    make_section("history", "Medical history", text=text.get("history")),
                    make_section("allergy", "Allergies", groups["allergies"]),
                    make_section("physical", "Physical examination", groups["observations"], text.get("findings"))]
        if content.record_type == "OPConsultRecord":
            sections.append(make_section("advice", "Investigation advice", groups["orders"]))
            sections.append(make_section("medication", "Medications", groups["medications"]))
            sections.append(make_section("careplan", "Treatment plan", text=text.get("plan")))
            sections.append(make_section("followup", "Follow up", text=text.get("follow_up")))
        else:
            care_plan = [text.get("hospital_course"), text.get("plan"), text.get("follow_up")]
            sections.append(make_section("investigations", "Investigations", groups["reports"]))
            sections.append(make_section("discharge_medications", "Medications", groups["medications"]))
            sections.append(make_section("careplan", "Care plan", text=" ".join(part for part in care_plan if part)))
        sections.append(make_section("", "Document Reference", groups["attachment"]))
    elif content.record_type == "WellnessRecord":
        sections = [make_section("", "Vital Signs", groups["vital_observations"]),
                    make_section("", "Body Measurement", groups["body_observations"]),
                    make_section("", "Other Observations", groups["other_observations"]),
                    make_section("", "Document Reference", groups["attachment"])]
    else:
        titles = {"PrescriptionRecord": "Prescription", "DiagnosticReportRecord": "Diagnostic Report",
                  "ImmunizationRecord": "Immunization", "HealthDocumentRecord": "Clinical Document"}
        entries = (groups["medications"] + groups["reports"] + groups["immunizations"] + groups["conditions"]
                   + groups["attachment"])
        sections = [make_section("", titles.get(content.record_type, "Clinical Record"), entries, text.get("notes"))]
    return [section for section in sections if section]


def observation_group(name) -> str:
    if name in {"weight", "height"}:
        return "body_observations"
    if name in VITAL_SIGNS or name == "blood_pressure":
        return "vital_observations"
    return "other_observations"


def build_bundle(content: ClinicalContent, version: int = 1) -> dict:
    """Build the FHIR document Bundle: a Composition first, then every resource it refers to."""
    organization = organization_resource(content)
    patient = patient_resource(content)
    doctor, doctor_role = practitioner_resources(content, content.key + "-author", content.doctor)
    resources = [organization, patient, doctor, doctor_role]
    # A second doctor who approved the record (if different from the author) signs it as well.
    approving_role = None
    approving_doctor = content.text.get("approving_doctor")
    if approving_doctor and approving_doctor.get("id") != content.doctor.get("id"):
        approver, approving_role = practitioner_resources(content, content.key + "-approver", approving_doctor)
        resources += [approver, approving_role]
    encounter = encounter_resource(content, patient, doctor_role, organization)
    if encounter:
        resources.append(encounter)

    # References to the resources of each kind, used to fill the Composition sections.
    groups = {"conditions": [], "allergies": [], "observations": [], "vital_observations": [], "body_observations": [],
              "other_observations": [], "medications": [], "orders": [], "reports": [], "immunizations": [],
              "attachment": []}

    def add(resource: dict, group: str) -> None:
        resources.append(resource)
        groups[group].append(reference(resource))

    for index, item in enumerate(content.conditions):
        add(condition_resource(content, item, patient, encounter, index), "conditions")
    for index, item in enumerate(content.allergies):
        add(allergy_resource(content, item, patient, index), "allergies")
    for index, item in enumerate(content.observations):
        resource = vital_resource(content, item, patient, encounter, index)
        add(resource, "observations")
        groups[observation_group(item.get("name"))].append(reference(resource))
    for index, item in enumerate(content.medications):
        add(medication_resource(content, item, patient, doctor_role, encounter, index), "medications")
    for index, item in enumerate(content.orders):
        add(make_resource("ServiceRequest", f"{content.key}-order-{index}", item.get("name", "Investigation"), {
            "status": "active", "intent": "order", "code": {"text": item.get("name")}, "subject": reference(patient),
            "encounter": encounter_reference(encounter), "requester": reference(doctor_role),
            "authoredOn": content.date}), "orders")
    for index, report in enumerate(content.reports):
        report_parts = report_resources(content, report, patient, doctor_role, encounter, index)
        resources.extend(report_parts[:-1])  # the lab observations
        add(report_parts[-1], "reports")  # the DiagnosticReport
    for index, item in enumerate(content.immunizations):
        add(immunization_resource(content, item, patient, doctor_role, encounter, index), "immunizations")
    attachment = attachment_resource(content)
    if attachment:
        add(attachment, "attachment")

    attestation = HL7_CODE + "composition-attestationmode"
    attesters = [{"mode": [{"system": attestation, "code": "legal"}], "time": content.date,
                  "party": reference(doctor_role)}]
    if approving_role:
        attesters.append({"mode": [{"system": attestation, "code": "professional"}], "time": content.date,
                          "party": reference(approving_role)})
    type_code, type_display = COMPOSITION_TYPES[content.record_type]
    if type_code:
        composition_type = {"coding": [{"system": SNOMED, "code": type_code, "display": type_display}],
                            "text": type_display}
    else:
        composition_type = {"text": type_display}
    composition = make_resource("Composition", content.key, content.title, {
        "status": "final",
        "identifier": {"system": "urn:ietf:rfc:3986", "value": f"urn:uuid:{resource_id('Composition', content.key)}"},
        "type": composition_type, "subject": reference(patient), "encounter": encounter_reference(encounter),
        "date": content.date, "author": [reference(doctor_role)], "attester": attesters, "title": content.title,
        "custodian": reference(organization), "section": build_sections(content, groups)}, content.record_type)
    resources.insert(0, composition)
    entries = [{"fullUrl": f"urn:uuid:{resource['id']}", "resource": resource} for resource in resources]
    bundle = {"resourceType": "Bundle", "id": resource_id("Bundle", f"{content.key}-v{version}"),
              "meta": {"versionId": str(version), "profile": [PROFILE_BASE + "DocumentBundle"]},
              "identifier": {"system": "urn:ietf:rfc:3986",
                             "value": f"urn:uuid:{resource_id('Bundle', content.key)}-v{version}"},
              "type": "document", "timestamp": datetime.now(timezone.utc).isoformat(), "entry": entries}
    return clean(bundle)
