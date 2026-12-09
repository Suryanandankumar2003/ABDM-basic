import base64
import html
import re
from datetime import date, datetime
from uuid import NAMESPACE_URL, uuid5

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.documents import UPLOAD_DIR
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
ABDM_TYPES = {
    "opd_consultation": "OPConsultRecord", "prescription": "PrescriptionRecord",
    "lab_report": "DiagnosticReportRecord", "discharge_summary": "DischargeSummaryRecord",
    "immunization": "ImmunizationRecord", "wellness": "WellnessRecord", "other": "HealthDocumentRecord",
    "clinical_note": "HealthDocumentRecord",
}
COMPOSITION_TYPES = {
    "OPConsultRecord": ("371530004", "Clinical consultation report"),
    "PrescriptionRecord": ("440545006", "Prescription record"),
    "DiagnosticReportRecord": ("721981007", "Diagnostic studies report"),
    "DischargeSummaryRecord": ("373942005", "Discharge summary"),
    "ImmunizationRecord": ("41000179103", "Immunization record"),
    "HealthDocumentRecord": ("419891008", "Record artifact"),
    "WellnessRecord": (None, "Wellness Record"),
}
ROUTE_ALIASES = {"po": "oral", "by mouth": "oral", "intravenous": "iv", "i.v.": "iv",
                 "intramuscular": "im", "s/c": "sc", "subcutaneous": "sc", "eye": "ophthalmic"}
FREQUENCY_ALIASES = {"TID": "TDS", "BID": "BD", "PRN": "SOS", "1-0-1": "BD", "1-1-1": "TDS",
                     "1-0-0": "OD", "0-0-1": "HS", "ONCE DAILY": "OD", "TWICE DAILY": "BD"}
ICD_CACHE = {}

class ClinicalContent(BaseModel):
    record_type: str
    key: str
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

def resource_id(kind: str, key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"abdm-hospital/{kind}/{key}"))

def reference(resource: dict) -> dict:
    return {"reference": f"urn:uuid:{resource['id']}"}

def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()
                if item is not None and item != "" and item != [] and item != {}}
    if isinstance(value, list): return [clean(item) for item in value if item is not None and item != "" and item != [] and item != {}]
    return value

def narrative(title: str, values: list[str] | None = None) -> dict:
    text = " ".join(item for item in [title, *(values or [])] if item)
    return {"status": "generated", "div": f'<div xmlns="http://www.w3.org/1999/xhtml"><p>{html.escape(text)}</p></div>'}

def profile_name(kind: str, content: ClinicalContent | None = None) -> str | None:
    if kind == "Composition" and content: return content.record_type
    if kind == "Bundle": return "DocumentBundle"
    if kind == "Observation":
        return "ObservationBodyMeasurement" if content and content.record_type == "WellnessRecord" else "ObservationVitalSigns"
    if kind == "DiagnosticReport": return "DiagnosticReportLab"
    return {"Organization": "Organization", "Patient": "Patient", "Practitioner": "Practitioner",
            "PractitionerRole": "PractitionerRole", "Encounter": "Encounter", "Condition": "Condition",
            "AllergyIntolerance": "AllergyIntolerance", "MedicationRequest": "MedicationRequest",
            "ServiceRequest": "ServiceRequest", "Immunization": "Immunization",
            "DocumentReference": "DocumentReference"}.get(kind)

def make_resource(kind: str, key: str, title: str, data: dict,
                  content: ClinicalContent | None = None, profile: str | None = None) -> dict:
    profile = profile or profile_name(kind, content)
    resource = {"resourceType": kind, "id": resource_id(kind, key)}
    if profile: resource["meta"] = {"profile": [PROFILE_BASE + profile]}
    resource["text"] = narrative(title, [str(item) for item in data.values() if isinstance(item, str)])
    resource.update(data)
    return clean(resource)

def iso_date(value) -> str | None:
    if not value: return None
    if isinstance(value, (date, datetime)):
        return value.isoformat() + ("Z" if isinstance(value, datetime) and value.tzinfo is None else "")
    text = str(value).strip()
    try:
        if "T" in text:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return text if re.fullmatch(r"\d{4}(?:-\d{2})?(?:-\d{2})?", text) else None

def reviewed(field):
    if isinstance(field, dict) and "value" in field:
        if field.get("review") not in {"accepted", "edited"}: return None
        return field.get("value")
    return field

def reviewed_data(data):
    if isinstance(data, dict) and "value" in data: return reviewed(data)
    if isinstance(data, dict): return {key: reviewed_data(value) for key, value in data.items()}
    if isinstance(data, list): return [reviewed_data(value) for value in data]
    return data

def verify_icd10(code: str) -> tuple[bool, str | None]:
    code = (code or "").strip().upper()
    if not code: return False, None
    if code in ICD_CACHE: return ICD_CACHE[code]
    if settings.fhir_tx_server.strip().lower() == "n/a": return False, None
    try:
        response = httpx.get(f"{settings.fhir_tx_server.rstrip('/')}/r4/CodeSystem/$lookup",
                             params={"system": ICD10, "code": code}, timeout=20)
        response.raise_for_status()
        result = response.json()
        display = next((item.get("valueString") for item in result.get("parameter", [])
                        if item.get("name") == "display" and item.get("valueString")), None)
        ICD_CACHE[code] = (bool(display), display)
    except (httpx.HTTPError, ValueError, TypeError):
        return False, None
    return ICD_CACHE[code]

def hospital_content(hospital: Hospital) -> dict:
    return {"id": hospital.id, "name": hospital.name, "code": hospital.code, "hfr_id": hospital.hfr_id,
            "address": hospital.address, "city": hospital.city, "state": hospital.state,
            "pincode": hospital.pincode, "phone": hospital.phone, "email": hospital.email}

def patient_content(patient: Patient) -> dict:
    return {"id": patient.id, "patient_code": patient.patient_code, "name": patient.full_name,
            "gender": patient.gender, "birth_date": patient.date_of_birth or patient.year_of_birth,
            "mobile": patient.mobile, "abha_number": patient.abha_number if patient.abha_verified else None,
            "abha_verified": patient.abha_verified}

def doctor_content(doctor: Doctor | None) -> dict:
    if not doctor: return {}
    return {"id": doctor.id, "name": doctor.full_name, "registration_number": doctor.registration_number,
            "hpr_id": doctor.hpr_id, "qualification": doctor.qualification,
            "specialization": doctor.specialization, "department": doctor.department}

def encounter_content(encounter: Encounter, inpatient=False) -> dict:
    return {"id": encounter.id, "start": encounter.visit_at.isoformat(), "end": encounter.approved_at.isoformat() if encounter.approved_at else None,
            "reason": encounter.chief_complaint, "inpatient": inpatient,
            "status": "finished" if encounter.status == "approved" else "in-progress"}

def condition_content(rows: list, warnings: list[str]) -> list[dict]:
    values = []
    for row in rows:
        def value(name, fallback=None):
            return getattr(row, name, None) if not isinstance(row, dict) else row.get(name, fallback)
        item = {"text": value("display") or value("text"),
                "clinical_status": value("clinical_status"), "verification_status": value("verification_status"),
                "onset": value("onset_date") or value("onset"), "note": value("note")}
        code = value("code") or value("icd10_code")
        if code:
            verified_code, display = verify_icd10(str(code))
            if verified_code: item.update(code=code, code_display=display)
            else: warnings.append(f"ICD-10 code {code} could not be verified; diagnosis exported as text")
        values.append(clean(item))
    return values

def observation_content(values: dict | list) -> list[dict]:
    rows = []
    if isinstance(values, dict):
        for name, value in values.items():
            if name == "systolic_bp":
                rows.append({"name": "blood_pressure", "systolic_bp": value,
                             "diastolic_bp": values.get("diastolic_bp")})
            elif name not in {"diastolic_bp"}:
                rows.append({"name": name, "value": value})
    else:
        for item in values:
            name = reviewed(item.get("name")); value = reviewed(item.get("value")); unit = reviewed(item.get("unit"))
            systolic = reviewed(item.get("systolic_bp"))
            diastolic = reviewed(item.get("diastolic_bp"))
            if name and systolic is not None:
                rows.append({"name": name, "systolic_bp": systolic, "diastolic_bp": diastolic})
            elif name and value is not None:
                rows.append({"name": name, "value": value, "unit": unit})
    result = []
    for item in rows:
        name = str(item.get("name", "")).casefold().replace(" ", "_")
        value = item.get("value")
        if name == "blood_pressure" and isinstance(value, str) and "/" in value:
            systolic, diastolic = value.split("/", 1)
            result.append({"name": "blood_pressure", "systolic": systolic.strip(), "diastolic": diastolic.strip()})
        elif name == "bp" and isinstance(value, str) and "/" in value:
            systolic, diastolic = value.split("/", 1)
            result.append({"name": "blood_pressure", "systolic": systolic.strip(), "diastolic": diastolic.strip()})
        elif name == "blood_pressure" and item.get("systolic_bp") is not None:
            result.append({"name": name, "systolic_bp": item["systolic_bp"],
                           "diastolic_bp": item.get("diastolic_bp")})
        else: result.append({"name": name, "value": value, "unit": item.get("unit")})
    return result

def medication_content(rows: list, warnings: list[str] | None = None) -> list[dict]:
    result = []
    for item in rows:
        if hasattr(item, "medicine_name"):
            result.append({"name": item.medicine_name, "dosage": item.dosage, "route": item.route,
                           "frequency": item.frequency, "duration_days": item.duration_days,
                           "quantity": item.quantity, "instructions": item.instructions})
        else:
            values = {key: reviewed(value) for key, value in item.items()}
            result.append({"name": values.get("name"), "dosage": values.get("dosage"), "route": values.get("route"),
                           "frequency": values.get("frequency"), "duration": values.get("duration"),
                           "duration_days": values.get("duration_days"), "quantity": values.get("quantity"),
                           "instructions": values.get("instructions")})
    result = [item for item in result if item.get("name")]
    if warnings is not None:
        for item in result:
            route = str(item.get("route") or "").strip().lower()
            frequency = str(item.get("frequency") or "").strip().upper()
            if route and ROUTE_ALIASES.get(route, route) not in ROUTES:
                warnings.append(f"Medicine route '{route}' was kept as text because it has no verified code")
            if frequency and FREQUENCY_ALIASES.get(frequency, frequency) not in FREQUENCIES:
                warnings.append(f"Medicine frequency '{frequency}' was kept as text because it has no verified code")
    return result

def document_file(document: ClinicalDocument) -> dict | None:
    path = (UPLOAD_DIR / document.storage_name).resolve()
    if path.parent != UPLOAD_DIR or not path.is_file(): return None
    return {"content_type": document.content_type, "data": base64.b64encode(path.read_bytes()).decode("ascii"),
            "title": document.file_name}

def get_clinical_content(db: Session, source_type: str, source_id: int, hospital_id: int) -> ClinicalContent:
    warnings = []
    if source_type == "consultation":
        source = db.scalar(select(Encounter).options(selectinload(Encounter.patient), selectinload(Encounter.doctor),
                            selectinload(Encounter.conditions)).where(Encounter.id == source_id, Encounter.hospital_id == hospital_id))
        if not source: raise HTTPException(404, "Consultation not found")
        if source.status != "approved": raise HTTPException(409, "Only approved consultations can generate FHIR")
        patient, doctor = source.patient, source.doctor
        if not doctor: raise HTTPException(422, "The consultation needs a responsible doctor")
        hospital = db.get(Hospital, hospital_id)
        condition_rows = condition_content(source.conditions, warnings)
        prescriptions = db.scalars(select(Prescription).options(selectinload(Prescription.items)).where(
            Prescription.hospital_id == hospital_id, Prescription.encounter_id == source.id,
            Prescription.doctor_id == doctor.id, Prescription.status == "approved")).all()
        medications = [medicine for row in prescriptions for medicine in medication_content(row.items, warnings)]
        encounter = encounter_content(source)
        return ClinicalContent(record_type="OPConsultRecord", key=f"consultation-{source.id}",
            title=f"Consultation · {patient.full_name}", date=source.approved_at.isoformat() if source.approved_at else source.visit_at.isoformat(),
            encounter=encounter, conditions=condition_rows, observations=observation_content(source.vitals or {}),
            medications=medications, text={"chief_complaint": source.chief_complaint,
                "history": source.history_present_illness, "findings": source.clinical_findings,
                "plan": source.treatment_plan, "follow_up": source.follow_up_instructions,
                "notes": source.doctor_notes, "warnings": warnings}, patient=patient_content(patient),
            doctor=doctor_content(doctor), organization=hospital_content(hospital))
    if source_type == "prescription":
        source = db.scalar(select(Prescription).options(selectinload(Prescription.patient), selectinload(Prescription.doctor),
                            selectinload(Prescription.items), selectinload(Prescription.encounter)).where(
                            Prescription.id == source_id, Prescription.hospital_id == hospital_id))
        if not source: raise HTTPException(404, "Prescription not found")
        if source.status != "approved": raise HTTPException(409, "Only approved prescriptions can generate FHIR")
        if not source.doctor: raise HTTPException(422, "The prescription needs a responsible doctor")
        hospital = db.get(Hospital, hospital_id)
        return ClinicalContent(record_type="PrescriptionRecord", key=f"prescription-{source.id}",
            title=f"Prescription · {source.patient.full_name}", date=source.approved_at.isoformat() if source.approved_at else source.prescription_date.isoformat(),
            encounter=encounter_content(source.encounter), medications=medication_content(source.items, warnings),
            text={"notes": source.notes}, patient=patient_content(source.patient),
            doctor=doctor_content(source.doctor), organization=hospital_content(hospital))
    document = db.scalar(select(ClinicalDocument).options(selectinload(ClinicalDocument.patient),
                              selectinload(ClinicalDocument.author_doctor), selectinload(ClinicalDocument.approved_by_doctor)).where(
                              ClinicalDocument.id == source_id, ClinicalDocument.hospital_id == hospital_id))
    if not document: raise HTTPException(404, "Clinical document not found")
    if document.status != "approved": raise HTTPException(409, "Only approved documents can generate FHIR")
    if not document.patient: raise HTTPException(422, "The document needs a registered patient")
    doctor = document.author_doctor
    if not doctor: raise HTTPException(422, "The document needs a responsible doctor")
    hospital = db.get(Hospital, hospital_id)
    data = reviewed_data(document.data or {})
    record_type = ABDM_TYPES.get(document.document_type, "HealthDocumentRecord")
    encounter_data = data.get("encounter", {})
    for label, value in (("visit", encounter_data.get("visit_date")), ("admission", encounter_data.get("admission_date")),
                         ("discharge", encounter_data.get("discharge_date"))):
        if value and not iso_date(value): warnings.append(f"The {label} date could not be normalized and was omitted")
    start = iso_date(encounter_data.get("visit_date") or encounter_data.get("admission_date"))
    end = iso_date(encounter_data.get("discharge_date"))
    encounter = {"start": start, "end": end, "reason": encounter_data.get("chief_complaint"),
                 "inpatient": document.document_type == "discharge_summary", "status": "finished"}
    condition_rows = condition_content(data.get("diagnoses", []), warnings)
    report_rows = []
    if data.get("lab_results"):
        report_rows.append({"name": next((item.get("panel_name") for item in data["lab_results"] if item.get("panel_name")), None),
                            "conclusion": data.get("report_conclusion"), "results": data["lab_results"]})
    attachment = document_file(document)
    if not attachment: warnings.append("Original document file was unavailable for attachment")
    date_value = (data.get("document_date") or encounter_data.get("visit_date") or
                  encounter_data.get("admission_date") or encounter_data.get("discharge_date"))
    document_date = iso_date(date_value)
    if date_value and not document_date: warnings.append("The document date could not be normalized; approval time was used")
    if not document_date:
        document_date = (document.approved_at or document.created_at).isoformat()
    return ClinicalContent(record_type=record_type, key=f"document-{document.id}", title=document.file_name,
        date=document_date,
        encounter=encounter, conditions=condition_rows, allergies=data.get("allergies", []),
        observations=observation_content(data.get("vitals", [])), medications=medication_content(data.get("medications", []), warnings),
        orders=data.get("orders", []), reports=report_rows, immunizations=data.get("immunizations", []),
        attachment=attachment, text={"chief_complaint": encounter_data.get("chief_complaint"),
          "history": encounter_data.get("history_of_present_illness"), "findings": encounter_data.get("examination_findings"),
          "plan": encounter_data.get("treatment_plan"), "follow_up": encounter_data.get("follow_up"),
          "notes": data.get("notes"), "hospital_course": encounter_data.get("hospital_course"),
          "approving_doctor": doctor_content(document.approved_by_doctor), "warnings": warnings},
        patient=patient_content(document.patient), doctor=doctor_content(doctor), organization=hospital_content(hospital))

