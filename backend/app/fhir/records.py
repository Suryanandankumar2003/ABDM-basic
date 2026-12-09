import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from app.config import PROJECT_ROOT, settings
from app.database import get_db
from app.models import ClinicalDocument, Encounter, FHIRRecord, Prescription, User, utcnow
from app.schemas import FHIRGenerateInput
from app.security import require
from app.services import audit, page
from .content import (ABHA_TYPE, ICD_CACHE, IG_PACKAGE, FHIR_VERSION, LOINC, PROFILE_BASE,
    ClinicalContent, condition_content, get_clinical_content, httpx, observation_content,
    resource_id)
from .resources import (build_bundle, organization_resource, patient_resource)
router = APIRouter(prefix="/api/fhir", tags=["FHIR records"])

def precheck_bundle(bundle: dict, warnings: list[str] | None = None) -> list[dict]:
    issues = []
    def issue(severity, message, location="Bundle"):
        issues.append({"severity": severity, "category": "structure", "message": message, "location": location})
    if bundle.get("resourceType") != "Bundle": issue("error", "Resource type must be Bundle")
    if bundle.get("type") != "document": issue("error", "Bundle type must be document")
    entries = bundle.get("entry", [])
    if not entries or entries[0].get("resource", {}).get("resourceType") != "Composition": issue("error", "Composition must be the first Bundle entry")
    if not bundle.get("identifier"): issue("error", "Document Bundle needs an identifier")
    if not bundle.get("timestamp"): issue("error", "Document Bundle needs a timestamp")
    if not bundle.get("meta", {}).get("versionId") or PROFILE_BASE + "DocumentBundle" not in bundle.get("meta", {}).get("profile", []):
        issue("error", "Document Bundle needs its version and NRCES profile")
    full_urls = set()
    ids = {}
    for index, entry in enumerate(entries):
        resource = entry.get("resource", {})
        full_url = entry.get("fullUrl")
        location = f"Bundle.entry[{index}]"
        if not full_url or full_url in full_urls: issue("error", "Entry fullUrl is missing or duplicated", location)
        if full_url and resource.get("id") and full_url != f"urn:uuid:{resource['id']}":
            issue("error", "Entry fullUrl must match its resource id", location)
        full_urls.add(full_url)
        if not resource.get("id"): issue("error", "Resource id is missing", location)
        if full_url and resource.get("id"): ids[full_url] = resource
    for index, entry in enumerate(entries):
        resource = entry.get("resource", {})
        location = f"Bundle.entry[{index}].{resource.get('resourceType', 'Resource')}"
        if resource.get("resourceType") == "Composition":
            if not resource.get("author"): issue("error", "Composition needs an author", location)
            if not resource.get("section"): issue("error", "Composition needs at least one section", location)
            if not resource.get("subject"): issue("error", "Composition needs a patient subject", location)
        if resource.get("resourceType") == "MedicationRequest":
            if not resource.get("dosageInstruction"): issue("error", "MedicationRequest needs dosageInstruction", location)
            if not resource.get("requester"): issue("error", "MedicationRequest needs requester", location)
            if not resource.get("subject"): issue("error", "MedicationRequest needs a patient subject", location)
        if resource.get("resourceType") == "DiagnosticReport":
            if not resource.get("result"): issue("error", "DiagnosticReport needs at least one result", location)
            if not resource.get("conclusion"): issue("error", "DiagnosticReport needs a conclusion", location)
            if not resource.get("resultsInterpreter"): issue("error", "DiagnosticReport needs a resultsInterpreter", location)
        if resource.get("resourceType") == "Immunization" and not resource.get("occurrenceDateTime"):
            issue("error", "Immunization needs occurrenceDateTime", location)
        if resource.get("resourceType") == "Immunization" and not resource.get("patient"):
            issue("error", "Immunization needs a patient", location)
        def find_references(value):
            if isinstance(value, dict):
                if value.get("reference", "").startswith("urn:uuid:") and value["reference"] not in ids:
                    issue("error", f"Dangling reference {value['reference']}", location)
                for child in value.values(): find_references(child)
            elif isinstance(value, list):
                for child in value: find_references(child)
        find_references(resource)
    if warnings:
        for warning in warnings: issues.append({"severity": "warning", "category": "source", "message": warning, "location": "ClinicalContent"})
    return issues

def has_errors(issues: list[dict]) -> bool:
    return any(item.get("severity") in {"fatal", "error"} for item in issues)

def source_record(db: Session, source_type: str, source_id: int, hospital_id: int):
    models = {"consultation": Encounter, "prescription": Prescription, "document": ClinicalDocument}
    model = models.get(source_type)
    if not model: raise HTTPException(422, "Choose a supported source type")
    source = db.get(model, source_id)
    if not source or source.hospital_id != hospital_id: raise HTTPException(404, "Clinical source not found")
    return source

def generate_source_record(db: Session, user: User, source_type: str, source_id: int) -> FHIRRecord:
    if user.hospital_id is None: raise HTTPException(403, "This account does not belong to a hospital")
    source = source_record(db, source_type, source_id, user.hospital_id)
    patient_id = source.patient_id
    content = get_clinical_content(db, source_type, source_id, user.hospital_id)
    version = db.scalar(select(FHIRRecord.version).where(FHIRRecord.source_type == source_type,
                        FHIRRecord.source_id == source_id))
    version = (version or 0) + 1
    bundle = build_bundle(content, version)
    prechecks = precheck_bundle(bundle, content.text.get("warnings", []))
    record = db.scalar(select(FHIRRecord).where(FHIRRecord.source_type == source_type,
                          FHIRRecord.source_id == source_id, FHIRRecord.hospital_id == user.hospital_id))
    if record:
        record.patient_id = patient_id; record.record_type = content.record_type; record.title = content.title
        record.version = version; record.bundle = bundle; record.prechecks = prechecks
        record.validation_status = "not_validated"; record.validation_issues = []
        record.validator = None; record.validated_at = None; record.generated_by_id = user.id; record.generated_at = utcnow()
    else:
        record = FHIRRecord(hospital_id=user.hospital_id, patient_id=patient_id, source_type=source_type,
            source_id=source_id, record_type=content.record_type, title=content.title, version=version,
            bundle=bundle, prechecks=prechecks, validation_status="not_validated", validation_issues=[],
            generated_by_id=user.id, generated_at=utcnow())
        db.add(record)
    db.flush()
    audit(db, user, "fhir.generate", "fhir_record", record.id,
          {"source_type": source_type, "source_id": source_id, "version": version}, hospital_id=user.hospital_id)
    return record

def java_executable() -> str | None:
    candidates = []
    if settings.java_path: candidates.append(settings.java_path)
    tools = PROJECT_ROOT / "backend" / "tools"
    candidates.extend(str(path) for path in tools.glob("jdk-*/bin/java.exe"))
    if shutil.which("java"): candidates.append(shutil.which("java"))
    for executable in candidates:
        try:
            result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=10)
            output = result.stderr + result.stdout
            if re.search(r'version "21(?:\.|"|\+)', output): return executable
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None

def operation_issues(outcome: dict) -> list[dict]:
    issues = []
    for item in outcome.get("issue", []):
        details = item.get("details", {}).get("text")
        location = item.get("location") or item.get("expression") or ["Bundle"]
        location = location[0] if isinstance(location, list) else str(location)
        match = re.search(r"Bundle\.entry\[(\d+)\]", location)
        if match:
            index = int(match.group(1)); entries = outcome.get("_bundle_entries", [])
            if index < len(entries):
                resource = entries[index].get("resource", {})
                location = f"Bundle.entry[{index}].{resource.get('resourceType', 'Resource')}/{resource.get('id', '')}"
        issues.append({"severity": item.get("severity", "error"), "category": item.get("code", "validation"),
                       "message": details or item.get("diagnostics", "FHIR validation issue"), "location": location})
    return issues

def validate_bundle(bundle: dict) -> tuple[str, list[dict], str]:
    jar_setting = Path(settings.fhir_validator_jar)
    jar = (PROJECT_ROOT / jar_setting).resolve() if not jar_setting.is_absolute() else jar_setting.resolve()
    java = java_executable()
    base = f"FHIR {FHIR_VERSION}; IG {IG_PACKAGE}; terminology {settings.fhir_tx_server}"
    if not java: return "error", [{"severity": "error", "category": "setup", "message": "Java 21 was not found. Run backend/setup_validator.ps1.", "location": "validator"}], base
    if not jar.is_file(): return "error", [{"severity": "error", "category": "setup", "message": "HL7 validator JAR was not found. Run backend/setup_validator.ps1.", "location": "validator"}], base
    with tempfile.TemporaryDirectory(prefix="abdm-fhir-") as folder:
        bundle_path = Path(folder) / "bundle.json"
        outcome_path = Path(folder) / "outcome.json"
        bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
        tx_server = settings.fhir_tx_server.strip() or "n/a"
        command = [java, "-jar", str(jar), str(bundle_path), "-version", FHIR_VERSION,
                   "-ig", IG_PACKAGE, "-tx", tx_server, "-output", str(outcome_path)]
        try:
            process = subprocess.run(command, capture_output=True, text=True, timeout=900, cwd=folder)
        except subprocess.TimeoutExpired:
            return "error", [{"severity": "error", "category": "timeout", "message": "HL7 validation exceeded the 15-minute limit", "location": "validator"}], base
        except OSError:
            return "error", [{"severity": "error", "category": "execution", "message": "The HL7 validator could not be started", "location": "validator"}], base
        if not outcome_path.is_file():
            return "error", [{"severity": "error", "category": "output", "message": "The validator did not produce an OperationOutcome", "location": "validator"}], base
        try: outcome = json.loads(outcome_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "error", [{"severity": "error", "category": "output", "message": "The validator output was not valid JSON", "location": "validator"}], base
        if outcome.get("resourceType") != "OperationOutcome":
            return "error", [{"severity": "error", "category": "output", "message": "The validator output was not an OperationOutcome", "location": "validator"}], base
        outcome["_bundle_entries"] = bundle.get("entry", [])
        issues = operation_issues(outcome)
        version_match = re.search(r"FHIR Validation tool Version\s+([\d.]+)", process.stdout + process.stderr, re.I)
        tool_version = version_match.group(1) if version_match else "7.x"
        validator = f"HL7 FHIR Validator {tool_version}; {base}"
        if has_errors(issues): return "invalid", issues, validator
        if process.returncode != 0 and not issues:
            return "error", [{"severity": "error", "category": "execution", "message": "The validator exited unsuccessfully without a usable issue report", "location": "validator"}], validator
        return "valid", issues, validator

def current_source_approved(db: Session, record: FHIRRecord) -> bool:
    try: source = source_record(db, record.source_type, record.source_id, record.hospital_id)
    except HTTPException: return False
    return source.status == "approved"

def record_view(record: FHIRRecord, detail=False) -> dict:
    result = {"id": record.id, "hospital_id": record.hospital_id, "patient_id": record.patient_id,
        "patient_name": record.patient.full_name, "source_type": record.source_type, "source_id": record.source_id,
        "record_type": record.record_type, "title": record.title, "version": record.version,
        "validation_status": record.validation_status, "validation_issues": record.validation_issues,
        "prechecks": record.prechecks, "validator": record.validator, "validated_at": record.validated_at,
        "generated_by_id": record.generated_by_id, "generated_at": record.generated_at,
        "hip_eligible": record.hip_eligible}
    if detail:
        result["bundle"] = record.bundle
        result["resources"] = [{"resourceType": entry["resource"].get("resourceType"), "id": entry["resource"].get("id")}
                                for entry in record.bundle.get("entry", [])]
    return result

@router.get("/records")
def list_records(patient_id: int | None = None, validation_status: str | None = None,
                 source_type: str | None = None, page_number: int = Query(1, alias="page", ge=1),
                 page_size: int = Query(20, ge=1, le=100), user: User = Depends(require("fhir:read")),
                 db: Session = Depends(get_db)):
    query = select(FHIRRecord).options(selectinload(FHIRRecord.patient)).where(FHIRRecord.hospital_id == user.hospital_id)
    if patient_id is not None: query = query.where(FHIRRecord.patient_id == patient_id)
    if validation_status: query = query.where(FHIRRecord.validation_status == validation_status)
    if source_type: query = query.where(FHIRRecord.source_type == source_type)
    result = page(query.order_by(FHIRRecord.generated_at.desc(), FHIRRecord.id.desc()), db, page_number, page_size)
    records = result["items"]
    result["items"] = [record_view(record) for record in records]
    for item, record in zip(result["items"], records):
        item["hip_eligible"] = item["hip_eligible"] and current_source_approved(db, record)
    return result

@router.post("/records", status_code=201)
def generate_record(data: FHIRGenerateInput, request: Request, user: User = Depends(require("fhir:generate")),
                    db: Session = Depends(get_db)):
    try:
        record = generate_source_record(db, user, data.source_type, data.source_id)
        db.commit(); db.refresh(record)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "This source already has a FHIR record; try generating it again")
    except Exception:
        db.rollback(); raise
    return record_view(record, True)

@router.get("/records/{record_id}")
def get_record(record_id: int, request: Request, user: User = Depends(require("fhir:read")), db: Session = Depends(get_db)):
    record = db.scalar(select(FHIRRecord).options(selectinload(FHIRRecord.patient)).where(
        FHIRRecord.id == record_id, FHIRRecord.hospital_id == user.hospital_id))
    if not record: raise HTTPException(404, "FHIR record not found")
    result = record_view(record, True)
    result["source_approved"] = current_source_approved(db, record)
    result["hip_eligible"] = result["hip_eligible"] and result["source_approved"]
    audit(db, user, "fhir.view", "fhir_record", record.id, {"version": record.version}, request); db.commit()
    return result

@router.post("/records/{record_id}/validate")
def validate_record(record_id: int, request: Request, user: User = Depends(require("fhir:generate")), db: Session = Depends(get_db)):
    record = db.scalar(select(FHIRRecord).where(FHIRRecord.id == record_id, FHIRRecord.hospital_id == user.hospital_id))
    if not record: raise HTTPException(404, "FHIR record not found")
    if not current_source_approved(db, record): raise HTTPException(409, "The source record is no longer approved")
    version = record.version
    bundle = json.loads(json.dumps(record.bundle))
    prechecks = list(record.prechecks)
    db.commit()
    if has_errors(prechecks):
        status, issues, validator = "invalid", prechecks, "Local checks; official HL7 validation skipped"
    else:
        status, issues, validator = validate_bundle(bundle)
        issues = [*prechecks, *issues]
    db.expire(record)
    db.refresh(record)
    if record.version != version: raise HTTPException(409, "FHIR record changed while validation was running; validate the new version")
    if not current_source_approved(db, record):
        status = "invalid"
        issues.append({"severity": "error", "category": "source", "message": "The source record is no longer approved", "location": "source"})
    record.validation_status = status; record.validation_issues = issues; record.validator = validator
    record.validated_at = utcnow() if status in {"valid", "invalid"} else None
    audit(db, user, "fhir.validate", "fhir_record", record.id,
          {"version": version, "status": status, "issue_count": len(issues)}, request)
    db.commit(); db.refresh(record)
    return record_view(record, True)

@router.get("/records/{record_id}/download")
def download_record(record_id: int, request: Request, user: User = Depends(require("fhir:read")), db: Session = Depends(get_db)):
    record = db.scalar(select(FHIRRecord).where(FHIRRecord.id == record_id, FHIRRecord.hospital_id == user.hospital_id))
    if not record: raise HTTPException(404, "FHIR record not found")
    filename = f"{record.record_type}-{record.source_type}-{record.source_id}-v{record.version}.json"
    audit(db, user, "fhir.download", "fhir_record", record.id, {"version": record.version}, request); db.commit()
    return Response(content=json.dumps(record.bundle, ensure_ascii=False), media_type="application/fhir+json",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
