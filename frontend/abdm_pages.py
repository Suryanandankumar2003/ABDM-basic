from datetime import date, timedelta
import pandas as pd
import streamlit as st

from api import get, post
from ui import can, load, pager, query_id, run

HI_TYPES = ["OPConsultation", "Prescription", "DiagnosticReport", "DischargeSummary",
            "ImmunizationRecord", "WellnessRecord", "HealthDocumentRecord"]
PURPOSES = {"CAREMGT": "Care Management", "BTG": "Break the Glass", "PUBHLTH": "Public Health",
            "HPAYMT": "Healthcare Payment", "DSRCH": "Research", "PATRQT": "Self Requested"}

def hip_page():
    st.title("ABDM HIP")
    st.warning("SIMULATION · Synthetic records only")
    status = load(lambda: get("/hip/status"))
    st.write({key: status[key] for key in ("hip_id", "hiu_id", "validator_available", "care_contexts", "consents")})
    st.dataframe(pd.DataFrame(load(lambda: get("/hip/network"))), hide_index=True)
    patient_id = st.number_input("Patient ID", min_value=1, step=1)
    if st.button("Open patient care contexts"):
        st.session_state.hip_patient_id = int(patient_id)
    if st.session_state.get("hip_patient_id"):
        patient = load(lambda: get(f"/hip/patients/{st.session_state.hip_patient_id}"))
        st.subheader(patient["patient_name"])
        st.caption(f"ABHA: {patient['abha_address'] or 'Unavailable'} · Link: {patient['link_status'] or 'Not requested'}")
        if can("hip:manage") and st.button("Verify ABHA link"):
            if run(lambda: post(f"/hip/patients/{patient['patient_id']}/link-token")): st.rerun()
        st.dataframe(pd.DataFrame(patient["care_contexts"]), hide_index=True)
        if can("hip:manage") and patient["care_contexts"]:
            choices = {f"{c['id']} · {c['display']}": c["id"] for c in patient["care_contexts"]
                       if c["link_status"] == "not_linked"}
            selected = st.multiselect("Care contexts to link", list(choices))
            if selected and st.button("Link selected care contexts"):
                if run(lambda: post(f"/hip/patients/{patient['patient_id']}/care-contexts/link",
                                    {"care_context_ids": [choices[label] for label in selected]})): st.rerun()
    st.subheader("Consents received")
    consents = load(lambda: get("/hip/consents"))
    st.dataframe(pd.DataFrame(consents["items"]), hide_index=True)
    pager(consents, "hip_consents")
    st.subheader("Transfers")
    transfers = load(lambda: get("/hip/transactions"))
    st.dataframe(pd.DataFrame(transfers["items"]), hide_index=True)
    pager(transfers, "hip_transfers")

def hiu_new_page():
    st.title("New HIU consent request")
    st.warning("SIMULATION · The patient decides in their ABHA portal")
    patients = load(lambda: get("/patients", {"abha_verified": True, "page_size": 100}))
    doctors = load(lambda: get("/doctors", {"page_size": 100}))
    patient_choices = {f"{p['patient_code']} · {p['full_name']}": p["id"] for p in patients["items"]}
    doctor_choices = {f"{d['full_name']} · {d['registration_number']}": d["id"] for d in doctors["items"]}
    if not patient_choices or not doctor_choices:
        st.info("A verified patient and active doctor are needed.")
        return
    with st.form("hiu_request"):
        patient = st.selectbox("Patient", list(patient_choices))
        doctor = st.selectbox("Requesting doctor", list(doctor_choices))
        purpose = st.selectbox("Purpose", list(PURPOSES), format_func=lambda code: PURPOSES[code])
        types = st.multiselect("Record categories", HI_TYPES, default=HI_TYPES)
        start = st.date_input("Records from", date.today() - timedelta(days=730))
        end = st.date_input("Records through", date.today())
        erase = st.date_input("Erase received copies on", date.today() + timedelta(days=30))
        reason = st.text_area("Reason (optional)")
        sent = st.form_submit_button("Send consent request to the patient")
    if sent:
        body = {"patient_id": patient_choices[patient], "requester_doctor_id": doctor_choices[doctor],
            "purpose_code": purpose, "hi_types": types,
            "date_from": start.isoformat() + "T00:00:00",
            "date_to": end.isoformat() + "T23:59:59",
            "erase_at": erase.isoformat() + "T23:59:59", "reason": reason or None}
        st.session_state.pending_hiu_request = body
    if st.session_state.get("pending_hiu_request"):
        pending = st.session_state.pending_hiu_request
        st.info(f"Confirm request for {PURPOSES[pending['purpose_code']]} and {len(pending['hi_types'])} record categories.")
        if st.button("Confirm and send consent request"):
            if run(lambda: post("/hiu/requests", pending), "Consent request sent"):
                st.session_state.pop("pending_hiu_request", None)

def hiu_requests_page():
    st.title("HIU consent requests")
    st.warning("SIMULATION")
    result = load(lambda: get("/hiu/requests", {"page": st.session_state.get("hiu_requests_page", 1)}))
    st.dataframe(pd.DataFrame(result["items"]), hide_index=True)
    pager(result, "hiu_requests")
    if result["items"]:
        choices = {f"{row['id']} · {row['status']}": row["id"] for row in result["items"]}
        label = st.selectbox("Request details", list(choices))
        if st.button("Open request"):
            st.session_state.hiu_request_id = choices[label]
    if st.session_state.get("hiu_request_id"):
        detail = load(lambda: get(f"/hiu/requests/{st.session_state.hiu_request_id}"))
        st.json(detail)
        dashboard = load(lambda: get("/hiu/dashboard"))
        if can("hiu:request") and dashboard["staff_simulation_enabled"]:
            if detail["status"] == "pending_consent":
                st.caption("Staff consent simulation is enabled for this local demo.")
                if st.button("Simulate patient grant"):
                    if run(lambda: post(f"/hiu/simulate/requests/{detail['id']}/decide",
                                        {"grant": True})): st.rerun()
                if st.button("Simulate patient denial"):
                    if run(lambda: post(f"/hiu/simulate/requests/{detail['id']}/decide",
                                        {"grant": False})): st.rerun()
            elif detail["status"] == "received":
                if st.button("Simulate revocation"):
                    if run(lambda: post(f"/hiu/simulate/requests/{detail['id']}/revoke")): st.rerun()

def hiu_records_page():
    st.title("Received health records")
    st.warning("SIMULATION · Access is audited")
    patient_id = st.number_input("Patient ID", min_value=1, step=1, key="hiu_records_patient")
    if st.button("View patient's received records"):
        st.session_state.hiu_records_selected = int(patient_id)
    if not st.session_state.get("hiu_records_selected"): return
    data = load(lambda: get(f"/hiu/patients/{st.session_state.hiu_records_selected}/records"))
    st.subheader(data["patient"]["name"])
    st.dataframe(pd.DataFrame(data["timeline"]), hide_index=True)
    for trend in data["lab_trends"]:
        st.write(trend["key"])
        if trend["comparable"]:
            frame = pd.DataFrame(trend["points"]).set_index("date")
            st.line_chart(frame["value"])
        else:
            st.caption("Values use different units or cannot be compared numerically.")
    if data["records"]:
        choices = {f"{row['id']} · {row['source_name']} · {row['category']}": row["id"] for row in data["records"]}
        selected = st.selectbox("Open record", list(choices))
        if st.button("View original FHIR record"):
            st.session_state.hiu_record_id = choices[selected]
    if st.session_state.get("hiu_record_id"):
        record = load(lambda: get(f"/hiu/records/{st.session_state.hiu_record_id}"))
        st.json(record["facts"])
        st.dataframe(pd.DataFrame(record["validation_issues"]), hide_index=True)
        with st.expander("Original FHIR JSON"):
            st.json(record["original"])
        if st.button("Validate received record with HL7"):
            with st.spinner("Running HL7 validation"):
                run(lambda: post(f"/hiu/records/{st.session_state.hiu_record_id}/validate"))
            st.rerun()

def portal_records_page():
    st.title("My health records")
    st.warning("SIMULATION · Your verified ABHA records")
    data = load(lambda: get("/portal/me"))
    for hospital in data["hospitals"]:
        with st.expander(hospital["hospital"], expanded=True):
            st.subheader("Visits")
            st.dataframe(pd.DataFrame(hospital["visits"]), hide_index=True)
            st.subheader("Prescriptions")
            st.dataframe(pd.DataFrame(hospital["prescriptions"]), hide_index=True)

def portal_consents_page():
    st.title("My consent requests")
    st.warning("SIMULATION · Only you can grant, deny or revoke consent")
    for row in load(lambda: get("/portal/consents")):
        with st.expander(f"{row['hospital']} · {row['purpose_code']} · {row['status']}"):
            st.write({key: row[key] for key in ("hi_types", "date_from", "date_to", "data_erase_at", "reason")})
            if row["status"] == "pending_consent":
                types = st.multiselect("Share these categories", row["hi_types"],
                    default=row["hi_types"], key=f"consent_types_{row['id']}")
                if st.button("Grant", key=f"grant_{row['id']}"):
                    if run(lambda: post(f"/portal/consents/{row['id']}/decide",
                                        {"grant": True, "hi_types": types})): st.rerun()
                if st.button("Deny", key=f"deny_{row['id']}"):
                    if run(lambda: post(f"/portal/consents/{row['id']}/decide", {"grant": False})): st.rerun()
            if row["status"] == "received":
                with st.popover("Revoke consent"):
                    st.warning("The requesting hospital's received copies will be erased.")
                    if st.button("Confirm revoke and erase", key=f"revoke_{row['id']}"):
                        if run(lambda: post(f"/portal/consents/{row['id']}/revoke")): st.rerun()
    st.subheader("Basic-detail sharing requests")
    for row in load(lambda: get("/portal/profile-requests")):
        st.write(f"{row['hospital']} · {row['status']}")
        if row["status"] == "pending":
            for label, approve in (("Approve", True), ("Decline", False)):
                if st.button(label, key=f"profile_{label}_{row['id']}"):
                    if run(lambda: post(f"/portal/profile-requests/{row['id']}/decide",
                                        {"approve": approve})): st.rerun()

def abha_profile_widget(identifier_default=""):
    st.subheader("Get basic details from ABHA")
    st.caption("SIMULATION · Ask the patient to approve sharing in their ABHA portal")
    identifier = st.text_input("ABHA address or number", value=identifier_default,
        key="abha_request_identifier")
    if st.button("Ask patient to share details") and identifier:
        row = run(lambda: post("/abha-profile/requests", {"identifier": identifier}))
        if row: st.session_state.abha_profile_request_id = row["id"]
    if st.session_state.get("abha_profile_request_id"):
        row = load(lambda: get(f"/abha-profile/requests/{st.session_state.abha_profile_request_id}"))
        st.write(f"Request status: {row['status']}")
        if row["status"] == "approved":
            st.session_state.abha_shared_profile = row["profile"]
            st.json(row["profile"])
            st.caption("Use these exact ABHA identifiers in the registration form.")
