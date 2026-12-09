import base64
import json
from datetime import datetime, timedelta

import pytest
from cryptography.exceptions import InvalidTag
from fastapi import HTTPException
from sqlalchemy import select

from app.abdm import consent_notify, decrypt, encrypt, new_keys, share
from app.hiu import accept_artefact, external_demo
from app.fhir import ClinicalContent, build_bundle
from app.models import ABHAProfileRequest, CareContext, Doctor, Encounter, FHIRRecord, HIPConsent, Hospital, HIUConsentRequest, Patient, RetrievedRecord, Role, User, utcnow
from app.security import hash_password
from conftest import login


def test_exchange_round_trip_and_tamper():
    hip_private, hip_public, hip_nonce = new_keys()
    hiu_private, hiu_public, hiu_nonce = new_keys()
    cipher = encrypt(b"synthetic record", hip_private, hiu_public, hip_nonce, hiu_nonce)
    assert decrypt(cipher, hiu_private, hip_public, hiu_nonce, hip_nonce) == b"synthetic record"
    changed = bytearray(base64.b64decode(cipher))
    changed[0] ^= 1
    with pytest.raises(InvalidTag):
        decrypt(base64.b64encode(changed).decode(), hiu_private, hip_public, hiu_nonce, hip_nonce)


def test_patient_grants_cross_hospital_exchange_then_revokes(client, db_session):
    first = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    second = db_session.scalar(select(Hospital).where(Hospital.code == "BBB"))
    requester = db_session.scalar(select(User).where(User.username == "doctor.a"))
    provider = db_session.scalar(select(User).where(User.username == "admin.b"))
    role = db_session.scalar(select(Role).where(Role.code == "patient"))
    portal = User(hospital_id=None, role_id=role.id, username="surya@abdm",
        full_name="Surya Prakash", password_hash=hash_password("SyntheticPortal123"))
    db_session.add(portal)
    requester_doctor = Doctor(hospital_id=first.id, user_id=requester.id,
        full_name="Synthetic Doctor A", registration_number="A-REG")
    provider_doctor = Doctor(hospital_id=second.id, full_name="Synthetic Doctor B",
        registration_number="B-REG")
    db_session.add_all([requester_doctor, provider_doctor])
    db_session.flush()
    local = Patient(hospital_id=first.id, patient_code="AAA-S1", full_name="Surya Prakash",
        date_of_birth=datetime(1990, 5, 14).date(), year_of_birth=1990, gender="M",
        mobile="9999000001", abha_address="surya@abdm", abha_number="91100000000001",
        abha_verified=True, registered_by_id=requester.id)
    remote = Patient(hospital_id=second.id, patient_code="BBB-S1", full_name="Surya Prakash",
        date_of_birth=datetime(1990, 5, 14).date(), year_of_birth=1990, gender="M",
        mobile="9999000001", abha_address="surya@abdm", abha_number="91100000000001",
        abha_verified=True, registered_by_id=provider.id)
    db_session.add_all([local, remote]); db_session.flush()
    visit = Encounter(hospital_id=second.id, patient_id=remote.id, doctor_id=provider_doctor.id,
        created_by_id=provider.id, approved_by_id=provider.id, approved_at=utcnow(),
        status="approved", chief_complaint="Synthetic symptom")
    db_session.add(visit); db_session.flush()
    content = ClinicalContent(record_type="OPConsultRecord", key="synthetic-remote-visit",
        title="Synthetic consultation", date="2025-01-02", patient={"patient_code": remote.patient_code,
        "name": remote.full_name, "gender": "M"}, doctor={"name": provider_doctor.full_name,
        "registration_number": provider_doctor.registration_number},
        organization={"name": second.name, "code": second.code},
        text={"chief_complaint": "Synthetic symptom"})
    db_session.add(FHIRRecord(hospital_id=second.id, patient_id=remote.id, source_type="consultation",
        source_id=visit.id, record_type="OPConsultRecord", title=content.title,
        version=1, bundle=build_bundle(content), prechecks=[], validation_status="valid",
        validation_issues=[], validator="mocked official validator", validated_at=utcnow(),
        generated_by_id=provider.id, generated_at=utcnow()))
    third = Hospital(code="CCC", name="Third Hospital", city="Pune", abdm_hip_id="SIM_HIP_CCC")
    db_session.add(third); db_session.flush()
    third_user = User(hospital_id=third.id,
        role_id=db_session.scalar(select(Role.id).where(Role.code == "hospital_admin")),
        username="admin.c", full_name="Third Admin", password_hash=hash_password("Correct1234"))
    db_session.add(third_user); db_session.flush()
    third_doctor = Doctor(hospital_id=third.id, full_name="Synthetic Doctor C", registration_number="C-REG")
    third_patient = Patient(hospital_id=third.id, patient_code="CCC-S1", full_name="Surya Prakash",
        date_of_birth=datetime(1990, 5, 14).date(), year_of_birth=1990, gender="M",
        mobile="9999000001", abha_address="surya@abdm", abha_number="91100000000001",
        abha_verified=True, registered_by_id=third_user.id)
    db_session.add_all([third_doctor, third_patient]); db_session.flush()
    third_visit = Encounter(hospital_id=third.id, patient_id=third_patient.id, doctor_id=third_doctor.id,
        created_by_id=third_user.id, approved_by_id=third_user.id, approved_at=utcnow(),
        status="approved", chief_complaint="Synthetic follow-up")
    db_session.add(third_visit); db_session.flush()
    other_content = content.model_copy(update={"key": "synthetic-third-visit",
        "patient": {"patient_code": third_patient.patient_code, "name": third_patient.full_name, "gender": "M"},
        "organization": {"name": third.name, "code": third.code}})
    db_session.add(FHIRRecord(hospital_id=third.id, patient_id=third_patient.id, source_type="consultation",
        source_id=third_visit.id, record_type="OPConsultRecord", title=other_content.title,
        version=1, bundle=build_bundle(other_content), prechecks=[], validation_status="valid",
        validation_issues=[], validator="mocked official validator", validated_at=utcnow(),
        generated_by_id=third_user.id, generated_at=utcnow()))
    db_session.commit()

    provider_headers = {"Authorization": f"Bearer {login(client, 'admin.b')}"}
    remote_view = client.get(f"/api/hip/patients/{remote.id}", headers=provider_headers)
    assert remote_view.status_code == 200
    context_id = remote_view.json()["care_contexts"][0]["id"]
    assert client.post(f"/api/hip/patients/{remote.id}/link-token", headers=provider_headers).json()["status"] == "verified"
    linked = client.post(f"/api/hip/patients/{remote.id}/care-contexts/link",
        headers=provider_headers, json={"care_context_ids": [context_id]})
    assert linked.status_code == 200
    context = db_session.get(CareContext, context_id)
    bad_artefact = {"consentId": "bad-hip-consent", "hipId": "WRONG", "hiuId": "SIM_HIU_AAA",
        "patientReference": "surya@abdm", "purpose": "CAREMGT", "hiTypes": ["OPConsultation"],
        "careContexts": [context.reference], "permission": {"dateFrom": "2024-01-01T00:00:00",
            "dateTo": datetime.now().isoformat(), "dataEraseAt": (datetime.now() + timedelta(days=1)).isoformat()}}
    assert consent_notify(db_session, second, bad_artefact).status == "REJECTED"
    third_headers = {"Authorization": f"Bearer {login(client, 'admin.c')}"}
    third_view = client.get(f"/api/hip/patients/{third_patient.id}", headers=third_headers)
    assert third_view.status_code == 200
    assert client.post(f"/api/hip/patients/{third_patient.id}/link-token",
        headers=third_headers).json()["status"] == "verified"
    assert client.post(f"/api/hip/patients/{third_patient.id}/care-contexts/link",
        headers=third_headers, json={"care_context_ids": [third_view.json()["care_contexts"][0]["id"]]}).status_code == 200

    requester_headers = {"Authorization": f"Bearer {login(client, 'doctor.a')}"}
    request_data = {"patient_id": local.id, "purpose_code": "CAREMGT",
        "hi_types": ["OPConsultation"], "date_from": "2024-01-01T00:00:00",
        "date_to": datetime.now().isoformat(), "erase_at": (datetime.now() + timedelta(days=30)).isoformat()}
    requested = client.post("/api/hiu/requests", headers=requester_headers, json=request_data)
    assert requested.status_code == 201, requested.text

    portal_headers = {"Authorization": f"Bearer {login(client, 'surya@abdm', 'SyntheticPortal123')}"}
    consent_id = requested.json()["id"]
    assert client.get(f"/api/hiu/patients/{local.id}/records", headers=provider_headers).status_code == 404
    assert client.get("/api/hip/consents", headers=portal_headers).status_code == 403
    assert client.post(f"/api/hiu/simulate/requests/{consent_id}/decide",
        headers=requester_headers, json={"grant": True}).status_code == 403
    granted = client.post(f"/api/portal/consents/{consent_id}/decide",
        headers=portal_headers, json={"grant": True})
    assert granted.status_code == 200, granted.text
    assert granted.json()["status"] == "received"
    active_consent = db_session.scalar(select(HIPConsent).where(HIPConsent.hospital_id == second.id,
        HIPConsent.status == "GRANTED"))
    _, public, nonce = new_keys()
    with pytest.raises(HTTPException) as outside:
        share(db_session, active_consent, datetime(2023, 1, 1), datetime(2025, 1, 1), public, nonce)
    assert outside.value.status_code == 409
    with pytest.raises(HTTPException) as bad_key:
        share(db_session, active_consent, active_consent.date_from, active_consent.date_to,
            "not-base64", nonce)
    assert bad_key.value.status_code == 422
    previous = active_consent.data_erase_at
    active_consent.data_erase_at = utcnow() - timedelta(seconds=1)
    with pytest.raises(HTTPException) as expired:
        share(db_session, active_consent, active_consent.date_from, active_consent.date_to, public, nonce)
    assert expired.value.status_code == 409
    active_consent.data_erase_at = previous
    context.fhir_record.validation_status = "invalid"
    assert share(db_session, active_consent, active_consent.date_from, active_consent.date_to,
        public, nonce)["statusResponses"][0]["status"] == "ERRORED"
    context.fhir_record.validation_status = "valid"
    records = client.get(f"/api/hiu/patients/{local.id}/records", headers=requester_headers)
    assert records.status_code == 200 and len(records.json()["records"]) == 2
    assert len(db_session.query(RetrievedRecord).all()) == 2
    saved = db_session.scalar(select(RetrievedRecord))
    assert saved.content.startswith("v2.") and saved.checksum_ok
    assert "synthetic-remote-visit" not in saved.content
    assert client.get(f"/api/hiu/records/{saved.id}", headers=provider_headers).status_code == 404
    revoked = client.post(f"/api/portal/consents/{consent_id}/revoke", headers=portal_headers)
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    assert client.get(f"/api/hiu/patients/{local.id}/records", headers=requester_headers).json()["records"] == []


def test_artefact_scope_rejects_wrong_patient_purpose_and_range(db_session):
    request = type("Request", (), {"abha_address": "surya@abdm", "purpose_code": "CAREMGT",
        "hi_types": ["OPConsultation"], "date_from": datetime(2025, 1, 1),
        "date_to": datetime(2025, 12, 31), "data_erase_at": utcnow() + timedelta(days=30)})()
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    hospital.abdm_hiu_id = "SIM_HIU_AAA"
    artefact = {"hiuId": "SIM_HIU_AAA", "patientReference": "surya@abdm", "purpose": "CAREMGT",
        "hiTypes": ["OPConsultation"], "careContexts": ["AAA-CONSULTATION-1"],
        "permission": {"dateFrom": "2025-01-01T00:00:00", "dateTo": "2025-12-31T00:00:00",
            "dataEraseAt": (utcnow() + timedelta(days=1)).isoformat()}}
    assert accept_artefact(request, hospital, artefact)
    for key, value in (("hiuId", "OTHER"), ("patientReference", "other@abdm"),
                       ("purpose", "PATRQT"), ("careContexts", [])):
        changed = {**artefact, key: value}
        assert not accept_artefact(request, hospital, changed)
    changed = {**artefact, "permission": {**artefact["permission"], "dateFrom": "2024-01-01T00:00:00"}}
    assert not accept_artefact(request, hospital, changed)


def test_single_hospital_synthetic_external_records(db_session):
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    user = db_session.scalar(select(User).where(User.username == "doctor.a"))
    doctor = Doctor(hospital_id=hospital.id, user_id=user.id, full_name="Synthetic Doctor",
        registration_number="A-REG")
    patient = Patient(hospital_id=hospital.id, patient_code="AAA-1", full_name="Synthetic Patient",
        year_of_birth=1990, gender="M", mobile="9999000001", abha_address="surya@abdm", abha_verified=True,
        registered_by_id=user.id)
    db_session.add_all([doctor, patient]); db_session.flush()
    row = HIUConsentRequest(hospital_id=hospital.id, patient_id=patient.id, requested_by_id=user.id,
        requester_doctor_id=doctor.id, abha_address="surya@abdm", purpose_code="CAREMGT",
        hi_types=["OPConsultation", "Prescription", "DiagnosticReport", "DischargeSummary"],
        date_from=datetime(2025, 1, 1), date_to=datetime(2025, 12, 31),
        data_erase_at=utcnow() + timedelta(days=30), request_id="req-1", consent_request_id="consent-1")
    db_session.add(row); db_session.flush()
    count = external_demo(db_session, row, set(row.hi_types))
    db_session.commit()
    assert count == 5 and row.status == "received"
    assert db_session.query(RetrievedRecord).count() == 5


def test_abha_profile_approval_exact_identifiers_and_single_use(client, db_session):
    hospital = db_session.scalar(select(Hospital).where(Hospital.code == "AAA"))
    hospital.abdm_hip_id = "SIM_HIP_AAA"
    role = db_session.scalar(select(Role).where(Role.code == "patient"))
    portal = User(hospital_id=None, role_id=role.id, username="surya@abdm",
        full_name="Surya Prakash", password_hash=hash_password("SyntheticPortal123"))
    db_session.add(portal); db_session.commit()
    staff = {"Authorization": f"Bearer {login(client, 'admin.a')}"}
    patient = {"Authorization": f"Bearer {login(client, 'surya@abdm', 'SyntheticPortal123')}"}
    requested = client.post("/api/abha-profile/requests", headers=staff,
        json={"identifier": "surya@abdm"})
    assert requested.status_code == 201
    request_id = requested.json()["id"]
    assert requested.json()["profile"] is None
    approved = client.post(f"/api/portal/profile-requests/{request_id}/decide",
        headers=patient, json={"approve": True})
    assert approved.status_code == 200 and approved.json()["profile"]["abha_number"] == "91100000000001"
    data = {"full_name": "Surya Prakash", "date_of_birth": "1990-05-14", "gender": "M",
        "mobile": "9999000001", "abha_address": "surya@abdm", "abha_number": "91100000000001",
        "abha_profile_request_id": request_id}
    assert client.post("/api/patients", headers=staff,
        json={**data, "abha_number": "91100000000002"}).status_code == 422
    created = client.post("/api/patients", headers=staff, json=data)
    assert created.status_code == 201 and created.json()["abha_verified"]
    assert created.json()["abha_verification_method"] == "abdm_profile_app"
    assert db_session.get(ABHAProfileRequest, request_id).status == "used"
    assert client.post("/api/patients", headers=staff, json=data).status_code == 409
    pending = client.post("/api/abha-profile/requests", headers=staff,
        json={"identifier": "ramesh.kumar@abdm"})
    assert pending.status_code == 201
    db_session.get(ABHAProfileRequest, pending.json()["id"]).expires_at = utcnow() - timedelta(seconds=1)
    db_session.commit()
    assert client.get(f"/api/abha-profile/requests/{pending.json()['id']}", headers=staff).json()["status"] == "expired"


def test_tampered_transfer_is_rejected_not_crashed():
    # Regression: InvalidTag was not imported, so a changed or broken ciphertext raised NameError.
    from app.hiu import store_received
    hip_private, hip_public, hip_nonce = new_keys()
    hiu_private, hiu_public, hiu_nonce = new_keys()
    artefact = type("Artefact", (), {"care_contexts": ["REF-1"]})()
    cipher = base64.b64decode(encrypt(b'{"resourceType": "Bundle"}', hip_private, hiu_public, hip_nonce, hiu_nonce))
    changed = base64.b64encode(bytes([cipher[0] ^ 1]) + cipher[1:]).decode()
    for content in (changed, "AAAA"):
        item = {"careContextReference": "REF-1", "content": content,
                "keyMaterial": {"dhPublicKey": {"keyValue": hip_public}, "nonce": hip_nonce}}
        assert store_received(None, None, artefact, None, item, hiu_private, hiu_nonce, None, None, None) is False
