"""Upload, text extraction, staff review and doctor approval of clinical documents."""
import json
import re
import uuid
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import PROJECT_ROOT, settings
from app.database import SessionLocal, get_db
from app.models import ClinicalDocument, Doctor, Patient, User
from app.ocr import (MIME_TYPES, blank_data, extract_text_fields, field_value, normalize_date, read_text,
                     valid_partial_date, validate_file, value_map)
from app.schemas import DOCUMENT_TYPES, DocumentUpdate, ReasonInput
from app.security import require
from app.services import audit, current_doctor, get_or_404, mark_approved, name_similarity, page_params, paginate

router = APIRouter(tags=["clinical documents"])
UPLOAD_DIR = (PROJECT_ROOT / settings.upload_dir).resolve()
EDITABLE = {"draft", "rejected"}


# ---------- Stored files and background extraction ----------

def stored_file(doc: ClinicalDocument) -> Path | None:
    """Path of an uploaded file, or None when it is missing or would point outside the upload folder."""
    path = (UPLOAD_DIR / doc.storage_name).resolve()
    if path.parent != UPLOAD_DIR or not path.is_file():
        return None
    return path


def extract_document(document_id: int) -> None:
    """Background job run after an upload: read the file and store the extracted fields for review."""
    db = SessionLocal()
    try:
        document = db.get(ClinicalDocument, document_id)
        if not document or document.status not in EDITABLE:
            return
        try:
            suffix = Path(document.storage_name).suffix.lower()
            text = read_text((UPLOAD_DIR / document.storage_name).read_bytes(), suffix)
            if not text.strip():
                raise ValueError("The document contains no readable text")
            text = text[:500_000]
            extracted = extract_text_fields(text)
            # Never overwrite corrections that staff saved while extraction was running.
            baseline = document.ai_output or blank_data(document.document_type)
            if document.status not in EDITABLE or value_map(document.data or {}) != value_map(baseline):
                return
            document.text = text
            document.data = extracted
            document.ai_output = extracted
            if document.document_type == "other":
                document.document_type = extracted["document_type"]
            document.extraction_status = "completed"
            document.extraction_error = None
            document.ai_model = "Rules" if suffix in {".txt", ".docx"} else "OCR.space + rules"
        except Exception as error:
            # Any problem (unreadable file, OCR service down) is shown to staff, who can retry or type values.
            document.extraction_status = "failed"
            document.extraction_error = str(error)[:500]
            document.data = blank_data(document.document_type)
            document.ai_output = None
        audit(db, db.get(User, document.created_by_id), "document.extract", "clinical_document", document.id,
              {"extraction_status": document.extraction_status}, hospital_id=document.hospital_id)
        db.commit()
    finally:
        db.close()


# ---------- Review helpers ----------

def is_field(item) -> bool:
    return isinstance(item, dict) and "value" in item


def all_fields(data: dict) -> list[tuple[str, dict]]:
    """Every reviewable field with its path, such as ('patient.name', {...}) or ('medications.0.dosage', {...})."""
    fields = []
    for key, item in data.items():
        if is_field(item):
            fields.append((key, item))
        elif isinstance(item, dict):
            for name, field in item.items():
                if is_field(field):
                    fields.append((f"{key}.{name}", field))
        elif isinstance(item, list):
            for index, row in enumerate(item):
                if isinstance(row, dict):
                    for name, field in row.items():
                        if is_field(field):
                            fields.append((f"{key}.{index}.{name}", field))
    return fields


def mark_manual(field: dict) -> None:
    empty = field.get("value") in (None, "", [])
    field.update(source="manual", confidence=None, evidence=None,
                 status="missing" if empty else "extracted", review="pending" if empty else "edited")


def review_field(old: dict | None, new: dict) -> None:
    """Merge one reviewed field with its stored version. OCR evidence is kept only if the value is unchanged."""
    if not is_field(old) or old.get("value") != new.get("value"):
        mark_manual(new)
    elif old.get("source") == "manual":
        new.update(source="manual", confidence=None, evidence=None)
    else:
        new.update(source=old.get("source", "ai"), confidence=old.get("confidence"),
                   evidence=old.get("evidence"), status=old.get("status", "missing"))
        # A reviewer may accept or reject an OCR value; otherwise it keeps its earlier review state.
        if new.get("review") not in {"accepted", "rejected"}:
            new["review"] = old.get("review", "pending")
        if new["review"] == "rejected":
            new["status"] = "missing"


def review_data(old: dict, new: dict) -> dict:
    """Apply staff corrections (new) on top of the stored data (old), field by field."""
    old_fields = dict(all_fields(old))
    for path, field in all_fields(new):
        review_field(old_fields.get(path), field)
    return new


def submit_problems(doc: ClinicalDocument) -> list[str]:
    """What still has to be done before a document can be sent to a doctor for approval."""
    data = doc.data or blank_data(doc.document_type)
    problems = []
    if not doc.patient_id:
        problems.append("Select a registered patient")
    if not doc.author_doctor_id:
        problems.append("Select the responsible doctor")
    if doc.extraction_status == "pending":
        problems.append("Wait for extraction to finish")
    for path, field in all_fields(data):
        if field.get("status") == "uncertain" and field.get("review") == "pending":
            problems.append("Review all uncertain fields")
            break
    kind = doc.document_type
    encounter = data.get("encounter", {})
    if kind == "prescription":
        if not any(field_value(row.get("name")) and (field_value(row.get("dosage")) or field_value(row.get("frequency")))
                   for row in data.get("medications", [])):
            problems.append("Add a medicine with dosage or frequency")
    elif kind == "lab_report":
        has_result = any(field_value(row.get("test_name")) and field_value(row.get("value"))
                         for row in data.get("lab_results", []))
        if not has_result or not field_value(data.get("report_conclusion")):
            problems.append("Add a test result and report conclusion")
    elif kind == "opd_consultation":
        if not normalize_date(str(field_value(encounter.get("visit_date")) or "")):
            problems.append("Add a valid visit date")
    elif kind == "discharge_summary":
        if not normalize_date(str(field_value(encounter.get("admission_date")) or "")):
            problems.append("Add a valid admission date")
    elif kind == "immunization":
        if not any(field_value(row.get("vaccine")) and valid_partial_date(str(field_value(row.get("date")) or ""))
                   for row in data.get("immunizations", [])):
            problems.append("Add a vaccine with valid vaccination date")
    elif kind == "wellness" and not data.get("vitals"):
        problems.append("Add at least one wellness measurement")
    return problems


def patient_warnings(doc: ClinicalDocument, patient: Patient) -> list[str]:
    """Compare what was read about the patient with the registered patient."""
    extracted = (doc.data or {}).get("patient", {})
    warnings = []
    name = field_value(extracted.get("name", {}))
    if name and name_similarity(name, patient.full_name) < 0.85:
        warnings.append("The extracted patient name differs from the registered patient")
    mobile = field_value(extracted.get("mobile", {}))
    if mobile and "".join(re.findall(r"\d", str(mobile)))[-10:] != patient.mobile:
        warnings.append("The extracted mobile number differs from the registered patient")
    gender = str(field_value(extracted.get("gender", {})) or "").casefold()
    if gender in {"male", "m", "female", "f"} and gender[0].upper() != patient.gender:
        warnings.append("The extracted gender differs from the registered patient")
    return warnings


def review_counts(data: dict) -> dict:
    counts = {"with_value": 0, "ai": 0, "manual": 0, "uncertain_pending": 0, "rejected": 0}
    for path, field in all_fields(data):
        if field.get("status") != "missing":
            counts["with_value"] += 1
        if field.get("source") == "ai":
            counts["ai"] += 1
        if field.get("source") == "manual":
            counts["manual"] += 1
        if field.get("status") == "uncertain" and field.get("review") == "pending":
            counts["uncertain_pending"] += 1
        if field.get("review") == "rejected":
            counts["rejected"] += 1
    return counts


def document_view(doc: ClinicalDocument, detail: bool = False) -> dict:
    result = {"id": doc.id, "hospital_id": doc.hospital_id, "patient_id": doc.patient_id,
              "patient_name": doc.patient.full_name if doc.patient else None,
              "author_doctor_id": doc.author_doctor_id, "approved_by_doctor_id": doc.approved_by_doctor_id,
              "document_type": doc.document_type, "file_name": doc.file_name, "content_type": doc.content_type,
              "file_size": doc.file_size, "extraction_status": doc.extraction_status,
              "extraction_error": doc.extraction_error, "ai_model": doc.ai_model, "status": doc.status,
              "status_reason": doc.status_reason, "created_by_id": doc.created_by_id,
              "approved_by_id": doc.approved_by_id, "approved_at": doc.approved_at,
              "created_at": doc.created_at, "updated_at": doc.updated_at}
    if detail:
        result.update(text=doc.text, data=doc.data or blank_data(doc.document_type), ai_output=doc.ai_output)
    return result


def check_link(db: Session, model, item_id: int | None, hospital_id: int, label: str):
    """A linked patient or (active) doctor must belong to the user's hospital."""
    if item_id is None:
        return None
    item = db.get(model, item_id)
    if not item or item.hospital_id != hospital_id or (model is Doctor and not item.is_active):
        raise HTTPException(422, f"Select a registered {label} from this hospital")
    return item


def document_in_status(db: Session, doc_id: int, user: User, allowed: set[str], message: str) -> ClinicalDocument:
    doc = get_or_404(db, ClinicalDocument, doc_id, user.hospital_id)
    if doc.status not in allowed:
        raise HTTPException(409, message)
    return doc


def approving_doctor(db: Session, user: User) -> Doctor:
    if user.role_code != "doctor":
        raise HTTPException(403, "Only a doctor can review clinical documents")
    return current_doctor(db, user)


# ---------- Routes ----------

@router.get("/api/documents")
def list_documents(status: str | None = None, patient_id: int | None = None, document_type: str | None = None,
                   q: str | None = None, paging: tuple = Depends(page_params),
                   user: User = Depends(require("document:read")), db: Session = Depends(get_db)):
    query = select(ClinicalDocument).where(ClinicalDocument.hospital_id == user.hospital_id)
    if status:
        query = query.where(ClinicalDocument.status.in_(status.split(",")))
    if patient_id:
        query = query.where(ClinicalDocument.patient_id == patient_id)
    if document_type:
        query = query.where(ClinicalDocument.document_type == document_type)
    if q:
        query = query.where(ClinicalDocument.file_name.ilike(f"%{q.strip()}%"))
    query = query.order_by(ClinicalDocument.created_at.desc(), ClinicalDocument.id.desc())
    return paginate(db, query, paging, document_view)


@router.post("/api/documents", status_code=201)
def upload_document(background: BackgroundTasks, request: Request, file: UploadFile = File(...),
                    patient_id: int | None = Form(None), document_type: str = Form("other"),
                    user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    # Read one byte more than the limit so an oversized file can be detected without reading all of it.
    content = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    suffix = validate_file(file.filename or "document", content)
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(422, "Choose a valid document type")
    patient = check_link(db, Patient, patient_id, user.hospital_id, "patient")
    # Files are stored under a random name; the original name is only kept for display.
    storage_name = f"{uuid.uuid4().hex}{suffix}"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOAD_DIR / storage_name).write_bytes(content)
    doc = ClinicalDocument(hospital_id=user.hospital_id, patient_id=patient.id if patient else None,
                           document_type=document_type, file_name=Path(file.filename or "document").name[:255],
                           content_type=MIME_TYPES[suffix], file_size=len(content), storage_name=storage_name,
                           extraction_status="pending", created_by_id=user.id, data=blank_data(document_type))
    db.add(doc)
    db.flush()
    audit(db, user, "document.upload", "clinical_document", doc.id, {"extension": suffix, "file_size": len(content)},
          request)
    db.commit()
    db.refresh(doc)
    background.add_task(extract_document, doc.id)
    return document_view(doc)


@router.get("/api/documents/{doc_id}")
def get_document(doc_id: int, request: Request, user: User = Depends(require("document:read")),
                 db: Session = Depends(get_db)):
    doc = get_or_404(db, ClinicalDocument, doc_id, user.hospital_id)
    audit(db, user, "document.view", "clinical_document", doc.id, {}, request)
    db.commit()
    result = document_view(doc, detail=True)
    result["requirements"] = submit_problems(doc)
    result["submission_problems"] = result["requirements"]
    result["review_counts"] = review_counts(result["data"])
    result["fhir_record_id"] = None
    patient = db.get(Patient, doc.patient_id) if doc.patient_id else None
    result["warnings"] = patient_warnings(doc, patient) if patient else []
    result["patient_mismatch"] = bool(result["warnings"])
    return result


@router.get("/api/documents/{doc_id}/file")
def get_document_file(doc_id: int, request: Request, user: User = Depends(require("document:read")),
                      db: Session = Depends(get_db)):
    doc = get_or_404(db, ClinicalDocument, doc_id, user.hospital_id)
    path = stored_file(doc)
    if path is None:
        raise HTTPException(404, "Document file not found")
    audit(db, user, "document.file_view", "clinical_document", doc.id, {}, request)
    db.commit()
    return FileResponse(path, media_type=doc.content_type, filename=doc.file_name, content_disposition_type="inline")


@router.post("/api/documents/{doc_id}/extract", status_code=202)
def retry_extraction(doc_id: int, background: BackgroundTasks, request: Request,
                     user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    doc = document_in_status(db, doc_id, user, EDITABLE, "Only draft or rejected documents can be re-extracted")
    if value_map(doc.data or {}) != value_map(doc.ai_output or blank_data(doc.document_type)):
        raise HTTPException(409, "Save manual corrections before retrying extraction")
    doc.extraction_status = "pending"
    doc.extraction_error = None
    audit(db, user, "document.extract", "clinical_document", doc.id, {}, request)
    db.commit()
    background.add_task(extract_document, doc.id)
    return {"message": "Extraction started", "id": doc.id, "extraction_status": doc.extraction_status}


@router.put("/api/documents/{doc_id}")
def update_document(doc_id: int, data: DocumentUpdate, request: Request, user: User = Depends(require("document:write")),
                    db: Session = Depends(get_db)):
    doc = document_in_status(db, doc_id, user, EDITABLE, "Submitted or approved documents cannot be edited")
    values = data.model_dump(exclude_unset=True)
    if "patient_id" in values:
        check_link(db, Patient, values["patient_id"], user.hospital_id, "patient")
    if "author_doctor_id" in values:
        check_link(db, Doctor, values["author_doctor_id"], user.hospital_id, "doctor")
    if "data" in values:
        reviewed = values["data"]
        try:
            size = len(json.dumps(reviewed, ensure_ascii=False, allow_nan=False))
        except (TypeError, ValueError):
            raise HTTPException(422, "Reviewed data must contain valid JSON values")
        if size > 1_000_000:
            raise HTTPException(413, "Reviewed information is too large")
        if set(reviewed) - set(blank_data()):
            raise HTTPException(422, "Reviewed data contains unsupported fields")
        reviewed["document_type"] = reviewed.get("document_type", values.get("document_type", doc.document_type))
        if reviewed["document_type"] not in DOCUMENT_TYPES:
            raise HTTPException(422, "Choose a valid document type")
        values["data"] = review_data(doc.data or blank_data(doc.document_type), reviewed)
    for key, value in values.items():
        setattr(doc, key, value)
    if doc.status == "rejected":
        doc.status = "draft"
        doc.status_reason = None
    audit(db, user, "document.review", "clinical_document", doc.id, {"updated_fields": list(values)}, request)
    db.commit()
    db.refresh(doc)
    return document_view(doc, detail=True)


@router.post("/api/documents/{doc_id}/submit")
def submit_document(doc_id: int, request: Request, user: User = Depends(require("document:write")),
                    db: Session = Depends(get_db)):
    doc = document_in_status(db, doc_id, user, EDITABLE, "Only draft or rejected documents can be submitted")
    problems = submit_problems(doc)
    if problems:
        raise HTTPException(422, {"message": "The document is not ready for approval", "requirements": problems})
    doc.status = "pending_approval"
    doc.status_reason = None
    audit(db, user, "document.submit", "clinical_document", doc.id, {}, request)
    db.commit()
    return document_view(doc)


@router.post("/api/documents/{doc_id}/approve")
def approve_document(doc_id: int, request: Request, user: User = Depends(require("document:approve")),
                     db: Session = Depends(get_db)):
    # Imported here because fhir_records itself imports this module (for stored_file).
    from app.fhir.records import generate_source_record  # TEMP until stage 5
    doctor = approving_doctor(db, user)
    doc = document_in_status(db, doc_id, user, {"pending_approval"}, "Only submitted documents can be approved")
    mark_approved(doc, user)
    doc.approved_by_doctor_id = doctor.id
    audit(db, user, "document.approve", "clinical_document", doc.id, {}, request)
    # Approval and the FHIR record are saved together: if FHIR generation fails, nothing is approved.
    try:
        record = generate_source_record(db, user, "document", doc.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    result = document_view(doc)
    result["fhir_record_id"] = record.id
    return result


@router.post("/api/documents/{doc_id}/reject")
def reject_document(doc_id: int, data: ReasonInput, request: Request, user: User = Depends(require("document:approve")),
                    db: Session = Depends(get_db)):
    approving_doctor(db, user)
    doc = document_in_status(db, doc_id, user, {"pending_approval"}, "Only submitted documents can be returned")
    doc.status = "rejected"
    doc.status_reason = data.reason
    audit(db, user, "document.reject", "clinical_document", doc.id, {"reason": data.reason}, request)
    db.commit()
    return document_view(doc)


@router.post("/api/documents/{doc_id}/cancel")
def cancel_document(doc_id: int, data: ReasonInput, request: Request, user: User = Depends(require("document:write")),
                    db: Session = Depends(get_db)):
    doc = document_in_status(db, doc_id, user, {"draft", "pending_approval", "rejected"},
                             "Approved documents cannot be cancelled")
    doc.status = "cancelled"
    doc.status_reason = data.reason
    audit(db, user, "document.cancel", "clinical_document", doc.id, {"reason": data.reason}, request)
    db.commit()
    return document_view(doc)
