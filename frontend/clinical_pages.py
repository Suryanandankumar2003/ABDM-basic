from datetime import date
import pandas as pd
import streamlit as st
from api import delete, get, post, put
from records_pages import fhir_button
from abdm_pages import abha_profile_widget
from ui import can, format_date, go, load, pager, query_id, run, status_badge, user

REGISTER_PAGE = None
PATIENT_DETAIL_PAGE = None
HISTORY_PAGE = None
CONSULTATION_DETAIL_PAGE = None
PRESCRIPTION_DETAIL_PAGE = None

def can_prescribe(permission: str) -> bool:
    return can(permission) and bool(user().get("doctor_id"))

def patient_age(year_of_birth: int) -> int:
    return max(0, date.today().year - year_of_birth)

def patients_page():
    st.title("Patients")
    search = st.text_input("Search name, patient code, mobile or verified ABHA")
    page = st.session_state.get("patients_page", 1)
    result = load(lambda: get("/patients", {"q": search or None, "page": page}))
    rows = result["items"]
    st.dataframe(pd.DataFrame([{ "Code": p["patient_code"], "Name": p["full_name"], "Gender": p["gender"],
                               "Age": patient_age(p["year_of_birth"]), "Mobile": p["mobile"],
                               "ABHA": "Verified" if p["abha_verified"] else "Not verified"} for p in rows]),
                 use_container_width=True, hide_index=True)
    pager(result, "patients")
    if can("patient:create") and st.button("Register patient"):
        go(REGISTER_PAGE)
    if rows:
        selected = st.selectbox("Open patient", [f"{p['patient_code']} · {p['full_name']}" for p in rows])
        if st.button("View profile"):
            patient = next(p for p in rows if f"{p['patient_code']} · {p['full_name']}" == selected)
            go(PATIENT_DETAIL_PAGE, id=patient["id"])

    if not rows and search and can("patient:create") and ("@" in search or search.isdigit()):
        st.info("No registered patient matched this ABHA. Ask them to share basic details.")
        abha_profile_widget(search)
        if st.session_state.get("abha_shared_profile") and st.button("Register from shared details"):
            go(REGISTER_PAGE)

def _registration_data(birth_type: str) -> dict:
    profile = st.session_state.get("abha_shared_profile") or {}
    name = st.text_input("Full name", value=profile.get("name", ""))
    birth = st.date_input("Date of birth", value=date.fromisoformat(profile["date_of_birth"]) if profile.get("date_of_birth") else date(1990, 1, 1)) if birth_type == "Date of birth" else None
    age = st.number_input("Age", min_value=0, max_value=130, value=30) if birth_type == "Age" else None
    genders = ["M", "F", "O", "U"]
    gender = st.selectbox("Gender", genders, index=genders.index(profile.get("gender", "M")), format_func=lambda value: {"M":"Male","F":"Female","O":"Other","U":"Unknown"}[value])
    mobile = st.text_input("Mobile", value=profile.get("mobile", ""))
    email = st.text_input("Email (optional)")
    address = st.text_input("Address")
    city = st.text_input("City", value=profile.get("city") or "")
    state = st.text_input("State", value=profile.get("state") or "")
    pincode = st.text_input("Pincode")
    abha_number = st.text_input("ABHA number (optional)", value=profile.get("abha_number") or "")
    abha_address = st.text_input("ABHA address (optional)", value=profile.get("abha_address") or "")
    emergency_name = st.text_input("Emergency contact name")
    emergency_phone = st.text_input("Emergency contact mobile")
    emergency_relation = st.text_input("Relationship")
    data = {"full_name": name, "gender": gender, "mobile": mobile,
            "email": email or None, "address_line": address or None, "city": city or None,
            "state": state or None, "pincode": pincode or None, "abha_number": abha_number or None,
            "abha_address": abha_address or None, "emergency_contact_name": emergency_name or None,
            "emergency_contact_phone": emergency_phone or None, "emergency_contact_relation": emergency_relation or None}
    data["date_of_birth"] = birth.isoformat() if birth else None
    data["age"] = int(age) if age is not None else None
    if profile: data["abha_profile_request_id"] = st.session_state.get("abha_profile_request_id")
    return data

def patient_register_page():
    st.title("Register patient")
    abha_profile_widget()
    st.warning("SIMULATION · Use synthetic patient information only")
    birth_type = st.radio("Age information", ["Date of birth", "Age"], horizontal=True)
    with st.form("patient_register"):
        data = _registration_data(birth_type)
        check = st.form_submit_button("Check duplicates and register")
    if check:
        st.session_state.pop("patient_registration", None)
        st.session_state.pop("patient_duplicates", None)
        candidates = run(lambda: post("/patients/duplicate-check", data))
        if candidates is not None:
            duplicates = candidates["duplicates"]
            if duplicates:
                st.session_state.patient_registration = data
                st.session_state.patient_duplicates = duplicates
            else:
                patient = run(lambda: post("/patients", data), "Patient registered")
                if patient:
                    st.session_state.pop("abha_shared_profile", None)
                    st.session_state.pop("abha_profile_request_id", None)
                    st.success(f"Created {patient['patient_code']}")
    duplicates = st.session_state.get("patient_duplicates", [])
    if duplicates:
        st.subheader("Possible duplicate matches")
        st.dataframe(pd.DataFrame(duplicates), use_container_width=True, hide_index=True)
        labels = {f"{row['patient_code']} · {row['full_name']}": row["id"] for row in duplicates}
        selected = st.selectbox("Open a matching patient", list(labels))
        if st.button("View matching patient"):
            go(PATIENT_DETAIL_PAGE, id=labels[selected])
        if any(row["level"] == "exact" for row in duplicates):
            st.error("An exact ABHA match exists. This duplicate cannot be overridden.")
        elif st.button("Register anyway", type="primary"):
            data = st.session_state.pop("patient_registration")
            data["confirm_not_duplicate"] = True
            st.session_state.pop("patient_duplicates", None)
            patient = run(lambda: post("/patients", data), "Patient registered")
            if patient:
                st.session_state.pop("abha_shared_profile", None)
                st.session_state.pop("abha_profile_request_id", None)
                st.success(f"Created {patient['patient_code']}")

def patient_page():
    patient_id = query_id()
    if not patient_id: st.error("Select a patient first"); return
    patient = load(lambda: get(f"/patients/{patient_id}"))
    st.title(patient["full_name"])
    st.caption(f"{patient['patient_code']} · Age {patient_age(patient['year_of_birth'])} · {patient['gender']} · {patient['mobile']}")
    st.caption(f"ABHA: {patient['abha_address'] or patient['abha_number'] or 'Not added'} · {'Verified' if patient['abha_verified'] else 'Not verified'}")
    if can("patient:update"):
        with st.form("patient_edit"):
            name = st.text_input("Full name", patient["full_name"])
            gender = st.selectbox("Gender", ["M", "F", "O", "U"], index=["M", "F", "O", "U"].index(patient["gender"]))
            birth = st.text_input("Date of birth (YYYY-MM-DD)", str(patient["date_of_birth"] or ""))
            birth_year = st.number_input("Year of birth", min_value=1890, max_value=date.today().year,
                                         value=patient["year_of_birth"], step=1)
            mobile = st.text_input("Mobile", patient["mobile"])
            email = st.text_input("Email", patient["email"] or "")
            address = st.text_input("Address", patient["address_line"] or "")
            city = st.text_input("City", patient["city"] or "")
            state = st.text_input("State", patient["state"] or "")
            pincode = st.text_input("Pincode", patient["pincode"] or "")
            abha_number = st.text_input("ABHA number", patient["abha_number"] or "")
            abha_address = st.text_input("ABHA address", patient["abha_address"] or "")
            emergency_name = st.text_input("Emergency contact", patient["emergency_contact_name"] or "")
            emergency_phone = st.text_input("Emergency mobile", patient["emergency_contact_phone"] or "")
            emergency_relation = st.text_input("Relationship", patient["emergency_contact_relation"] or "")
            save = st.form_submit_button("Save profile")
        if save:
            changes = {"full_name": name, "gender": gender, "date_of_birth": birth or None,
                       "year_of_birth": int(birth_year), "mobile": mobile, "email": email or None,
                       "address_line": address or None, "city": city or None, "state": state or None,
                       "pincode": pincode or None, "abha_number": abha_number or None,
                       "abha_address": abha_address or None, "emergency_contact_name": emergency_name or None,
                       "emergency_contact_phone": emergency_phone or None,
                       "emergency_contact_relation": emergency_relation or None}
            if run(lambda: put(f"/patients/{patient_id}", changes), "Patient profile updated"): st.rerun()
    if can("abha:verify"):
        if patient["abha_verified"]:
            if st.button("Remove ABHA verification"):
                if run(lambda: delete(f"/patients/{patient_id}/abha/verify"), "ABHA verification removed"): st.rerun()
        elif patient["abha_number"] or patient["abha_address"]:
            with st.form("abha_verify"):
                method = st.selectbox("Verification method", ["staff_check", "abdm_link_token", "abdm_profile_share"])
                note = st.text_input("Verification note")
                verify = st.form_submit_button("Mark ABHA verified")
            if verify and run(lambda: post(f"/patients/{patient_id}/abha/verify", {"method": method, "note": note}), "ABHA verified"):
                st.rerun()
    if can_prescribe("consultation:write") and st.button("Start consultation"):
        encounter = run(lambda: post("/consultations", {"patient_id": patient_id}), "Consultation started")
        if encounter: go(CONSULTATION_DETAIL_PAGE, id=encounter["id"])
    if can("clinical:read") and st.button("Medical history"):
        go(HISTORY_PAGE, id=patient_id)

def patient_history_page():
    patient_id = query_id()
    if not patient_id: st.error("Select a patient first"); return
    history = load(lambda: get(f"/patients/{patient_id}/history"))
    patient = history["patient"]
    st.title(f"Medical history · {patient['full_name']}")
    st.caption(f"{patient['patient_code']} · Approved records only")
    st.subheader("Active conditions")
    st.dataframe(pd.DataFrame(history["active_conditions"]), use_container_width=True, hide_index=True)
    st.subheader("Approved consultations")
    st.dataframe(pd.DataFrame([{ "Date": format_date(row["visit_at"]), "Doctor": row["doctor_name"],
                               "Complaint": row["chief_complaint"], "Diagnoses": ", ".join(d["display"] for d in row["diagnoses"]),
                               "Plan": row["treatment_plan"]} for row in history["consultations"]]),
                 use_container_width=True, hide_index=True)
    st.subheader("Approved prescriptions")
    st.dataframe(pd.DataFrame([{ "Date": format_date(row["prescription_date"]), "Doctor": row["doctor_name"],
                               "Medicines": ", ".join(item["medicine_name"] for item in row["items"]),
                               "Notes": row["notes"]} for row in history["prescriptions"]]),
                 use_container_width=True, hide_index=True)

def consultations_page():
    st.title("Consultations")
    page = st.session_state.get("consultations_page", 1)
    status = st.selectbox("Status", ["All", "draft", "approved", "cancelled", "pending_approval", "rejected"], key="consultation_filter_select")
    params = {"page": page}
    if status != "All": params["status"] = status
    result = load(lambda: get("/consultations", params))
    rows = result["items"]
    st.dataframe(pd.DataFrame([{ "Date": format_date(row["visit_at"]), "Patient": row["patient_name"],
                               "Doctor": row["doctor_name"], "Complaint": row["chief_complaint"], "Status": row["status"]} for row in rows]),
                 use_container_width=True, hide_index=True)
    pager(result, "consultations")
    if rows:
        labels = {f"{row['patient_code']} · {format_date(row['visit_at'])} · {row['status']}": row["id"] for row in rows}
        selected = st.selectbox("Open consultation", list(labels))
        if st.button("View consultation"): go(CONSULTATION_DETAIL_PAGE, id=labels[selected])

def consultation_page():
    encounter_id = query_id()
    if not encounter_id: st.error("Select a consultation first"); return
    encounter = load(lambda: get(f"/consultations/{encounter_id}"))
    st.title(f"Consultation · {encounter['patient_name']}")
    st.caption(f"{encounter['patient_code']} · {format_date(encounter['visit_at'])} · {encounter['doctor_name']}")
    status_badge(encounter["status"])
    fhir_button("consultation", encounter_id, encounter["status"])
    if encounter["status"] != "draft":
        st.write({key: encounter[key] for key in ("chief_complaint", "history_present_illness", "clinical_findings", "vitals", "treatment_plan", "follow_up_instructions")})
        st.dataframe(pd.DataFrame(encounter["diagnoses"]), use_container_width=True, hide_index=True)
    elif can_prescribe("consultation:write"):
        terminology = load(lambda: get("/terminology"))
        with st.form("consultation_edit"):
            complaint = st.text_area("Chief complaint", encounter["chief_complaint"] or "")
            history = st.text_area("History of present illness", encounter["history_present_illness"] or "")
            findings = st.text_area("Clinical findings", encounter["clinical_findings"] or "")
            vitals = {}
            for key, (label, code, unit, low, high) in terminology["vital_signs"].items():
                current = encounter["vitals"].get(key)
                value = st.number_input(f"{label} ({unit}; {low}-{high})", min_value=float(low),
                                        max_value=float(high), value=current, step=0.1, key=f"vital_{key}")
                if value is not None: vitals[key] = float(value)
            st.caption("Diagnoses")
            diagnoses = st.data_editor(pd.DataFrame(encounter["diagnoses"] or [{"display":"", "code":"", "clinical_status":"active", "verification_status":"provisional", "onset_date":None, "note":""}]),
                num_rows="dynamic", use_container_width=True, hide_index=True, key="diagnoses_editor")
            plan = st.text_area("Treatment plan", encounter["treatment_plan"] or "")
            follow_up = st.text_area("Follow-up instructions", encounter["follow_up_instructions"] or "")
            follow_up_date = st.text_input("Follow-up date (YYYY-MM-DD)", str(encounter["follow_up_date"] or ""))
            doctor_notes = st.text_area("Doctor notes", encounter["doctor_notes"] or "")
            save = st.form_submit_button("Save draft")
        if save:
            diagnoses = [{key: value if pd.notna(value) and value != "" else None for key, value in row.items()}
                         for row in diagnoses.to_dict("records") if str(row.get("display", "")).strip()]
            data = {"chief_complaint": complaint, "history_present_illness": history,
                    "clinical_findings": findings, "vitals": vitals, "diagnoses": diagnoses,
                    "treatment_plan": plan, "follow_up_instructions": follow_up,
                    "follow_up_date": follow_up_date or None, "doctor_notes": doctor_notes}
            if run(lambda: put(f"/consultations/{encounter_id}", data), "Consultation draft saved"): st.rerun()
        if st.button("Finalize consultation"):
            if run(lambda: post(f"/consultations/{encounter_id}/finalize"), "Consultation finalized"): st.rerun()
        reason = st.text_input("Cancellation reason")
        confirm_cancel = st.checkbox("I confirm that this consultation should be cancelled")
        if st.button("Cancel consultation"):
            if confirm_cancel and run(lambda: post(f"/consultations/{encounter_id}/cancel", {"reason": reason}), "Consultation cancelled"): st.rerun()
            if not confirm_cancel: st.warning("Confirm cancellation before continuing")
    if encounter["status"] in {"draft", "approved"} and can_prescribe("prescription:write"):
        if st.button("Create prescription"):
            st.session_state.prescription_encounter_id = encounter_id
            go(PRESCRIPTION_DETAIL_PAGE, id=0)

def prescriptions_page():
    st.title("Prescriptions")
    page = st.session_state.get("prescriptions_page", 1)
    status = st.selectbox("Status", ["All", "draft", "pending_approval", "approved", "rejected", "cancelled"], key="prescription_filter")
    params = {"page": page}
    if status != "All": params["status"] = status
    result = load(lambda: get("/prescriptions", params))
    rows = result["items"]
    st.dataframe(pd.DataFrame([{ "Date": format_date(row["prescription_date"]), "Patient": row["patient_name"],
                               "Doctor": row["doctor_name"], "Medicines": len(row["items"]), "Status": row["status"]} for row in rows]),
                 use_container_width=True, hide_index=True)
    pager(result, "prescriptions")
    if rows:
        labels = {f"{format_date(row['prescription_date'])} · {row['patient_name']} · {row['status']}": row["id"] for row in rows}
        selected = st.selectbox("Open prescription", list(labels))
        if st.button("View prescription"): go(PRESCRIPTION_DETAIL_PAGE, id=labels[selected])

def prescription_page():
    prescription_id = query_id()
    creating = prescription_id == 0
    if creating:
        encounter_id = st.session_state.get("prescription_encounter_id")
        encounter = load(lambda: get(f"/consultations/{encounter_id}"))
        prescription = {"items": [], "notes": "", "status": "draft"}
        st.title(f"New prescription · {encounter['patient_name']}")
    else:
        if not prescription_id: st.error("Select a prescription first"); return
        prescription = load(lambda: get(f"/prescriptions/{prescription_id}"))
        st.title(f"Prescription · {prescription['patient_name']}")
    status_badge(prescription["status"])
    if not creating: fhir_button("prescription", prescription_id, prescription["status"])
    if prescription["status"] in {"draft", "rejected"} and can_prescribe("prescription:write"):
        with st.form("prescription_edit"):
            notes = st.text_area("Prescription notes", prescription["notes"] or "")
            items = st.data_editor(pd.DataFrame(prescription["items"] or [{"medicine_name":"", "dosage":"", "route":"oral", "frequency":"OD", "duration_days":1, "quantity":None, "instructions":""}]),
                num_rows="dynamic", use_container_width=True, hide_index=True,
                column_config={"route": st.column_config.SelectboxColumn("Route", options=["oral", "iv", "im", "sc", "topical", "sublingual", "inhalation", "nasal", "ophthalmic", "otic", "rectal"]),
                               "frequency": st.column_config.SelectboxColumn("Frequency", options=["OD", "BD", "TDS", "QID", "Q6H", "Q8H", "HS", "WEEKLY", "SOS", "STAT"]),
                               "duration_days": st.column_config.NumberColumn("Duration (days)", min_value=1, max_value=365),
                               "quantity": st.column_config.NumberColumn("Quantity", min_value=1, max_value=10000)}, key="prescription_items")
            save = st.form_submit_button("Save draft")
        if save:
            rows = [{key: value if pd.notna(value) and value != "" else None for key, value in row.items()}
                    for row in items.to_dict("records") if str(row.get("medicine_name", "")).strip()]
            data = {"items": rows, "notes": notes}
            endpoint = f"/prescriptions/{prescription_id}" if not creating else "/prescriptions"
            if creating: data["encounter_id"] = encounter_id
            result = run(lambda: put(endpoint, data) if not creating else post(endpoint, data), "Prescription draft saved")
            if result:
                st.session_state.pop("prescription_encounter_id", None)
                go(PRESCRIPTION_DETAIL_PAGE, id=result["id"])
    if not creating:
        if prescription["items"]: st.dataframe(pd.DataFrame(prescription["items"]), use_container_width=True, hide_index=True)
        st.write(prescription["notes"] or "")
        if prescription["status"] in {"draft", "rejected"} and can_prescribe("prescription:write") and st.button("Submit for approval"):
            if run(lambda: post(f"/prescriptions/{prescription_id}/submit"), "Prescription submitted"): st.rerun()
        if prescription["status"] == "pending_approval":
            if can_prescribe("prescription:write") and st.button("Approve prescription"):
                if run(lambda: post(f"/prescriptions/{prescription_id}/approve"), "Prescription approved"): st.rerun()
            reason = st.text_input("Return reason")
            if can_prescribe("prescription:write") and st.button("Return for changes"):
                if run(lambda: post(f"/prescriptions/{prescription_id}/reject", {"reason": reason}), "Prescription returned"): st.rerun()
        if prescription["status"] in {"draft", "pending_approval", "rejected", "approved"} and can_prescribe("prescription:write"):
            reason = st.text_input("Cancellation reason")
            confirm_cancel = st.checkbox("I confirm that this prescription should be cancelled")
            if st.button("Cancel prescription"):
                if confirm_cancel and run(lambda: post(f"/prescriptions/{prescription_id}/cancel", {"reason": reason}), "Prescription cancelled"): st.rerun()
                if not confirm_cancel: st.warning("Confirm cancellation before continuing")
