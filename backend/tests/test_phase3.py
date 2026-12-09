from pathlib import Path
import shutil
import copy
import io
import zipfile

import pytest
from sqlalchemy import select
from PIL import Image

from app import documents
from app import ocr
from app.models import Doctor, User
from conftest import login

@pytest.fixture
def tmp_upload():
    path = Path(__file__).parent / ".phase3_upload_test"
    path.mkdir(exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)

def headers(client, username="admin.a"):
    return {"Authorization": f"Bearer {login(client, username)}"}

def setup_doctor(db):
    user = db.scalar(select(User).where(User.username == "doctor.a"))
    doctor = Doctor(hospital_id=user.hospital_id, user_id=user.id, full_name="Dr. Example",
                    registration_number="DEMO-1", is_active=True)
    db.add(doctor); db.commit(); return doctor

def test_upload_extract_review_submit_approve(client, db_session, tmp_upload, monkeypatch):
    doctor = setup_doctor(db_session)
    monkeypatch.setattr(documents, "UPLOAD_DIR", tmp_upload)
    monkeypatch.setattr(documents, "SessionLocal", lambda: db_session)
    patient = client.post("/api/patients", headers=headers(client), json={
        "full_name": "Synthetic Patient", "age": 30, "gender": "M", "mobile": "9876543210"}).json()
    body = ("SYNTHETIC DEMONSTRATION\nPrescription\nPatient Name: Synthetic Patient\n"
            "Visit Date: 14/05/2026\nRx\nParacetamol 500 mg twice daily for 3 days\n").encode()
    uploaded = client.post("/api/documents", headers=headers(client), data={"patient_id": patient["id"]},
                           files={"file": ("demo.txt", body, "text/plain")})
    assert uploaded.status_code == 201, uploaded.text
    doc_id = uploaded.json()["id"]
    document = client.get(f"/api/documents/{doc_id}", headers=headers(client)).json()
    assert document["extraction_status"] == "completed"
    assert document["document_type"] == "prescription"
    assert document["data"]["patient"]["name"]["value"] == "Synthetic Patient"
    assert document["data"]["medications"][0]["name"]["value"] == "Paracetamol"
    edited = document["data"]
    response = client.put(f"/api/documents/{doc_id}", headers=headers(client), json={
        "patient_id": patient["id"], "author_doctor_id": doctor.id,
        "document_type": "prescription", "data": edited})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["patient"]["name"]["source"] == "ai"
    submitted = client.post(f"/api/documents/{doc_id}/submit", headers=headers(client))
    assert submitted.status_code == 200, submitted.text
    assert client.post(f"/api/documents/{doc_id}/approve", headers=headers(client)).status_code == 403
    returned = client.post(f"/api/documents/{doc_id}/reject", headers=headers(client, "doctor.a"), json={"reason": "Review synthetic details"})
    assert returned.status_code == 200 and returned.json()["status"] == "rejected"
    corrected = client.put(f"/api/documents/{doc_id}", headers=headers(client), json={"document_type": "prescription"})
    assert corrected.status_code == 200 and corrected.json()["status"] == "draft"
    assert client.post(f"/api/documents/{doc_id}/submit", headers=headers(client)).json()["status"] == "pending_approval"
    approved = client.post(f"/api/documents/{doc_id}/approve", headers=headers(client, "doctor.a"))
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert approved.json()["fhir_record_id"]
    fhir_record = client.get(f"/api/fhir/records/{approved.json()['fhir_record_id']}", headers=headers(client, "doctor.a"))
    assert fhir_record.status_code == 200 and fhir_record.json()["validation_status"] == "not_validated"
    assert client.put(f"/api/documents/{doc_id}", headers=headers(client), json={"document_type": "other"}).status_code == 409

@pytest.mark.parametrize("name,content,status", [
    ("file.exe", b"hello", 415), ("broken.pdf", b"not a pdf", 415),
    ("empty.txt", b"", 422), ("broken.docx", b"PK\x03\x04bad", 415),
])
def test_file_validation(name, content, status, tmp_upload, client, monkeypatch):
    monkeypatch.setattr(documents, "UPLOAD_DIR", tmp_upload)
    monkeypatch.setattr(documents, "extract_document", lambda doc_id: None)
    if name.endswith(".docx"):
        # DOCX has a valid ZIP signature but must include a readable Word document.
        import io, zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive: archive.writestr("other.txt", "bad")
        content = buffer.getvalue()
    response = client.post("/api/documents", headers=headers(client), files={"file": (name, content, "application/octet-stream")})
    assert response.status_code == status, response.text

def test_parser_normalizes_dates_fields_vitals_labs_and_classification():
    text = """CBC LAB REPORT
Patient Name: Mira Sample
Age: 32
Gender: Female
Mobile: 9876543210
Visit Date: 14/05/2026
Diagnosis: J06.9 Infection
Pulse: 82 bpm
BP: 120/80
Hemoglobin 13.2 g/dL 12.0-16.0
WBC 7.1 4.0-11.0
Conclusion: Example values
"""
    data = ocr.extract_text_fields(text)
    assert data["document_type"] == "lab_report"
    assert data["patient"]["name"]["value"] == "Mira Sample"
    assert data["encounter"]["visit_date"]["value"] == "2026-05-14"
    assert data["diagnoses"][0]["icd10_code"]["value"] == "J06.9"
    assert data["vitals"][0]["name"]["value"] == "pulse"
    assert data["lab_results"][0]["test_name"]["value"] == "Hemoglobin"
    medicine = ocr.extract_text_fields("Prescription\nRx\nTab Amoxicillin 250 mg 1 tab TDS oral x 5 days")
    assert medicine["medications"][0]["frequency"]["value"].upper() == "TDS"
    assert medicine["medications"][0]["route"]["value"] == "oral"
    assert medicine["medications"][0]["duration"]["value"] == "5 days"
    assert data["patient"]["name"]["confidence"] == .9
    assert data["patient"]["name"]["review"] == "accepted"
    edited = copy.deepcopy(data)
    edited["patient"]["name"]["value"] = "Corrected Synthetic Name"
    corrected = documents.review_data(data, edited)
    assert corrected["patient"]["name"]["source"] == "manual"
    assert corrected["patient"]["name"]["confidence"] is None
    assert corrected["patient"]["name"]["evidence"] is None
    assert ocr.normalize_date("31/02/2026") is None

def test_unverified_ocr_key_and_docx_parser(monkeypatch):
    monkeypatch.setattr(documents.settings, "ocr_space_api_key", None)
    with pytest.raises(ValueError, match="OCR is not configured"):
        ocr.ocr_text(b"%PDF-test", ".pdf")
    with pytest.raises(ValueError, match="malformed"):
        ocr.read_docx(b"PK\x03\x04broken")
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("word/document.xml", '<document xmlns:w="urn:w"><w:p><w:r><w:t>Synthetic text</w:t></w:r></w:p></document>')
    assert "Synthetic text" in ocr.read_docx(content.getvalue())

def test_oversized_image_is_resized():
    image = Image.effect_noise((2000, 2000), 100).convert("RGB")
    original = io.BytesIO(); image.save(original, "PNG")
    resized, suffix = ocr.resize_image(original.getvalue(), ".png")
    assert suffix == "jpg" and len(resized) <= documents.settings.ocr_space_max_kb * 1024

def test_ocr_response_and_api_failure(monkeypatch):
    class Response:
        def __init__(self, data=None, failed=False): self.data, self.failed = data, failed
        def raise_for_status(self):
            if self.failed: raise ocr.httpx.HTTPError("service failed")
        def json(self): return self.data
    monkeypatch.setattr(documents.settings, "ocr_space_api_key", "test-key")
    monkeypatch.setattr(ocr, "resize_image", lambda content, suffix: (content, "jpg"))
    monkeypatch.setattr(ocr.httpx, "post", lambda *args, **kwargs: Response({"ParsedResults": [{"ParsedText": "synthetic OCR"}]}))
    assert ocr.ocr_text(b"%PDF-test", ".pdf") == "synthetic OCR"
    monkeypatch.setattr(ocr.httpx, "post", lambda *args, **kwargs: Response(failed=True))
    with pytest.raises(ValueError, match="could not read"):
        ocr.ocr_text(b"%PDF-test", ".pdf")

def test_upload_size_limit(monkeypatch):
    monkeypatch.setattr(documents.settings, "max_upload_mb", 0)
    with pytest.raises(Exception) as error:
        ocr.validate_file("large.txt", b"x")
    assert getattr(error.value, "status_code", None) == 413

def test_cross_hospital_file_access_denied(client, db_session, tmp_upload, monkeypatch):
    monkeypatch.setattr(documents, "UPLOAD_DIR", tmp_upload)
    monkeypatch.setattr(documents, "extract_document", lambda doc_id: None)
    response = client.post("/api/documents", headers=headers(client), files={"file": ("note.txt", b"Synthetic", "text/plain")})
    assert response.status_code == 201
    doc_id = response.json()["id"]
    denied = client.get(f"/api/documents/{doc_id}/file", headers=headers(client, "admin.b"))
    assert denied.status_code == 404
    assert client.get(f"/api/documents/{doc_id}", headers=headers(client, "network")).status_code == 403

def test_text_under_a_section_heading_is_kept():
    # Regression: a heading followed by plain lines used to crash extraction (UnboundLocalError).
    data = ocr.extract_text_fields("Chief Complaint:\nFever for 3 days\nCough\nConclusion\nNormal study")
    assert data["encounter"]["chief_complaint"]["value"] == "Fever for 3 days\nCough"
    assert data["report_conclusion"]["value"] == "Normal study"

def test_resized_image_is_sent_as_jpeg(monkeypatch):
    # Regression: resized images were sent with an unknown extension, so OCR always failed for them.
    sent = {}
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"ParsedResults": [{"ParsedText": "synthetic OCR"}]}
    def fake_post(*args, **kwargs):
        sent.update(kwargs)
        return Response()
    monkeypatch.setattr(ocr.settings, "ocr_space_api_key", "test-key")
    monkeypatch.setattr(ocr.httpx, "post", fake_post)
    image = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(image, "WEBP")
    assert ocr.ocr_text(image.getvalue(), ".webp") == "synthetic OCR"
    assert sent["files"]["file"][2] == "image/jpeg" and sent["data"]["filetype"] == "JPG"
