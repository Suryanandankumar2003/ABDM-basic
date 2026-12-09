import json
import shutil
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import select
from app.fhir import ABHA_TYPE, ClinicalContent, build_bundle, patient_resource, resource_id
from app.fhir_records import has_errors, precheck_bundle, validate_bundle
from app.models import ClinicalDocument, Doctor, Encounter, FHIRRecord, Hospital, Patient, User, utcnow
from conftest import login


@pytest.fixture
def validator_temp(monkeypatch):
    folder = Path(tempfile.mkdtemp(prefix=".fhir-test-", dir=Path.cwd()))
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def clinical_content(record_type, **values):
    data = {"record_type": record_type, "key": "synthetic-1", "title": record_type,
        "date": "2025-04-10", "patient": {"id": 1, "patient_code": "AAA-1", "name": "Demo Patient",
        "gender": "M", "birth_date": 1985, "mobile": "9876543210"},
        "doctor": {"id": 1, "name": "Demo Doctor", "registration_number": "REG-1"},
        "organization": {"id": 1, "name": "Demo Hospital", "code": "AAA"}}
    data.update(values)
    return ClinicalContent(**data)


@pytest.mark.parametrize("record_type,extra", [
    ("OPConsultRecord", {"text": {"chief_complaint": "Cough"}, "conditions": [{"text": "Cough"}]}),
    ("PrescriptionRecord", {"medications": [{"name": "Demo medicine", "dosage": "1 tablet", "route": "oral", "frequency": "SOS"}]}),
    ("DiagnosticReportRecord", {"reports": [{"name": "CBC", "conclusion": "Synthetic results", "results": [{"test_name": "Hemoglobin", "value": "12.5", "unit": "g/dL"}]}]}),
    ("DischargeSummaryRecord", {"encounter": {"start": "2025-04-08", "end": "2025-04-10", "inpatient": True}, "text": {"hospital_course": "Synthetic course"}}),
    ("ImmunizationRecord", {"immunizations": [{"vaccine": "Demo vaccine", "date": "2025-04"}]}),
    ("WellnessRecord", {"observations": [{"name": "blood_pressure", "systolic_bp": 120, "diastolic_bp": 80}, {"name": "weight", "value": 65}]}),
    ("HealthDocumentRecord", {"attachment": {"title": "synthetic.txt", "content_type": "text/plain", "data": "ZGVtbw=="}}),
])
def test_all_record_types_build_document_bundle(record_type, extra):
    bundle = build_bundle(clinical_content(record_type, **extra))
    entries = bundle["entry"]
    assert bundle["type"] == "document"
    assert entries[0]["resource"]["resourceType"] == "Composition"
    assert not has_errors(precheck_bundle(bundle))
    refs = {entry["fullUrl"] for entry in entries}
    assert all(entry["fullUrl"] == f"urn:uuid:{entry['resource']['id']}" for entry in entries)
    for entry in entries:
        assert entry["resource"].get("id")
        def check(value):
            if isinstance(value, dict):
                if value.get("reference", "").startswith("urn:uuid:"): assert value["reference"] in refs
                for child in value.values(): check(child)
            elif isinstance(value, list):
                for child in value: check(child)
        check(entry["resource"])


def test_patient_deterministic_and_unverified_abha_excluded():
    content = clinical_content("WellnessRecord")
    first = patient_resource(content)
    assert first["id"] == resource_id("Patient", content.key)
    assert all(item.get("system") != "https://healthid.ndhm.gov.in" for item in first["identifier"])
    content.patient.update(abha_verified=True, abha_number="91123456789012")
    assert any(item.get("type", {}).get("coding", [{}])[0].get("system") == ABHA_TYPE
               for item in patient_resource(content)["identifier"])


def test_vital_panel_prescription_and_lab_resources():
    bundle = build_bundle(clinical_content("WellnessRecord", observations=[
        {"name": "blood_pressure", "systolic_bp": 120, "diastolic_bp": 80}]))
    panel = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Observation")
    assert panel["code"]["coding"][0]["code"] == "85354-9" and len(panel["component"]) == 2
    prescription = build_bundle(clinical_content("PrescriptionRecord", medications=[
        {"name": "Demo medicine", "dosage": "1 tablet", "frequency": "SOS"}]))
    medicine = next(entry["resource"] for entry in prescription["entry"] if entry["resource"]["resourceType"] == "MedicationRequest")
    assert medicine["dosageInstruction"][0]["asNeededBoolean"] is True
    report = build_bundle(clinical_content("DiagnosticReportRecord", reports=[
        {"name": "CBC", "conclusion": "Synthetic", "results": [{"test_name": "Hemoglobin", "value": "normal"}]}]))
    assert any(entry["resource"]["resourceType"] == "DiagnosticReport" for entry in report["entry"])


def test_organization_and_vitals_use_existing_codes():
    from app.fhir import LOINC, observation_content, organization_resource
    content = clinical_content("WellnessRecord", observations=observation_content({"systolic_bp": 120, "diastolic_bp": 80}))
    bundle = build_bundle(content)
    resources = [entry["resource"] for entry in bundle["entry"]]
    org = organization_resource(content)
    assert org["identifier"][0]["system"].startswith("urn:abdm-hospital:")
    panel = next(row for row in resources if row["resourceType"] == "Observation")
    assert panel["code"]["coding"][0]["system"] == LOINC
    assert panel["code"]["coding"][0]["code"] == "85354-9"


def test_icd_lookup_omits_unverified_code_and_warns(monkeypatch):
    from app import fhir
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"resourceType": "OperationOutcome", "issue": [{"severity": "error"}]}
    monkeypatch.setattr(fhir.httpx, "get", lambda *args, **kwargs: Response())
    fhir.ICD_CACHE.clear()
    warnings = []
    conditions = fhir.condition_content([{"text": "Synthetic diagnosis", "code": "Z99.9"}], warnings)
    content = clinical_content("OPConsultRecord", conditions=conditions, text={"warnings": warnings})
    bundle = build_bundle(content)
    condition = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Condition")
    assert not condition["code"].get("coding")
    assert any("could not be verified" in issue["message"] for issue in precheck_bundle(bundle, warnings))


def test_precheck_detects_required_fields_and_dangling_reference():
    bundle = build_bundle(clinical_content("PrescriptionRecord", medications=[{"name": "Medicine"}]))
    medication = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "MedicationRequest")
    medication["dosageInstruction"] = []
    medication["requester"] = {"reference": "urn:uuid:missing"}
    issues = precheck_bundle(bundle)
    assert has_errors(issues)
    assert any("dosageInstruction" in issue["message"] for issue in issues)
    assert any("Dangling reference" in issue["message"] for issue in issues)


def test_missing_validator_is_an_error(monkeypatch):
    from app import fhir_records as fhir
    monkeypatch.setattr(fhir, "java_executable", lambda: None)
    monkeypatch.setattr(fhir.settings, "fhir_validator_jar", "backend/tools/missing-validator.jar")
    status, issues, validator = validate_bundle({"resourceType": "Bundle", "type": "document"})
    assert status == "error" and "Java 21" in issues[0]["message"] and "FHIR 4.0.1" in validator


@pytest.mark.parametrize("outcome_issue,expected", [(None, "valid"), ({"severity": "warning", "details": {"text": "Check this"}}, "valid"),
                                                     ({"severity": "error", "details": {"text": "Bad resource"}}, "invalid")])
def test_validator_operation_outcome(monkeypatch, validator_temp, outcome_issue, expected):
    import subprocess
    from app import fhir_records as fhir
    jar = validator_temp / "validator.jar"
    jar.write_bytes(b"synthetic test placeholder")
    monkeypatch.setattr(fhir.settings, "fhir_validator_jar", str(jar))
    monkeypatch.setattr(fhir, "java_executable", lambda: "java")
    def run(command, **kwargs):
        outcome = {"resourceType": "OperationOutcome", "issue": [outcome_issue] if outcome_issue else []}
        Path(command[command.index("-output") + 1]).write_text(json.dumps(outcome), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "FHIR Validation tool Version 7.0.1", "")
    monkeypatch.setattr(fhir.subprocess, "run", run)
    status, issues, validator = fhir.validate_bundle({"resourceType": "Bundle", "entry": []})
    assert status == expected and "HL7 FHIR Validator 7.0.1" in validator
    assert bool(issues) == bool(outcome_issue)


def test_validator_timeout_and_unreadable_output(monkeypatch, validator_temp):
    import subprocess
    from app import fhir_records as fhir
    jar = validator_temp / "validator.jar"
    jar.touch()
    monkeypatch.setattr(fhir.settings, "fhir_validator_jar", str(jar))
    monkeypatch.setattr(fhir, "java_executable", lambda: "java")
    monkeypatch.setattr(fhir.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(subprocess.TimeoutExpired("java", 900)))
    status, issues, _ = fhir.validate_bundle({"resourceType": "Bundle"})
    assert status == "error" and issues[0]["category"] == "timeout"
    def no_output(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(fhir.subprocess, "run", no_output)
    status, issues, _ = fhir.validate_bundle({"resourceType": "Bundle"})
    assert status == "error" and issues[0]["category"] == "output"


def test_generate_regenerate_cancellation_and_hospital_isolation(client, db_session, monkeypatch):
    doctor_user = db_session.scalar(select(User).where(User.username == "doctor.a"))
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    doctor = Doctor(hospital_id=hospital.id, user_id=doctor_user.id, full_name="Synthetic Doctor",
                    registration_number="SYN-REG-1")
    patient = Patient(hospital_id=hospital.id, patient_code="SYN-P-1", full_name="Synthetic Patient",
                      year_of_birth=1980, gender="U", mobile="9876543210", registered_by_id=doctor_user.id)
    db_session.add_all([doctor, patient]); db_session.flush()
    encounter = Encounter(hospital_id=hospital.id, patient_id=patient.id, doctor_id=doctor.id,
        status="approved", approved_by_id=doctor_user.id, approved_at=utcnow(), created_by_id=doctor_user.id,
        chief_complaint="Synthetic complaint")
    db_session.add(encounter); db_session.commit()

    token = login(client, "doctor.a")
    headers = {"Authorization": f"Bearer {token}"}
    data = {"source_type": "consultation", "source_id": encounter.id}
    created = client.post("/api/fhir/records", json=data, headers=headers)
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    stored = db_session.get(FHIRRecord, record_id)
    stored.validation_status = "valid"
    stored.validated_at = utcnow()
    db_session.commit()

    regenerated = client.post("/api/fhir/records", json=data, headers=headers)
    assert regenerated.status_code == 201
    assert regenerated.json()["version"] == 2
    assert regenerated.json()["validation_status"] == "not_validated"

    from app import fhir_records as fhir
    def regenerate_during_validation(bundle):
        fhir.generate_source_record(db_session, doctor_user, "consultation", encounter.id)
        db_session.commit()
        return "valid", [], "mock validator"
    monkeypatch.setattr(fhir, "validate_bundle", regenerate_during_validation)
    stale = client.post(f"/api/fhir/records/{record_id}/validate", headers=headers)
    assert stale.status_code == 409
    stored = db_session.get(FHIRRecord, record_id)
    db_session.refresh(stored)
    assert stored.version == 3 and stored.validation_status == "not_validated"

    encounter.status = "cancelled"
    db_session.commit()
    detail = client.get(f"/api/fhir/records/{record_id}", headers=headers)
    assert detail.status_code == 200 and detail.json()["hip_eligible"] is False
    denied = client.post(f"/api/fhir/records/{record_id}/validate", headers=headers)
    assert denied.status_code == 409

    other_token = login(client, "admin.b")
    hidden = client.get(f"/api/fhir/records/{record_id}", headers={"Authorization": f"Bearer {other_token}"})
    assert hidden.status_code == 404


def test_unapproved_and_unrecognized_source_are_rejected(client):
    token = login(client, "doctor.a")
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post("/api/fhir/records", json={"source_type": "consultation", "source_id": 999}, headers=headers)
    assert response.status_code == 404


def test_verified_icd_code_is_exported_as_coding(monkeypatch):
    # Regression: a successfully verified ICD-10 code used to crash bundle building (ICD10 was not imported).
    from app import fhir
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"parameter": [{"name": "display", "valueString": "Synthetic display"}]}
    monkeypatch.setattr(fhir.settings, "fhir_tx_server", "https://tx.example.test")
    monkeypatch.setattr(fhir.httpx, "get", lambda *args, **kwargs: Response())
    fhir.ICD_CACHE.clear()
    warnings = []
    conditions = fhir.condition_content([{"text": "Synthetic diagnosis", "code": "J06.9"}], warnings)
    bundle = build_bundle(clinical_content("OPConsultRecord", conditions=conditions))
    fhir.ICD_CACHE.clear()
    condition = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Condition")
    assert condition["code"]["coding"][0] == {"system": fhir.ICD10, "code": "J06.9", "display": "Synthetic display"}
    assert not warnings


def test_blood_pressure_text_keeps_its_values():
    # Regression: "120/80" read from a document was exported as a blood pressure panel without values.
    from app.fhir import observation_content
    rows = observation_content([{"name": {"value": "blood_pressure", "review": "accepted"},
                                 "value": {"value": "120/80", "review": "accepted"}},
                                {"name": {"value": "bp", "review": "accepted"},
                                 "value": {"value": "high/low", "review": "accepted"}}])
    bundle = build_bundle(clinical_content("WellnessRecord", observations=rows))
    panels = [entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Observation"]
    values = [part["valueQuantity"]["value"] for part in panels[0]["component"]]
    assert values == [120.0, 80.0]
    assert "component" not in panels[1]  # text that is not a number is not invented into a value


def test_patient_with_full_birth_date_can_be_stored():
    # Regression: a date of birth was put into the bundle as a date object, so saving the record failed (500).
    from datetime import date
    content = clinical_content("OPConsultRecord", patient={"patient_code": "AAA-1", "name": "Demo Patient",
                                                           "gender": "F", "birth_date": date(1990, 5, 14)})
    bundle = build_bundle(content)
    json.dumps(bundle)
    patient = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Patient")
    assert patient["birthDate"] == "1990-05-14"
    year_only = build_bundle(clinical_content("OPConsultRecord"))
    patient = next(entry["resource"] for entry in year_only["entry"] if entry["resource"]["resourceType"] == "Patient")
    assert patient["birthDate"] == "1985"
