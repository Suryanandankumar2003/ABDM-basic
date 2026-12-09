"""Stored FHIR records: generation with versioning, local structure checks, HL7 validation and routes."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from app.config import PROJECT_ROOT, settings
from app.database import get_db
from app.fhir import FHIR_VERSION, IG_PACKAGE, PROFILE_BASE, build_bundle, get_clinical_content
from app.models import ClinicalDocument, Encounter, FHIRRecord, Prescription, User, utcnow
from app.schemas import FHIRGenerateInput
from app.security import require
from app.services import audit, page_params, paginate

router = APIRouter(prefix="/api/fhir", tags=["FHIR records"])
SOURCE_MODELS = {"consultation": Encounter, "prescription": Prescription, "document": ClinicalDocument}


# ---------- Local structure checks ----------

def issue(severity: str, message: str, location: str = "Bundle", category: str = "structure") -> dict:
    return {"severity": severity, "category": category, "message": message, "location": location}


def find_references(value, found: list[str]) -> None:
    """Collect every "urn:uuid:..." reference inside a resource, in the order they appear."""
    if isinstance(value, dict):
        if value.get("reference", "").startswith("urn:uuid:"):
            found.append(value["reference"])
        for child in value.values():
            find_references(child, found)
    elif isinstance(value, list):
        for child in value:
            find_references(child, found)


def resource_problems(resource: dict) -> list[str]:
    """Fields the NRCES profiles require for some resource types."""
    kind = resource.get("resourceType")
    required = []
    if kind == "Composition":
        required = [("author", "Composition needs an author"), ("section", "Composition needs at least one section"),
                    ("subject", "Composition needs a patient subject")]
    elif kind == "MedicationRequest":
        required = [("dosageInstruction", "MedicationRequest needs dosageInstruction"),
                    ("requester", "MedicationRequest needs requester"),
                    ("subject", "MedicationRequest needs a patient subject")]
    elif kind == "DiagnosticReport":
        required = [("result", "DiagnosticReport needs at least one result"),
                    ("conclusion", "DiagnosticReport needs a conclusion"),
                    ("resultsInterpreter", "DiagnosticReport needs a resultsInterpreter")]
    elif kind == "Immunization":
        required = [("occurrenceDateTime", "Immunization needs occurrenceDateTime"),
                    ("patient", "Immunization needs a patient")]
    return [message for field, message in required if not resource.get(field)]


def precheck_bundle(bundle: dict, warnings: list[str] | None = None) -> list[dict]:
    """Quick local checks of a document Bundle before the (slow) official HL7 validator runs."""
    issues = []
    if bundle.get("resourceType") != "Bundle":
        issues.append(issue("error", "Resource type must be Bundle"))
    if bundle.get("type") != "document":
        issues.append(issue("error", "Bundle type must be document"))
    entries = bundle.get("entry", [])
    if not entries or entries[0].get("resource", {}).get("resourceType") != "Composition":
        issues.append(issue("error", "Composition must be the first Bundle entry"))
    if not bundle.get("identifier"):
        issues.append(issue("error", "Document Bundle needs an identifier"))
    if not bundle.get("timestamp"):
        issues.append(issue("error", "Document Bundle needs a timestamp"))
    meta = bundle.get("meta", {})
    if not meta.get("versionId") or PROFILE_BASE + "DocumentBundle" not in meta.get("profile", []):
        issues.append(issue("error", "Document Bundle needs its version and NRCES profile"))

    # Every entry needs a unique fullUrl that matches its resource id.
    full_urls = set()
    for index, entry in enumerate(entries):
        resource = entry.get("resource", {})
        full_url = entry.get("fullUrl")
        location = f"Bundle.entry[{index}]"
        if not full_url or full_url in full_urls:
            issues.append(issue("error", "Entry fullUrl is missing or duplicated", location))
        if full_url and resource.get("id") and full_url != f"urn:uuid:{resource['id']}":
            issues.append(issue("error", "Entry fullUrl must match its resource id", location))
        full_urls.add(full_url)
        if not resource.get("id"):
            issues.append(issue("error", "Resource id is missing", location))
    known_urls = set()
    for entry in entries:
        if entry.get("fullUrl") and entry.get("resource", {}).get("id"):
            known_urls.add(entry["fullUrl"])

    # Required fields, and references that must point to another entry of this Bundle.
    for index, entry in enumerate(entries):
        resource = entry.get("resource", {})
        location = f"Bundle.entry[{index}].{resource.get('resourceType', 'Resource')}"
        for message in resource_problems(resource):
            issues.append(issue("error", message, location))
        references = []
        find_references(resource, references)
        for target in references:
            if target not in known_urls:
                issues.append(issue("error", f"Dangling reference {target}", location))
    for warning in warnings or []:
        issues.append(issue("warning", warning, "ClinicalContent", "source"))
    return issues


def has_errors(issues: list[dict]) -> bool:
    for item in issues:
        if item.get("severity") in {"fatal", "error"}:
            return True
    return False


# ---------- Generating versioned records ----------

def source_record(db: Session, source_type: str, source_id: int, hospital_id: int):
    """The consultation, prescription or document a FHIR record was made from (own hospital only)."""
    model = SOURCE_MODELS.get(source_type)
    if not model:
        raise HTTPException(422, "Choose a supported source type")
    source = db.get(model, source_id)
    if not source or source.hospital_id != hospital_id:
        raise HTTPException(404, "Clinical source not found")
    return source


def current_source_approved(db: Session, record: FHIRRecord) -> bool:
    """A record may only be shared while its source is still approved (not cancelled since)."""
    try:
        source = source_record(db, record.source_type, record.source_id, record.hospital_id)
    except HTTPException:
        return False
    return source.status == "approved"


def generate_source_record(db: Session, user: User, source_type: str, source_id: int) -> FHIRRecord:
    """Build the bundle for an approved source and store it as the next version. The caller commits."""
    if user.hospital_id is None:
        raise HTTPException(403, "This account does not belong to a hospital")
    source = source_record(db, source_type, source_id, user.hospital_id)
    content = get_clinical_content(db, source_type, source_id, user.hospital_id)
    last_version = db.scalar(select(FHIRRecord.version).where(FHIRRecord.source_type == source_type,
                                                              FHIRRecord.source_id == source_id))
    version = (last_version or 0) + 1
    bundle = build_bundle(content, version)
    prechecks = precheck_bundle(bundle, content.text.get("warnings", []))
    record = db.scalar(select(FHIRRecord).where(FHIRRecord.source_type == source_type,
                                                FHIRRecord.source_id == source_id,
                                                FHIRRecord.hospital_id == user.hospital_id))
    if not record:
        record = FHIRRecord(hospital_id=user.hospital_id, source_type=source_type, source_id=source_id)
        db.add(record)
    # A new version always starts unvalidated.
    record.patient_id = source.patient_id
    record.record_type = content.record_type
    record.title = content.title
    record.version = version
    record.bundle = bundle
    record.prechecks = prechecks
    record.validation_status = "not_validated"
    record.validation_issues = []
    record.validator = None
    record.validated_at = None
    record.generated_by_id = user.id
    record.generated_at = utcnow()
    db.flush()
    audit(db, user, "fhir.generate", "fhir_record", record.id,
          {"source_type": source_type, "source_id": source_id, "version": version}, hospital_id=user.hospital_id)
    return record


# ---------- Official HL7 validation ----------

def java_executable() -> str | None:
    """The first Java 21 found: JAVA_PATH, a JDK in backend/tools, or java on the PATH."""
    candidates = []
    if settings.java_path:
        candidates.append(settings.java_path)
    for path in (PROJECT_ROOT / "backend" / "tools").glob("jdk-*/bin/java.exe"):
        candidates.append(str(path))
    if shutil.which("java"):
        candidates.append(shutil.which("java"))
    for executable in candidates:
        try:
            result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if re.search(r'version "21(?:\.|"|\+)', result.stderr + result.stdout):
            return executable
    return None


def operation_issues(outcome: dict, entries: list[dict]) -> list[dict]:
    """Convert the validator's OperationOutcome into our issue format, naming the resource of each entry."""
    issues = []
    for item in outcome.get("issue", []):
        location = item.get("location") or item.get("expression") or ["Bundle"]
        location = location[0] if isinstance(location, list) else str(location)
        match = re.search(r"Bundle\.entry\[(\d+)\]", location)
        if match and int(match.group(1)) < len(entries):
            index = int(match.group(1))
            resource = entries[index].get("resource", {})
            location = f"Bundle.entry[{index}].{resource.get('resourceType', 'Resource')}/{resource.get('id', '')}"
        message = item.get("details", {}).get("text") or item.get("diagnostics", "FHIR validation issue")
        issues.append(issue(item.get("severity", "error"), message, location, item.get("code", "validation")))
    return issues


def validator_error(category: str, message: str, validator: str) -> tuple[str, list[dict], str]:
    return "error", [issue("error", message, "validator", category)], validator


def validate_bundle(bundle: dict) -> tuple[str, list[dict], str]:
    """Run the HL7 FHIR validator JAR with the ABDM implementation guide. Returns (status, issues, validator)."""
    jar = Path(settings.fhir_validator_jar)
    if not jar.is_absolute():
        jar = PROJECT_ROOT / jar
    jar = jar.resolve()
    java = java_executable()
    base = f"FHIR {FHIR_VERSION}; IG {IG_PACKAGE}; terminology {settings.fhir_tx_server}"
    if not java:
        return validator_error("setup", "Java 21 was not found. Run backend/setup_validator.ps1.", base)
    if not jar.is_file():
        return validator_error("setup", "HL7 validator JAR was not found. Run backend/setup_validator.ps1.", base)
    with tempfile.TemporaryDirectory(prefix="abdm-fhir-") as folder:
        bundle_path = Path(folder) / "bundle.json"
        outcome_path = Path(folder) / "outcome.json"
        bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
        command = [java, "-jar", str(jar), str(bundle_path), "-version", FHIR_VERSION, "-ig", IG_PACKAGE,
                   "-tx", settings.fhir_tx_server.strip() or "n/a", "-output", str(outcome_path)]
        try:
            process = subprocess.run(command, capture_output=True, text=True, timeout=900, cwd=folder)
        except subprocess.TimeoutExpired:
            return validator_error("timeout", "HL7 validation exceeded the 15-minute limit", base)
        except OSError:
            return validator_error("execution", "The HL7 validator could not be started", base)
        if not outcome_path.is_file():
            return validator_error("output", "The validator did not produce an OperationOutcome", base)
        try:
            outcome = json.loads(outcome_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return validator_error("output", "The validator output was not valid JSON", base)
    if outcome.get("resourceType") != "OperationOutcome":
        return validator_error("output", "The validator output was not an OperationOutcome", base)
    issues = operation_issues(outcome, bundle.get("entry", []))
    version = re.search(r"FHIR Validation tool Version\s+([\d.]+)", process.stdout + process.stderr, re.I)
    validator = f"HL7 FHIR Validator {version.group(1) if version else '7.x'}; {base}"
    if has_errors(issues):
        return "invalid", issues, validator
    if process.returncode != 0 and not issues:
        return validator_error("execution", "The validator exited unsuccessfully without a usable issue report",
                               validator)
    return "valid", issues, validator


# ---------- Routes ----------

def record_view(record: FHIRRecord, detail: bool = False) -> dict:
    result = {"id": record.id, "hospital_id": record.hospital_id, "patient_id": record.patient_id,
              "patient_name": record.patient.full_name, "source_type": record.source_type,
              "source_id": record.source_id, "record_type": record.record_type, "title": record.title,
              "version": record.version, "validation_status": record.validation_status,
              "validation_issues": record.validation_issues, "prechecks": record.prechecks,
              "validator": record.validator, "validated_at": record.validated_at,
              "generated_by_id": record.generated_by_id, "generated_at": record.generated_at,
              "hip_eligible": record.hip_eligible}
    if detail:
        result["bundle"] = record.bundle
        result["resources"] = []
        for entry in record.bundle.get("entry", []):
            result["resources"].append({"resourceType": entry["resource"].get("resourceType"),
                                        "id": entry["resource"].get("id")})
    return result


def own_record(db: Session, record_id: int, user: User) -> FHIRRecord:
    record = db.scalar(select(FHIRRecord).options(selectinload(FHIRRecord.patient)).where(
        FHIRRecord.id == record_id, FHIRRecord.hospital_id == user.hospital_id))
    if not record:
        raise HTTPException(404, "FHIR record not found")
    return record


@router.get("/records")
def list_records(patient_id: int | None = None, validation_status: str | None = None, source_type: str | None = None,
                 paging: tuple = Depends(page_params), user: User = Depends(require("fhir:read")),
                 db: Session = Depends(get_db)):
    query = select(FHIRRecord).options(selectinload(FHIRRecord.patient)).where(FHIRRecord.hospital_id == user.hospital_id)
    if patient_id is not None:
        query = query.where(FHIRRecord.patient_id == patient_id)
    if validation_status:
        query = query.where(FHIRRecord.validation_status == validation_status)
    if source_type:
        query = query.where(FHIRRecord.source_type == source_type)
    query = query.order_by(FHIRRecord.generated_at.desc(), FHIRRecord.id.desc())
    result = paginate(db, query, paging, record_view)
    for item in result["items"]:
        record = db.get(FHIRRecord, item["id"])  # already loaded by paginate, so no extra query
        item["hip_eligible"] = item["hip_eligible"] and current_source_approved(db, record)
    return result


@router.post("/records", status_code=201)
def generate_record(data: FHIRGenerateInput, request: Request, user: User = Depends(require("fhir:generate")),
                    db: Session = Depends(get_db)):
    try:
        record = generate_source_record(db, user, data.source_type, data.source_id)
        db.commit()
    except IntegrityError:
        # Two requests created the first version at the same time.
        db.rollback()
        raise HTTPException(409, "This source already has a FHIR record; try generating it again")
    except Exception:
        db.rollback()
        raise
    db.refresh(record)
    return record_view(record, True)


@router.get("/records/{record_id}")
def get_record(record_id: int, request: Request, user: User = Depends(require("fhir:read")),
               db: Session = Depends(get_db)):
    record = own_record(db, record_id, user)
    result = record_view(record, True)
    result["source_approved"] = current_source_approved(db, record)
    result["hip_eligible"] = result["hip_eligible"] and result["source_approved"]
    audit(db, user, "fhir.view", "fhir_record", record.id, {"version": record.version}, request)
    db.commit()
    return result


@router.post("/records/{record_id}/validate")
def validate_record(record_id: int, request: Request, user: User = Depends(require("fhir:generate")),
                    db: Session = Depends(get_db)):
    record = own_record(db, record_id, user)
    if not current_source_approved(db, record):
        raise HTTPException(409, "The source record is no longer approved")
    version = record.version
    bundle = json.loads(json.dumps(record.bundle))  # a private copy, because validation can take minutes
    prechecks = list(record.prechecks)
    db.commit()  # end the transaction so the database is not locked while the validator runs
    if has_errors(prechecks):
        status, issues, validator = "invalid", prechecks, "Local checks; official HL7 validation skipped"
    else:
        status, issues, validator = validate_bundle(bundle)
        issues = prechecks + issues
    # The record may have been regenerated or its source cancelled while the validator was running.
    db.expire(record)
    db.refresh(record)
    if record.version != version:
        raise HTTPException(409, "FHIR record changed while validation was running; validate the new version")
    if not current_source_approved(db, record):
        status = "invalid"
        issues.append(issue("error", "The source record is no longer approved", "source", "source"))
    record.validation_status = status
    record.validation_issues = issues
    record.validator = validator
    record.validated_at = utcnow() if status in {"valid", "invalid"} else None
    audit(db, user, "fhir.validate", "fhir_record", record.id,
          {"version": version, "status": status, "issue_count": len(issues)}, request)
    db.commit()
    db.refresh(record)
    return record_view(record, True)


@router.get("/records/{record_id}/download")
def download_record(record_id: int, request: Request, user: User = Depends(require("fhir:read")),
                    db: Session = Depends(get_db)):
    record = own_record(db, record_id, user)
    filename = f"{record.record_type}-{record.source_type}-{record.source_id}-v{record.version}.json"
    audit(db, user, "fhir.download", "fhir_record", record.id, {"version": record.version}, request)
    db.commit()
    return Response(content=json.dumps(record.bundle, ensure_ascii=False), media_type="application/fhir+json",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
