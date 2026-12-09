import json
import re
import uuid
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import PROJECT_ROOT, settings
from app.database import SessionLocal, get_db
from app.models import ClinicalDocument, Doctor, Patient, User
from app.schemas import DOCUMENT_TYPES, DocumentUpdate, ReasonInput
from app.security import require
from app.services import audit, current_doctor, get_or_404, mark_approved, name_similarity, page
from app.ocr.processing import (MIME_TYPES, extract_document as extract_to_document,
                          ocr_text, read_docx, resize_image, validate_file)
from app.ocr.parser import (blank_data, extract_text_fields, normalize_date,
                            valid_partial_date, value, value_map)
router = APIRouter(tags=["clinical documents"])
UPLOAD_DIR = (PROJECT_ROOT / settings.upload_dir).resolve()

def extract_document(document_id):
    return extract_to_document(document_id, SessionLocal, UPLOAD_DIR)

def review_data(old, new):
    if isinstance(old, dict) and "value" in old and isinstance(new, dict) and "value" in new:
        if old.get("value") != new.get("value"):
            new.update(source="manual", confidence=None, evidence=None,
                       status="missing" if new.get("value") in (None, "", []) else "extracted",
                       review="edited" if new.get("value") not in (None, "", []) else "pending")
        elif old.get("source") == "manual": new.update(source="manual", confidence=None, evidence=None)
        else:
            new.update(source=old.get("source", "ai"), confidence=old.get("confidence"), evidence=old.get("evidence"),
                       status=old.get("status", "missing"))
            new["review"] = new.get("review") if new.get("review") in {"accepted", "rejected"} else old.get("review", "pending")
            if new["review"] == "rejected": new["status"] = "missing"
        return new
    if isinstance(old, dict) and isinstance(new, dict):
        for key in new:
            if key in old: new[key] = review_data(old[key], new[key])
            else: new[key] = mark_manual(new[key])
    elif isinstance(old, list) and isinstance(new, list):
        for index in range(len(new)):
            new[index] = review_data(old[index], new[index]) if index < len(old) else mark_manual(new[index])
    return new

def mark_manual(data):
    if isinstance(data, dict) and "value" in data:
        data.update(source="manual", confidence=None, evidence=None,
                    status="missing" if data.get("value") in (None, "", []) else "extracted",
                    review="pending" if data.get("value") in (None, "", []) else "edited")
    elif isinstance(data, dict):
        for key in data: data[key] = mark_manual(data[key])
    elif isinstance(data, list):
        return [mark_manual(item) for item in data]
    return data

def document_view(doc, detail=False):
    result = {"id": doc.id, "hospital_id": doc.hospital_id, "patient_id": doc.patient_id,
              "patient_name": doc.patient.full_name if doc.patient else None,
              "author_doctor_id": doc.author_doctor_id, "approved_by_doctor_id": doc.approved_by_doctor_id,
              "document_type": doc.document_type, "file_name": doc.file_name, "content_type": doc.content_type,
              "file_size": doc.file_size, "extraction_status": doc.extraction_status, "extraction_error": doc.extraction_error,
              "ai_model": doc.ai_model, "status": doc.status, "status_reason": doc.status_reason,
              "created_by_id": doc.created_by_id, "approved_by_id": doc.approved_by_id,
              "approved_at": doc.approved_at, "created_at": doc.created_at, "updated_at": doc.updated_at}
    if detail: result.update(text=doc.text, data=doc.data or blank_data(doc.document_type), ai_output=doc.ai_output)
    return result

def document_or_404(db, doc_id, user): return get_or_404(db, ClinicalDocument, doc_id, user.hospital_id)

def valid_link(db, model, item_id, hospital_id, label):
    if item_id is None: return None
    item = db.get(model, item_id)
    if not item or item.hospital_id != hospital_id or (isinstance(item, Doctor) and not item.is_active):
        raise HTTPException(422, f"Select a registered {label} from this hospital")
    return item

def field_values(data):
    for key, item in data.items():
        if isinstance(item, dict) and "value" in item: yield key, item
        elif isinstance(item, dict):
            for subkey, field in field_values(item): yield f"{key}.{subkey}", field
        elif isinstance(item, list):
            for row in item:
                if isinstance(row, dict):
                    for subkey, field in field_values(row): yield f"{key}.{subkey}", field

def submit_problems(doc):
    data = doc.data or blank_data(doc.document_type)
    if not doc.patient_id: problems = ["Select a registered patient"]
    else: problems = []
    if not doc.author_doctor_id: problems.append("Select the responsible doctor")
    if doc.extraction_status == "pending": problems.append("Wait for extraction to finish")
    if any(field.get("status") == "uncertain" and field.get("review") == "pending" for _, field in field_values(data)): problems.append("Review all uncertain fields")
    kind = doc.document_type
    meds = data.get("medications", [])
    if kind == "prescription" and not any(value(row.get("name")) and (value(row.get("dosage")) or value(row.get("frequency"))) for row in meds): problems.append("Add a medicine with dosage or frequency")
    if kind == "lab_report" and (not any(value(row.get("test_name")) and value(row.get("value")) for row in data.get("lab_results", [])) or not value(data.get("report_conclusion"))): problems.append("Add a test result and report conclusion")
    for kind_name, field in (("opd_consultation", "visit_date"), ("discharge_summary", "admission_date")):
        if kind == kind_name and not normalize_date(str(value(data["encounter"].get(field)) or "")): problems.append(f"Add a valid {field.replace('_', ' ')}")
    if kind == "immunization" and not any(value(row.get("vaccine")) and valid_partial_date(str(value(row.get("date")) or "")) for row in data.get("immunizations", [])): problems.append("Add a vaccine with valid vaccination date")
    if kind == "wellness" and not data.get("vitals"): problems.append("Add at least one wellness measurement")
    return problems

@router.get("/api/documents")
def list_documents(status: str | None = None, patient_id: int | None = None, document_type: str | None = None,
                   q: str | None = None, page_number: int = Query(1, alias="page", ge=1), page_size: int = Query(20, ge=1, le=100),
                   user: User = Depends(require("document:read")), db: Session = Depends(get_db)):
    query = select(ClinicalDocument).where(ClinicalDocument.hospital_id == user.hospital_id)
    if status: query = query.where(ClinicalDocument.status.in_(status.split(",")))
    if patient_id: query = query.where(ClinicalDocument.patient_id == patient_id)
    if document_type: query = query.where(ClinicalDocument.document_type == document_type)
    if q: query = query.where(ClinicalDocument.file_name.ilike(f"%{q.strip()}%"))
    result = page(query.order_by(ClinicalDocument.created_at.desc(), ClinicalDocument.id.desc()), db, page_number, page_size)
    result["items"] = [document_view(doc) for doc in result["items"]]
    return result

@router.post("/api/documents", status_code=201)
async def upload_document(background: BackgroundTasks, request: Request, file: UploadFile = File(...), patient_id: int | None = Form(None),
                          document_type: str = Form("other"),
                          user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    suffix = validate_file(file.filename or "document", content)
    if document_type not in DOCUMENT_TYPES: raise HTTPException(422, "Choose a valid document type")
    patient = valid_link(db, Patient, patient_id, user.hospital_id, "patient")
    safe_name = Path(file.filename or "document").name[:255]
    storage_name = f"{uuid.uuid4().hex}{suffix}"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOAD_DIR / storage_name).write_bytes(content)
    doc = ClinicalDocument(hospital_id=user.hospital_id, patient_id=patient.id if patient else None,
                           document_type=document_type, file_name=safe_name, content_type=MIME_TYPES[suffix],
                           file_size=len(content), storage_name=storage_name, extraction_status="pending",
                           created_by_id=user.id, data=blank_data(document_type))
    db.add(doc); db.flush(); audit(db, user, "document.upload", "clinical_document", doc.id,
                                    {"extension": suffix, "file_size": len(content)}, request)
    db.commit(); db.refresh(doc); background.add_task(extract_document, doc.id)
    return document_view(doc)

@router.get("/api/documents/{doc_id}")
def get_document(doc_id: int, request: Request, user: User = Depends(require("document:read")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    audit(db, user, "document.view", "clinical_document", doc.id, {}, request); db.commit()
    result = document_view(doc, True)
    fields = [field for _, field in field_values(result["data"])]
    result["requirements"] = submit_problems(doc)
    result["submission_problems"] = result["requirements"]
    result["review_counts"] = {"with_value": sum(field.get("status") != "missing" for field in fields),
                               "ai": sum(field.get("source") == "ai" for field in fields),
                               "manual": sum(field.get("source") == "manual" for field in fields),
                               "uncertain_pending": sum(field.get("status") == "uncertain" and field.get("review") == "pending" for field in fields),
                               "rejected": sum(field.get("review") == "rejected" for field in fields)}
    result["fhir_record_id"] = None
    patient = db.get(Patient, doc.patient_id) if doc.patient_id else None
    patient_name = value((doc.data or {}).get("patient", {}).get("name", {}))
    result["warnings"] = []
    if patient:
        patient_data = (doc.data or {}).get("patient", {})
        if patient_name and name_similarity(patient_name, patient.full_name) < .85: result["warnings"].append("The extracted patient name differs from the registered patient")
        mobile = value(patient_data.get("mobile", {}))
        if mobile and "".join(re.findall(r"\d", str(mobile)))[-10:] != patient.mobile: result["warnings"].append("The extracted mobile number differs from the registered patient")
        gender = str(value(patient_data.get("gender", {})) or "").casefold()
        if gender in {"male", "m", "female", "f"} and gender[0].upper() != patient.gender: result["warnings"].append("The extracted gender differs from the registered patient")
    result["patient_mismatch"] = bool(result["warnings"])
    return result

@router.get("/api/documents/{doc_id}/file")
def get_document_file(doc_id: int, request: Request, user: User = Depends(require("document:read")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    path = (UPLOAD_DIR / doc.storage_name).resolve()
    if path.parent != UPLOAD_DIR or not path.is_file(): raise HTTPException(404, "Document file not found")
    audit(db, user, "document.file_view", "clinical_document", doc.id, {}, request); db.commit()
    return FileResponse(path, media_type=doc.content_type, filename=doc.file_name, content_disposition_type="inline")

@router.post("/api/documents/{doc_id}/extract", status_code=202)
def retry_extraction(doc_id: int, background: BackgroundTasks, request: Request, user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    if doc.status not in {"draft", "rejected"}: raise HTTPException(409, "Only draft or rejected documents can be re-extracted")
    baseline = doc.ai_output or blank_data(doc.document_type)
    if value_map(doc.data or {}) != value_map(baseline): raise HTTPException(409, "Save manual corrections before retrying extraction")
    doc.extraction_status = "pending"; doc.extraction_error = None
    audit(db, user, "document.extract", "clinical_document", doc.id, {}, request); db.commit()
    background.add_task(extract_document, doc.id)
    return {"message": "Extraction started", "id": doc.id, "extraction_status": doc.extraction_status}

@router.put("/api/documents/{doc_id}")
def update_document(doc_id: int, data: DocumentUpdate, request: Request, user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    if doc.status not in {"draft", "rejected"}: raise HTTPException(409, "Submitted or approved documents cannot be edited")
    values = data.model_dump(exclude_unset=True)
    if "patient_id" in values: valid_link(db, Patient, values["patient_id"], user.hospital_id, "patient")
    if "author_doctor_id" in values: valid_link(db, Doctor, values["author_doctor_id"], user.hospital_id, "doctor")
    if "data" in values:
        try: encoded_data = json.dumps(values["data"], ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError): raise HTTPException(422, "Reviewed data must contain valid JSON values")
        if len(encoded_data) > 1_000_000: raise HTTPException(413, "Reviewed information is too large")
        if set(values["data"]) - set(blank_data()): raise HTTPException(422, "Reviewed data contains unsupported fields")
        data_type = values["data"].get("document_type", values.get("document_type", doc.document_type))
        if data_type not in DOCUMENT_TYPES: raise HTTPException(422, "Choose a valid document type")
        values["data"]["document_type"] = data_type
        values["data"] = review_data(doc.data or blank_data(doc.document_type), values["data"])
    for key, item in values.items(): setattr(doc, key, item)
    if doc.status == "rejected": doc.status = "draft"; doc.status_reason = None
    audit(db, user, "document.review", "clinical_document", doc.id, {"updated_fields": list(values)}, request)
    db.commit(); db.refresh(doc); return document_view(doc, True)

@router.post("/api/documents/{doc_id}/submit")
def submit_document(doc_id: int, request: Request, user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    if doc.status not in {"draft", "rejected"}: raise HTTPException(409, "Only draft or rejected documents can be submitted")
    problems = submit_problems(doc)
    if problems: raise HTTPException(422, {"message": "The document is not ready for approval", "requirements": problems})
    doc.status = "pending_approval"; doc.status_reason = None
    audit(db, user, "document.submit", "clinical_document", doc.id, {}, request); db.commit()
    return document_view(doc)

def approver(user, db):
    if user.role_code != "doctor": raise HTTPException(403, "Only a doctor can review clinical documents")
    return current_doctor(db, user)

@router.post("/api/documents/{doc_id}/approve")
def approve_document(doc_id: int, request: Request, user: User = Depends(require("document:approve")), db: Session = Depends(get_db)):
    doctor = approver(user, db); doc = document_or_404(db, doc_id, user)
    if doc.status != "pending_approval": raise HTTPException(409, "Only submitted documents can be approved")
    mark_approved(doc, user); doc.approved_by_doctor_id = doctor.id
    audit(db, user, "document.approve", "clinical_document", doc.id, {}, request)
    from app.fhir.records import generate_source_record
    try:
        fhir_record = generate_source_record(db, user, "document", doc.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    result = document_view(doc)
    result["fhir_record_id"] = fhir_record.id
    return result

@router.post("/api/documents/{doc_id}/reject")
def reject_document(doc_id: int, data: ReasonInput, request: Request, user: User = Depends(require("document:approve")), db: Session = Depends(get_db)):
    doctor = approver(user, db); doc = document_or_404(db, doc_id, user)
    if doc.status != "pending_approval": raise HTTPException(409, "Only submitted documents can be returned")
    doc.status = "rejected"; doc.status_reason = data.reason
    audit(db, user, "document.reject", "clinical_document", doc.id, {"reason": data.reason}, request); db.commit()
    return document_view(doc)

@router.post("/api/documents/{doc_id}/cancel")
def cancel_document(doc_id: int, data: ReasonInput, request: Request, user: User = Depends(require("document:write")), db: Session = Depends(get_db)):
    doc = document_or_404(db, doc_id, user)
    if doc.status not in {"draft", "pending_approval", "rejected"}: raise HTTPException(409, "Approved documents cannot be cancelled")
    doc.status = "cancelled"; doc.status_reason = data.reason
    audit(db, user, "document.cancel", "clinical_document", doc.id, {"reason": data.reason}, request); db.commit()
    return document_view(doc)
