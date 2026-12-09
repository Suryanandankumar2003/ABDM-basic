import os
import secrets
import sqlite3
import subprocess
import sys
import pytest
from sqlalchemy import select
from app.models import Doctor, Hospital, Patient, Role, User
from app.security import hash_password
from conftest import login

def token(client, username="admin.a"):
    return {"Authorization": f"Bearer {login(client, username)}"}

def add_clinical_users(db):
    doctor_user = db.scalar(select(User).where(User.username == "doctor.a"))
    if not db.scalar(select(Doctor).where(Doctor.user_id == doctor_user.id)):
        db.add(Doctor(hospital_id=doctor_user.hospital_id, user_id=doctor_user.id, full_name=doctor_user.full_name,
                      registration_number="TEST-DOCTOR-1", specialization="General Medicine"))
    if not db.scalar(select(User).where(User.username == "reception.a")):
        role = db.scalar(select(Role).where(Role.code == "receptionist"))
        hospital = db.scalar(select(Hospital).where(Hospital.code == "AAA"))
        db.add(User(hospital_id=hospital.id, role_id=role.id, username="reception.a", full_name="Reception User",
                    password_hash=hash_password("Correct1234")))
    db.commit()

def patient_payload(name="Test Patient", **values):
    data = {"full_name": name, "age": 35, "gender": "M", "mobile": "9876543210"}
    data.update(values)
    return data

def create_patient(client, headers, **values):
    response = client.post("/api/patients", headers=headers, json=patient_payload(**values))
    assert response.status_code == 201, response.text
    return response.json()

def test_patient_registration_validation_duplicate_and_search(client, db_session):
    add_clinical_users(db_session)
    headers = token(client)
    invalid = client.post("/api/patients", headers=headers, json=patient_payload(mobile="123"))
    assert invalid.status_code == 422 and "valid 10-digit" in invalid.text
    first = create_patient(client, headers, name="Same Name", mobile="9876543210",
                           abha_number="91-1234-5678-9012", abha_address="same.name@abdm")
    assert first["patient_code"].startswith("AAA-") and not first["abha_verified"]
    duplicate = patient_payload(name="Same Name", mobile="9876543210", abha_number="91123456789012")
    checked = client.post("/api/patients/duplicate-check", headers=headers, json=duplicate)
    assert checked.status_code == 200 and checked.json()["duplicates"][0]["level"] == "exact"
    rejected = client.post("/api/patients", headers=headers, json=duplicate)
    assert rejected.status_code == 409 and rejected.json()["detail"]["duplicates"]
    likely = client.post("/api/patients/duplicate-check", headers=headers,
                         json=patient_payload(name="Same Name", mobile="9876543210"))
    assert likely.json()["duplicates"][0]["level"] == "likely"
    allowed = client.post("/api/patients", headers=headers,
                          json=patient_payload(name="Same Name", mobile="9876543210", confirm_not_duplicate=True))
    assert allowed.status_code == 201
    unverified = client.get("/api/patients", headers=headers, params={"q": "same.name@abdm"})
    assert unverified.json()["total"] == 0

def test_invalid_abha_pincode_birth_details_and_possible_duplicate(client, db_session):
    add_clinical_users(db_session)
    headers = token(client)
    invalid_values = [
        {"abha_number": "123"}, {"abha_address": "not-an-address"}, {"pincode": "012345"},
        {"date_of_birth": "2035-01-01", "age": None},
    ]
    for values in invalid_values:
        response = client.post("/api/patients", headers=headers,
                               json=patient_payload(name="Validation Test", mobile="9876543216", **values))
        assert response.status_code == 422, response.text
    missing_age = patient_payload(name="Validation Test", mobile="9876543216")
    missing_age.pop("age")
    assert client.post("/api/patients", headers=headers, json=missing_age).status_code == 422
    create_patient(client, headers, name="Aarav Kumar", mobile="9876543217", age=35, gender="M")
    possible = client.post("/api/patients/duplicate-check", headers=headers,
                           json=patient_payload(name="Aarav Kumar", mobile="9876543218", age=35, gender="M"))
    assert possible.status_code == 200 and possible.json()["duplicates"][0]["level"] == "possible"

def test_abha_verification_reset_and_verified_search(client, db_session):
    add_clinical_users(db_session)
    headers = token(client)
    patient = create_patient(client, headers, name="ABHA Test", mobile="9876543211",
                             abha_number="91111111111111", abha_address="abha.test@abdm")
    verified = client.post(f"/api/patients/{patient['id']}/abha/verify", headers=headers,
                           json={"method": "staff_check", "note": "Checked synthetic profile"})
    assert verified.status_code == 200 and verified.json()["abha_verified"]
    found = client.get("/api/patients", headers=headers, params={"q": "abha.test@abdm"})
    assert found.json()["total"] == 1
    changed = client.patch(f"/api/patients/{patient['id']}", headers=headers,
                           json={"abha_address": "new.test@abdm"})
    assert changed.status_code == 200 and not changed.json()["abha_verified"]
    assert changed.json()["abha_verified_at"] is None
    assert client.delete(f"/api/patients/{patient['id']}/abha/verify", headers=headers).status_code == 200

def test_consultation_finalize_prescription_lifecycle_and_history(client, db_session):
    add_clinical_users(db_session)
    admin_headers = token(client)
    patient = create_patient(client, admin_headers, name="Clinical Patient", mobile="9876543212")
    doctor_headers = token(client, "doctor.a")
    consultation = client.post("/api/consultations", headers=doctor_headers, json={"patient_id": patient["id"]})
    assert consultation.status_code == 201, consultation.text
    encounter_id = consultation.json()["id"]
    assert client.post(f"/api/consultations/{encounter_id}/finalize", headers=doctor_headers).status_code == 422
    saved = client.put(f"/api/consultations/{encounter_id}", headers=doctor_headers, json={
        "chief_complaint": "Headache", "history_present_illness": "Two days", "clinical_findings": "Stable",
        "vitals": {"pulse": 72, "temperature": 37},
        "diagnoses": [{"display": "Headache", "code": "R51", "clinical_status": "active"}],
        "treatment_plan": "Rest and review"})
    assert saved.status_code == 200, saved.text
    approved_visit = client.post(f"/api/consultations/{encounter_id}/finalize", headers=doctor_headers)
    assert approved_visit.status_code == 200 and approved_visit.json()["status"] == "approved"
    assert client.put(f"/api/consultations/{encounter_id}", headers=doctor_headers,
                      json={"chief_complaint": "Changed"}).status_code == 409
    prescription = client.post("/api/prescriptions", headers=doctor_headers, json={
        "encounter_id": encounter_id, "notes": "Take with food", "items": [{"medicine_name": "Synthetic medicine",
        "dosage": "500 mg", "route": "oral", "frequency": "BD", "duration_days": 5, "quantity": 10}]})
    assert prescription.status_code == 201, prescription.text
    prescription_id = prescription.json()["id"]
    assert client.post(f"/api/prescriptions/{prescription_id}/submit", headers=doctor_headers).json()["status"] == "pending_approval"
    approved = client.post(f"/api/prescriptions/{prescription_id}/approve", headers=doctor_headers)
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert client.put(f"/api/prescriptions/{prescription_id}", headers=doctor_headers,
                      json={"items": [{"medicine_name": "Changed", "dosage": "1", "route": "oral", "frequency": "OD", "duration_days": 1}]}).status_code == 409
    assert client.post(f"/api/prescriptions/{prescription_id}/approve", headers=doctor_headers).status_code == 409
    history = client.get(f"/api/patients/{patient['id']}/history", headers=doctor_headers)
    assert history.status_code == 200
    assert len(history.json()["consultations"]) == 1 and len(history.json()["prescriptions"]) == 1
    assert history.json()["active_conditions"][0]["code"] == "R51"
    draft_visit = client.post("/api/consultations", headers=doctor_headers, json={"patient_id": patient["id"]}).json()
    draft_prescription = client.post("/api/prescriptions", headers=doctor_headers, json={"encounter_id": draft_visit["id"],
        "items": [{"medicine_name": "Unapproved", "dosage": "1", "route": "oral", "frequency": "OD", "duration_days": 1}]}).json()
    history = client.get(f"/api/patients/{patient['id']}/history", headers=doctor_headers).json()
    assert len(history["consultations"]) == len(history["prescriptions"]) == 1
    assert client.post(f"/api/prescriptions/{draft_prescription['id']}/cancel", headers=doctor_headers,
                       json={"reason": "No longer needed"}).json()["status"] == "cancelled"
    assert client.post(f"/api/prescriptions/{draft_prescription['id']}/approve", headers=doctor_headers).status_code == 409

def test_receptionist_denied_clinical_history_and_hospital_isolation(client, db_session):
    add_clinical_users(db_session)
    admin_headers = token(client)
    patient = create_patient(client, admin_headers, name="Private Patient", mobile="9876543213")
    other_admin_headers = token(client, "admin.b")
    other_patient = create_patient(client, other_admin_headers, name="Other Hospital", mobile="9876543214")
    assert client.get(f"/api/patients/{other_patient['id']}", headers=admin_headers).status_code == 404
    assert client.get(f"/api/patients/{patient['id']}/history", headers=token(client, "reception.a")).status_code == 403
    assert client.get("/api/patients", headers=token(client, "reception.a")).status_code == 200

def test_missing_doctor_profile_is_rejected(client):
    headers = token(client, "doctor.a")
    assert client.post("/api/consultations", headers=headers, json={"patient_id": 1}).status_code == 403

def test_other_doctor_cannot_read_or_edit_another_doctors_draft(client, db_session):
    add_clinical_users(db_session)
    role = db_session.scalar(select(Role).where(Role.code == "doctor"))
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    colleague = User(hospital_id=hospital.id, role_id=role.id, username="doctor.colleague",
                     full_name="Colleague Doctor", password_hash=hash_password("Correct1234"))
    db_session.add(colleague); db_session.flush()
    db_session.add(Doctor(hospital_id=hospital.id, user_id=colleague.id, full_name=colleague.full_name,
                          registration_number="TEST-DOCTOR-2")); db_session.commit()
    admin_headers = token(client)
    patient = create_patient(client, admin_headers, name="Another Doctor Patient", mobile="9876543219")
    owner_headers = token(client, "doctor.a")
    encounter = client.post("/api/consultations", headers=owner_headers, json={"patient_id": patient["id"]}).json()
    colleague_headers = token(client, "doctor.colleague")
    assert client.get(f"/api/consultations/{encounter['id']}", headers=colleague_headers).status_code == 403
    assert client.put(f"/api/consultations/{encounter['id']}", headers=colleague_headers,
                      json={"chief_complaint": "Attempted edit"}).status_code == 403

def test_wrong_prescription_status_is_conflict(client, db_session):
    add_clinical_users(db_session)
    headers = token(client)
    patient = create_patient(client, headers, name="Draft Patient", mobile="9876543215")
    doctor_headers = token(client, "doctor.a")
    encounter = client.post("/api/consultations", headers=doctor_headers, json={"patient_id": patient["id"]}).json()
    response = client.post("/api/prescriptions", headers=doctor_headers, json={"encounter_id": encounter["id"],
        "items": [{"medicine_name": "Tablet", "dosage": "1 tab", "route": "bad", "frequency": "OD", "duration_days": 1}]})
    assert response.status_code == 422
    missing = client.post(f"/api/prescriptions/999/approve", headers=doctor_headers)
    assert missing.status_code == 404

def test_unversioned_phase1_database_is_migrated_without_data_loss():
    backend = os.path.dirname(os.path.dirname(__file__))
    db_path = os.path.abspath(os.path.join(backend, f".phase2-legacy-{secrets.token_hex(4)}.sqlite"))
    env = os.environ.copy()
    env.update(JWT_SECRET="phase-two-legacy-migration-test-secret", ADMIN_PASSWORD="StrongAdminPass2026",
               DATABASE_URL=f"sqlite:///{db_path}", HOSPITAL_CODE="AAA", HOSPITAL_NAME="Legacy Hospital")
    try:
        phase_one = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "44e6a60bc9bf"],
                                   cwd=backend, env=env, capture_output=True, text=True)
        assert phase_one.returncode == 0, phase_one.stderr
        add_data = """from sqlalchemy import select, text; from app.database import SessionLocal; from app.demo import seed_roles; from app.models import Hospital, Role; from app.security import hash_password
with SessionLocal() as db:
 seed_roles(db); h=Hospital(code='AAA',name='Legacy Hospital',city='Old Town'); db.add(h); db.flush(); r=db.scalar(select(Role).where(Role.code=='hospital_admin')); db.execute(text("INSERT INTO users (hospital_id, role_id, username, full_name, password_hash, is_active, token_version, mfa_enabled, created_at) VALUES (:hospital_id, :role_id, :username, :full_name, :password_hash, 1, 0, 0, CURRENT_TIMESTAMP)"), {'hospital_id': h.id, 'role_id': r.id, 'username': 'admin', 'full_name': 'Old Administrator', 'password_hash': hash_password('StrongAdminPass2026')}); db.commit()"""
        seeded = subprocess.run([sys.executable, "-c", add_data], cwd=backend, env=env, capture_output=True, text=True)
        assert seeded.returncode == 0, seeded.stderr
        connection = sqlite3.connect(db_path)
        try:
            connection.execute("DROP TABLE alembic_version")
            connection.commit()
        finally:
            connection.close()
        upgraded = subprocess.run([sys.executable, "init_db.py"], cwd=backend, env=env, capture_output=True, text=True)
        assert upgraded.returncode == 0, upgraded.stderr
        connection = sqlite3.connect(db_path)
        try:
            hospital = connection.execute("select code, city from hospitals where code='AAA'").fetchone()
            username = connection.execute("select username, full_name from users where username='admin'").fetchone()
            tables = {row[0] for row in connection.execute("select name from sqlite_master where type='table'")}
        finally:
            connection.close()
        assert hospital == ("AAA", "Old Town")
        assert username == ("admin", "Old Administrator")
        assert {"patients", "encounters", "conditions", "prescriptions", "prescription_items"} <= tables
    finally:
        if os.path.exists(db_path): os.remove(db_path)
