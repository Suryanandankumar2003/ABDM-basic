import argparse
import re
from datetime import date, datetime, timedelta
from getpass import getpass
from fastapi import HTTPException
from sqlalchemy import select
from app.database import SessionLocal
from app.demo import seed_roles
from app.models import AuditLog, RetrievedRecord, Role, User
from app.security import hash_password, needs_reseal, revoke_tokens, seal, unseal, validate_password
from app.services import audit

DEMO_PASSWORD = "Demo@1234"  # password of the synthetic demo staff accounts (app/demo.py)


def hims_username(hospital_code: str) -> str:
    """The demo health-information staff account of a hospital."""
    return "hims" if hospital_code == "CGH" else f"{hospital_code.lower()}.hims"


def api_call(client, method: str, path: str, token: str, data: dict | None = None) -> dict:
    response = client.request(method, path, headers={"Authorization": f"Bearer {token}"}, json=data)
    if response.status_code >= 400:
        raise SystemExit(f"{method} {path}: {response.status_code}: {response.text[:300]}")
    return response.json()


def check_password(password: str) -> None:
    """Apply the API's password rules; exit with the message instead of a traceback."""
    try:
        validate_password(password)
    except HTTPException as error:
        raise SystemExit(error.detail)


def api_login(client, username: str) -> str:
    response = client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})
    if response.status_code != 200:
        raise SystemExit(f"Demo account {username} could not sign in")
    return response.json()["access_token"]


def seed_shared_records() -> None:
    """Create, validate and link synthetic records at the demo hospitals, through the real API."""
    from fastapi.testclient import TestClient
    from app.config import PROJECT_ROOT
    from app.demo import DEMO_PATIENTS
    from app.fhir_records import java_executable
    from app.main import app
    from app.models import Doctor, Encounter, FHIRRecord, Hospital, Patient, Prescription
    if not java_executable() or not (PROJECT_ROOT / "backend/tools/validator_cli.jar").is_file():
        raise SystemExit("Install Java 21 and the HL7 validator with setup_validator.ps1 before seeding shared records")
    examples = [("GVH", "gvh.shetty", "surya@abdm", True),
                ("GVH", "gvh.shetty", "surya@abdm", False),
                ("RMC", "rmc.malhotra", "surya@abdm", True),
                ("GVH", "gvh.shetty", "ramesh.kumar@abdm", True),
                ("CGH", "dr.mehta", "ramesh.kumar@abdm", True),
                ("RMC", "rmc.malhotra", "sita.devi@abdm", True)]
    call = api_call
    with TestClient(app) as client, SessionLocal() as db:
        for hospital_code, username, address, with_prescription in examples:
            hospital = db.scalar(select(Hospital).where(Hospital.code == hospital_code))
            if not hospital:
                raise SystemExit("Run python init_db.py --demo before seeding shared records")
            patient = db.scalar(select(Patient).where(Patient.hospital_id == hospital.id,
                Patient.abha_address == address))
            doctor = db.scalar(select(Doctor).join(User).where(User.username == username))
            if not patient or not doctor:
                raise SystemExit("Run python init_db.py --demo before seeding shared records")
            token = api_login(client, username)
            marker = "Synthetic ABDM exchange consultation" + ("" if with_prescription else " follow-up")
            visit = db.scalar(select(Encounter).where(Encounter.patient_id == patient.id,
                Encounter.doctor_id == doctor.id, Encounter.chief_complaint == marker))
            if not visit:
                visit_id = api_call(client, "POST", "/api/consultations", token,
                    {"patient_id": patient.id})["id"]
                api_call(client, "PUT", f"/api/consultations/{visit_id}", token,
                    {"chief_complaint": marker, "clinical_findings": "Synthetic clinical review",
                     "treatment_plan": "Synthetic follow-up plan"})
                api_call(client, "POST", f"/api/consultations/{visit_id}/finalize", token)
                db.expire_all()
                visit = db.get(Encounter, visit_id)
            sources = [("consultation", visit.id)]
            if with_prescription:
                prescription = db.scalar(select(Prescription).where(Prescription.encounter_id == visit.id))
                if not prescription:
                    prescription_id = api_call(client, "POST", "/api/prescriptions", token,
                        {"encounter_id": visit.id, "items": [{"medicine_name": "Synthetic medicine",
                        "dosage": "1 tablet", "route": "oral", "frequency": "OD", "duration_days": 5,
                        "quantity": 5}]})["id"]
                    api_call(client, "POST", f"/api/prescriptions/{prescription_id}/submit", token)
                    api_call(client, "POST", f"/api/prescriptions/{prescription_id}/approve", token)
                    db.expire_all()
                    prescription = db.get(Prescription, prescription_id)
                sources.append(("prescription", prescription.id))
            for source_type, source_id in sources:
                existing = db.scalar(select(FHIRRecord).where(FHIRRecord.source_type == source_type,
                    FHIRRecord.source_id == source_id))
                if existing and existing.validation_status == "valid":
                    continue
                if existing:
                    record = {"id": existing.id}
                else:
                    record = api_call(client, "POST", "/api/fhir/records", token,
                                  {"source_type": source_type, "source_id": source_id})
                checked = api_call(client, "POST", f"/api/fhir/records/{record['id']}/validate", token)
                if checked["validation_status"] != "valid":
                    raise SystemExit(f"FHIR validation did not pass for {hospital_code}: {checked['validation_status']}")
            db.expire_all()
            hip_token = api_login(client, hims_username(hospital_code))
            link = api_call(client, "POST", f"/api/hip/patients/{patient.id}/link-token", hip_token)
            if link["status"] != "verified":
                raise SystemExit(f"ABHA link failed for {address} at {hospital_code}")
            view = api_call(client, "GET", f"/api/hip/patients/{patient.id}", hip_token)
            ids = [row["id"] for row in view["care_contexts"] if row["link_status"] == "not_linked"]
            if ids:
                api_call(client, "POST", f"/api/hip/patients/{patient.id}/care-contexts/link", hip_token,
                     {"care_context_ids": ids})
            print(f"Linked validated synthetic consultation for {address} at {hospital_code}")
        for name, gender, birth, mobile, address, number, codes in DEMO_PATIENTS:
            for code in codes:
                hospital = db.scalar(select(Hospital).where(Hospital.code == code))
                patient = db.scalar(select(Patient).where(Patient.hospital_id == hospital.id,
                    Patient.abha_address == address))
                if not patient:
                    continue
                hip_token = api_login(client, hims_username(code))
                result = api_call(client, "POST", f"/api/hip/patients/{patient.id}/link-token", hip_token)
                if result["status"] != "verified":
                    raise SystemExit(f"ABHA link failed for {address} at {code}")
        print("Verified all synthetic demo patient ABHA links")

def seed_more_patients() -> None:
    """Create a 100-patient synthetic cohort with validated, linked FHIR records."""
    from app.abdm import link_contexts, link_token, sync_contexts
    from app.schemas import LinkInput
    from app.config import PROJECT_ROOT, settings
    from app.fhir_records import generate_source_record, has_errors, java_executable, validate_bundle
    from app.models import CareContext, Doctor, Encounter, FHIRRecord, HIPPatientLink, Hospital, Patient, utcnow
    if not java_executable() or not (PROJECT_ROOT / "backend/tools/validator_cli.jar").is_file():
        raise SystemExit("Install Java 21 and the HL7 validator with setup_validator.ps1 before seeding more patients")
    if not settings.portal_password:
        raise SystemExit("Configure PORTAL_PASSWORD before seeding patient portal accounts")
    with SessionLocal() as db:
        role = db.scalar(select(Role).where(Role.code == "patient"))
        for number in range(1, 101):
            name = f"Synthetic Patient {number:03d}"
            address = f"seed{number:03d}@abdm"
            abha_number = f"92{number:012d}"
            hospitals = ["CGH"] if number <= 75 else ["GVH", "RMC"]
            visits = 1 if number <= 75 else 8
            if not db.scalar(select(User.id).where(User.username == address)):
                db.add(User(hospital_id=None, role_id=role.id, username=address,
                    full_name=name, password_hash=hash_password(settings.portal_password)))
            for code in hospitals:
                hospital = db.scalar(select(Hospital).where(Hospital.code == code))
                if not hospital:
                    raise SystemExit("Run python init_db.py --demo before seeding more patients")
                doctor = db.scalar(select(Doctor).where(Doctor.hospital_id == hospital.id,
                    Doctor.is_active.is_(True)).order_by(Doctor.id))
                staff = db.scalar(select(User).where(User.username == hims_username(code)))
                if not hospital or not doctor or not staff:
                    raise SystemExit("Run python init_db.py --demo before seeding more patients")
                patient = db.scalar(select(Patient).where(Patient.hospital_id == hospital.id,
                    Patient.abha_address == address))
                if not patient:
                    patient = Patient(hospital_id=hospital.id, patient_code="pending", full_name=name,
                        date_of_birth=date(1980 + number % 30, 1, 1), year_of_birth=1980 + number % 30,
                        gender="M" if number % 2 else "F", mobile=f"98{number:08d}",
                        abha_address=address, abha_number=abha_number, abha_verified=True,
                        abha_verification_method="simulation_seed", registered_by_id=staff.id)
                    db.add(patient)
                    db.flush()
                    patient.patient_code = f"{code}-{patient.id:06d}"
                    db.commit()
                for visit_number in range(visits):
                    if len(hospitals) == 2 and visit_number % 2 != hospitals.index(code):
                        continue  # visits alternate between the two hospitals
                    marker = f"Synthetic cohort visit {visit_number + 1}"
                    encounter = db.scalar(select(Encounter).where(Encounter.patient_id == patient.id,
                        Encounter.chief_complaint == marker))
                    if not encounter:
                        encounter = Encounter(hospital_id=hospital.id, patient_id=patient.id,
                            doctor_id=doctor.id, created_by_id=doctor.user_id, approved_by_id=doctor.user_id,
                            approved_at=utcnow(), status="approved", chief_complaint=marker,
                            visit_at=datetime(2024, 1, 1) + timedelta(days=visit_number * 75),
                            clinical_findings="Synthetic review", treatment_plan="Synthetic follow-up")
                        db.add(encounter)
                        db.flush()
                        audit(db, doctor.user, "consultation.seed_approved", "encounter", encounter.id,
                              {"visit_number": visit_number + 1})
                        db.commit()
                    record = db.scalar(select(FHIRRecord).where(FHIRRecord.source_type == "consultation",
                        FHIRRecord.source_id == encounter.id))
                    if not record:
                        record = generate_source_record(db, doctor.user, "consultation", encounter.id)
                    if record.validation_status != "valid":
                        if has_errors(record.prechecks):
                            status, issues, validator = "invalid", record.prechecks, "Local prechecks"
                        else:
                            status, issues, validator = validate_bundle(record.bundle)
                            issues = record.prechecks + issues
                        record.validation_status = status
                        record.validation_issues = issues
                        record.validator = validator
                        record.validated_at = utcnow() if status == "valid" else None
                        audit(db, doctor.user, "fhir.validate", "fhir_record", record.id,
                              {"status": status, "issue_count": len(issues)})
                        db.commit()
                        if status != "valid":
                            raise SystemExit(f"FHIR validation did not pass for {address} at {code}: {status}")
                if not db.scalar(select(HIPPatientLink.id).where(HIPPatientLink.patient_id == patient.id)):
                    result = link_token(patient.id, None, staff, db)
                    if result["status"] != "verified":
                        raise SystemExit(f"ABHA link failed for {address}")
                sync_contexts(db, hospital.id, patient.id)
                unlinked = db.scalars(select(CareContext.id).where(CareContext.patient_id == patient.id,
                    CareContext.link_status == "not_linked")).all()
                if unlinked:
                    link_contexts(patient.id, LinkInput(care_context_ids=unlinked), None, staff, db)
                db.commit()
            print(f"Validated and linked synthetic patient {number}/100")

FHIR_TYPES = {
    "OPConsultRecord": {"conditions": [{"text": "Synthetic cough"}], "text": {"chief_complaint": "Synthetic cough"}},
    "PrescriptionRecord": {"medications": [{"name": "Synthetic medicine", "dosage": "1 tablet", "frequency": "SOS"}]},
    "DiagnosticReportRecord": {"reports": [{"name": "Synthetic lab report", "conclusion": "Synthetic result", "results": [{"test_name": "Hemoglobin", "value": "12.5", "unit": "g/dL"}]}]},
    "DischargeSummaryRecord": {"encounter": {"start": "2025-01-01", "end": "2025-01-02", "inpatient": True}, "text": {"hospital_course": "Synthetic course"}},
    "ImmunizationRecord": {"immunizations": [{"vaccine": "Synthetic vaccine", "date": "2025-01"}]},
    "WellnessRecord": {"observations": [{"name": "blood_pressure", "systolic_bp": 120, "diastolic_bp": 80}]},
    "HealthDocumentRecord": {"attachment": {"content_type": "text/plain", "data": "ZGVtbw==", "title": "synthetic.txt"}},
}

def fhir_conformance() -> None:
    """Build and validate one synthetic Bundle of every ABDM record type."""
    from app.fhir import ClinicalContent, build_bundle
    from app.fhir_records import has_errors, precheck_bundle, validate_bundle
    failed = False
    for record_type, extra in FHIR_TYPES.items():
        content = ClinicalContent(record_type=record_type, key=f"synthetic-{record_type}", title=record_type,
            date="2025-01-02", patient={"patient_code": "SYN-1", "name": "Synthetic Patient", "gender": "U"},
            doctor={"name": "Synthetic Doctor", "registration_number": "SYN-REG-1"},
            organization={"name": "Synthetic Hospital", "code": "SYN"}, **extra)
        bundle = build_bundle(content)
        local = precheck_bundle(bundle, content.text.get("warnings", []))
        status, issues, validator = validate_bundle(bundle)
        errors = 0
        warnings = 0
        for issue in local + issues:
            if issue.get("severity") in {"error", "fatal"}:
                errors += 1
            elif issue.get("severity") == "warning":
                warnings += 1
        print(f"{record_type}: {status}; errors={errors}; warnings={warnings}; {validator}")
        for issue in local + issues:
            if issue.get("severity") in {"error", "fatal", "warning"}:
                print(f"  {issue['severity']}: {issue['location']}: {issue['message']}")
        failed = failed or status != "valid" or has_errors(local)
    if failed:
        raise SystemExit("FHIR conformance is incomplete; see the validator setup instructions.")

def create_network_admin(username: str = "superadmin") -> None:
    username = username.lower()
    if not re.fullmatch(r"[a-zA-Z0-9._-]{3,50}", username):
        raise SystemExit("Username must be 3-50 letters, numbers, dots, underscores or hyphens")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.username == username)):
            raise SystemExit("That username is already in use")
        name = input("Network administrator name: ").strip()
        if not name or len(name) > 200:
            raise SystemExit("Enter a name of 1-200 characters")
        password = getpass("New password: ")
        if password != getpass("Repeat password: "):
            raise SystemExit("The passwords did not match")
        check_password(password)
        role = db.scalar(select(Role).where(Role.code == "network_admin"))
        if not role:
            seed_roles(db)
            role = db.scalar(select(Role).where(Role.code == "network_admin"))
        user = User(hospital_id=None, role_id=role.id, username=username, password_hash=hash_password(password),
                    full_name=name)
        db.add(user)
        db.flush()
        audit(db, user, "network.admin_create", "user", user.id, {"role": "network_admin"})
        db.commit()
    print(f"Network administrator {username} created")

def reset_password(username: str) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.lower()))
        if not user:
            raise SystemExit("Account not found")
        password = getpass("New password: ")
        if password != getpass("Repeat password: "):
            raise SystemExit("The passwords did not match")
        check_password(password)
        user.password_hash = hash_password(password)
        revoke_tokens(db, user)
        audit(db, user, "auth.password_reset", "user", user.id, {"fields": ["password"]})
        db.commit()
    print(f"Password reset for {username.lower()}")

def reseal_records() -> None:
    count = 0
    with SessionLocal() as db:
        for record in db.scalars(select(RetrievedRecord)):
            if needs_reseal(record.content):
                record.content = seal(unseal(record.content))
                audit(db, None, "security.value_resealed", "retrieved_record", record.id,
                      {"count": 1}, hospital_id=record.hospital_id)
                count += 1
        db.commit()
    print(f"Re-sealed {count} received record(s)")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage local hospital accounts and stored secrets")
    commands = parser.add_subparsers(dest="command", required=True)
    network_admin = commands.add_parser("create-network-admin")
    network_admin.add_argument("--username", default="superadmin")
    reset = commands.add_parser("reset-password")
    reset.add_argument("username")
    commands.add_parser("reseal-records")
    commands.add_parser("fhir-conformance", help="validate seven synthetic ABDM document Bundles")
    commands.add_parser("seed-shared-records", help="create, validate and link synthetic records at demo hospitals")
    commands.add_parser("seed-more-patients", help="create and validate a 100-patient synthetic cohort")
    args = parser.parse_args()
    if args.command == "create-network-admin":
        create_network_admin(args.username)
    elif args.command == "reset-password":
        reset_password(args.username)
    elif args.command == "reseal-records":
        reseal_records()
    elif args.command == "fhir-conformance":
        fhir_conformance()
    elif args.command == "seed-shared-records":
        seed_shared_records()
    elif args.command == "seed-more-patients":
        seed_more_patients()
