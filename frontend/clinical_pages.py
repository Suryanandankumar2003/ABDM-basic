"""Patient, consultation and prescription pages."""
from datetime import date
import pandas as pd
import streamlit as st
from abdm_pages import abha_profile_widget
from api import delete, get, post, put
from records_pages import fhir_button
from ui import can, current_page, format_date, go, load, pager, query_id, run, status_badge, table, user

GENDERS = {"M": "Male", "F": "Female", "O": "Other", "U": "Unknown"}
ROUTES = ["oral", "iv", "im", "sc", "topical", "sublingual", "inhalation", "nasal", "ophthalmic", "otic", "rectal"]
FREQUENCIES = ["OD", "BD", "TDS", "QID", "Q6H", "Q8H", "HS", "WEEKLY", "SOS", "STAT"]


def can_prescribe(permission: str) -> bool:
    """Clinical writing needs the permission and a doctor profile linked to the account."""
    return can(permission) and bool(user().get("doctor_id"))


def patient_age(year_of_birth: int) -> int:
    return max(0, date.today().year - year_of_birth)


def editor_rows(frame: pd.DataFrame, required: str) -> list[dict]:
    """Rows of an edited table that have a value in the required column. Empty cells become None."""
    rows = []
    for row in frame.to_dict("records"):
        if not str(row.get(required, "")).strip():
            continue
        clean = {}
        for key, value in row.items():
            clean[key] = value if pd.notna(value) and value != "" else None
        rows.append(clean)
    return rows


def cancel_controls(label: str, path: str) -> None:
    """A cancellation reason, a confirmation tick box and a Cancel button."""
    reason = st.text_input("Cancellation reason")
    confirmed = st.checkbox(f"I confirm that this {label} should be cancelled")
    if st.button(f"Cancel {label}"):
        if not confirmed:
            st.warning("Confirm cancellation before continuing")
        elif run(post, path, {"reason": reason}, done=f"{label.title()} cancelled"):
            st.rerun()


# ---------- Patients ----------

def patients_page():
    st.title("Patients")
    search = st.text_input("Search name, patient code, mobile or verified ABHA")
    result = load("/patients", {"q": search or None, "page": current_page("patients")})
    rows = result["items"]
    table_rows = []
    for patient in rows:
        table_rows.append({"Code": patient["patient_code"], "Name": patient["full_name"], "Gender": patient["gender"],
                           "Age": patient_age(patient["year_of_birth"]), "Mobile": patient["mobile"],
                           "ABHA": "Verified" if patient["abha_verified"] else "Not verified"})
    table(table_rows)
    pager(result, "patients")
    if can("patient:create") and st.button("Register patient"):
        go("patient-register")
    if rows:
        choices = {f"{patient['patient_code']} · {patient['full_name']}": patient["id"] for patient in rows}
        selected = st.selectbox("Open patient", list(choices))
        if st.button("View profile"):
            go("patient", id=choices[selected])
    # A search for an ABHA that matches nobody: offer to fetch the details from the patient's ABHA.
    if not rows and search and can("patient:create") and ("@" in search or search.isdigit()):
        st.info("No registered patient matched this ABHA. Ask them to share basic details.")
        abha_profile_widget(search)
        if st.session_state.get("abha_shared_profile") and st.button("Register from shared details"):
            go("patient-register")


def registration_form(birth_type: str) -> dict:
    """The registration fields, pre-filled from a shared ABHA profile when there is one."""
    profile = st.session_state.get("abha_shared_profile") or {}
    name = st.text_input("Full name", value=profile.get("name", ""))
    birth = None
    age = None
    if birth_type == "Date of birth":
        default = date(1990, 1, 1)
        if profile.get("date_of_birth"):
            default = date.fromisoformat(profile["date_of_birth"])
        birth = st.date_input("Date of birth", value=default)
    else:
        age = st.number_input("Age", min_value=0, max_value=130, value=30)
    genders = list(GENDERS)
    gender = st.selectbox("Gender", genders, index=genders.index(profile.get("gender", "M")), format_func=GENDERS.get)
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
    data = {"full_name": name, "gender": gender, "mobile": mobile, "email": email or None,
            "address_line": address or None, "city": city or None, "state": state or None, "pincode": pincode or None,
            "abha_number": abha_number or None, "abha_address": abha_address or None,
            "emergency_contact_name": emergency_name or None, "emergency_contact_phone": emergency_phone or None,
            "emergency_contact_relation": emergency_relation or None,
            "date_of_birth": birth.isoformat() if birth else None, "age": int(age) if age is not None else None}
    if profile:
        data["abha_profile_request_id"] = st.session_state.get("abha_profile_request_id")
    return data


def register(data: dict) -> None:
    patient = run(post, "/patients", data, done="Patient registered")
    if patient:
        st.session_state.pop("abha_shared_profile", None)
        st.session_state.pop("abha_profile_request_id", None)
        st.success(f"Created {patient['patient_code']}")


def patient_register_page():
    st.title("Register patient")
    abha_profile_widget()
    st.warning("SIMULATION · Use synthetic patient information only")
    birth_type = st.radio("Age information", ["Date of birth", "Age"], horizontal=True)
    with st.form("patient_register"):
        data = registration_form(birth_type)
        check = st.form_submit_button("Check duplicates and register")
    if check:
        st.session_state.pop("patient_registration", None)
        st.session_state.pop("patient_duplicates", None)
        candidates = run(post, "/patients/duplicate-check", data)
        if candidates is not None:
            if candidates["duplicates"]:
                st.session_state.patient_registration = data
                st.session_state.patient_duplicates = candidates["duplicates"]
            else:
                register(data)
    duplicates = st.session_state.get("patient_duplicates", [])
    if not duplicates:
        return
    st.subheader("Possible duplicate matches")
    table(duplicates)
    choices = {f"{row['patient_code']} · {row['full_name']}": row["id"] for row in duplicates}
    selected = st.selectbox("Open a matching patient", list(choices))
    if st.button("View matching patient"):
        go("patient", id=choices[selected])
    exact = False
    for row in duplicates:
        if row["level"] == "exact":
            exact = True
    if exact:
        st.error("An exact ABHA match exists. This duplicate cannot be overridden.")
    elif st.button("Register anyway", type="primary"):
        data = st.session_state.pop("patient_registration")
        data["confirm_not_duplicate"] = True
        st.session_state.pop("patient_duplicates", None)
        register(data)


def patient_page():
    patient_id = query_id()
    if not patient_id:
        st.error("Select a patient first")
        return
    patient = load(f"/patients/{patient_id}")
    st.title(patient["full_name"])
    st.caption(f"{patient['patient_code']} · Age {patient_age(patient['year_of_birth'])} · {patient['gender']} · {patient['mobile']}")
    abha = patient["abha_address"] or patient["abha_number"] or "Not added"
    st.caption(f"ABHA: {abha} · {'Verified' if patient['abha_verified'] else 'Not verified'}")
    if can("patient:update"):
        with st.form("patient_edit"):
            name = st.text_input("Full name", patient["full_name"])
            gender = st.selectbox("Gender", list(GENDERS), index=list(GENDERS).index(patient["gender"]))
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
            if run(put, f"/patients/{patient_id}", changes, done="Patient profile updated"):
                st.rerun()
    if can("abha:verify"):
        verify_path = f"/patients/{patient_id}/abha/verify"
        if patient["abha_verified"]:
            if st.button("Remove ABHA verification"):
                if run(delete, verify_path, done="ABHA verification removed"):
                    st.rerun()
        elif patient["abha_number"] or patient["abha_address"]:
            with st.form("abha_verify"):
                method = st.selectbox("Verification method", ["staff_check", "abdm_link_token", "abdm_profile_share"])
                note = st.text_input("Verification note")
                verify = st.form_submit_button("Mark ABHA verified")
            if verify and run(post, verify_path, {"method": method, "note": note}, done="ABHA verified"):
                st.rerun()
    if can_prescribe("consultation:write") and st.button("Start consultation"):
        encounter = run(post, "/consultations", {"patient_id": patient_id}, done="Consultation started")
        if encounter:
            go("consultation", id=encounter["id"])
    if can("clinical:read") and st.button("Medical history"):
        go("patient-history", id=patient_id)


def patient_history_page():
    patient_id = query_id()
    if not patient_id:
        st.error("Select a patient first")
        return
    history = load(f"/patients/{patient_id}/history")
    patient = history["patient"]
    st.title(f"Medical history · {patient['full_name']}")
    st.caption(f"{patient['patient_code']} · Approved records only")
    st.subheader("Active conditions")
    table(history["active_conditions"])
    st.subheader("Approved consultations")
    rows = []
    for row in history["consultations"]:
        diagnoses = ", ".join(diagnosis["display"] for diagnosis in row["diagnoses"])
        rows.append({"Date": format_date(row["visit_at"]), "Doctor": row["doctor_name"],
                     "Complaint": row["chief_complaint"], "Diagnoses": diagnoses, "Plan": row["treatment_plan"]})
    table(rows)
    st.subheader("Approved prescriptions")
    rows = []
    for row in history["prescriptions"]:
        medicines = ", ".join(item["medicine_name"] for item in row["items"])
        rows.append({"Date": format_date(row["prescription_date"]), "Doctor": row["doctor_name"],
                     "Medicines": medicines, "Notes": row["notes"]})
    table(rows)


# ---------- Consultations ----------

def consultations_page():
    st.title("Consultations")
    status = st.selectbox("Status", ["All", "draft", "approved", "cancelled", "pending_approval", "rejected"],
                          key="consultation_filter_select")
    params = {"page": current_page("consultations")}
    if status != "All":
        params["status"] = status
    result = load("/consultations", params)
    rows = result["items"]
    table_rows = []
    for row in rows:
        table_rows.append({"Date": format_date(row["visit_at"]), "Patient": row["patient_name"],
                           "Doctor": row["doctor_name"], "Complaint": row["chief_complaint"], "Status": row["status"]})
    table(table_rows)
    pager(result, "consultations")
    if rows:
        choices = {f"{row['patient_code']} · {format_date(row['visit_at'])} · {row['status']}": row["id"] for row in rows}
        selected = st.selectbox("Open consultation", list(choices))
        if st.button("View consultation"):
            go("consultation", id=choices[selected])


def consultation_form(encounter: dict, encounter_id: int) -> None:
    terminology = load("/terminology")
    empty_diagnosis = {"display": "", "code": "", "clinical_status": "active", "verification_status": "provisional",
                       "onset_date": None, "note": ""}
    with st.form("consultation_edit"):
        complaint = st.text_area("Chief complaint", encounter["chief_complaint"] or "")
        history = st.text_area("History of present illness", encounter["history_present_illness"] or "")
        findings = st.text_area("Clinical findings", encounter["clinical_findings"] or "")
        vitals = {}
        for key, (label, code, unit, low, high) in terminology["vital_signs"].items():
            value = st.number_input(f"{label} ({unit}; {low}-{high})", min_value=float(low), max_value=float(high),
                                    value=encounter["vitals"].get(key), step=0.1, key=f"vital_{key}")
            if value is not None:
                vitals[key] = float(value)
        st.caption("Diagnoses")
        diagnoses = st.data_editor(pd.DataFrame(encounter["diagnoses"] or [empty_diagnosis]), num_rows="dynamic",
                                   use_container_width=True, hide_index=True, key="diagnoses_editor")
        plan = st.text_area("Treatment plan", encounter["treatment_plan"] or "")
        follow_up = st.text_area("Follow-up instructions", encounter["follow_up_instructions"] or "")
        follow_up_date = st.text_input("Follow-up date (YYYY-MM-DD)", str(encounter["follow_up_date"] or ""))
        doctor_notes = st.text_area("Doctor notes", encounter["doctor_notes"] or "")
        save = st.form_submit_button("Save draft")
    if save:
        data = {"chief_complaint": complaint, "history_present_illness": history, "clinical_findings": findings,
                "vitals": vitals, "diagnoses": editor_rows(diagnoses, "display"), "treatment_plan": plan,
                "follow_up_instructions": follow_up, "follow_up_date": follow_up_date or None,
                "doctor_notes": doctor_notes}
        if run(put, f"/consultations/{encounter_id}", data, done="Consultation draft saved"):
            st.rerun()


def consultation_page():
    encounter_id = query_id()
    if not encounter_id:
        st.error("Select a consultation first")
        return
    encounter = load(f"/consultations/{encounter_id}")
    st.title(f"Consultation · {encounter['patient_name']}")
    st.caption(f"{encounter['patient_code']} · {format_date(encounter['visit_at'])} · {encounter['doctor_name']}")
    status_badge(encounter["status"])
    fhir_button("consultation", encounter_id, encounter["status"])
    if encounter["status"] != "draft":
        keys = ("chief_complaint", "history_present_illness", "clinical_findings", "vitals", "treatment_plan",
                "follow_up_instructions")
        st.write({key: encounter[key] for key in keys})
        table(encounter["diagnoses"])
    elif can_prescribe("consultation:write"):
        consultation_form(encounter, encounter_id)
        if st.button("Finalize consultation"):
            if run(post, f"/consultations/{encounter_id}/finalize", done="Consultation finalized"):
                st.rerun()
        cancel_controls("consultation", f"/consultations/{encounter_id}/cancel")
    if encounter["status"] in {"draft", "approved"} and can_prescribe("prescription:write"):
        if st.button("Create prescription"):
            st.session_state.prescription_encounter_id = encounter_id
            go("prescription", id=0)  # id 0 opens an empty prescription for this consultation


# ---------- Prescriptions ----------

def prescriptions_page():
    st.title("Prescriptions")
    status = st.selectbox("Status", ["All", "draft", "pending_approval", "approved", "rejected", "cancelled"],
                          key="prescription_filter")
    params = {"page": current_page("prescriptions")}
    if status != "All":
        params["status"] = status
    result = load("/prescriptions", params)
    rows = result["items"]
    table_rows = []
    for row in rows:
        table_rows.append({"Date": format_date(row["prescription_date"]), "Patient": row["patient_name"],
                           "Doctor": row["doctor_name"], "Medicines": len(row["items"]), "Status": row["status"]})
    table(table_rows)
    pager(result, "prescriptions")
    if rows:
        choices = {f"{format_date(row['prescription_date'])} · {row['patient_name']} · {row['status']}": row["id"]
                   for row in rows}
        selected = st.selectbox("Open prescription", list(choices))
        if st.button("View prescription"):
            go("prescription", id=choices[selected])


def prescription_form(prescription: dict, prescription_id: int, encounter_id: int | None) -> None:
    creating = prescription_id == 0
    empty_item = {"medicine_name": "", "dosage": "", "route": "oral", "frequency": "OD", "duration_days": 1,
                  "quantity": None, "instructions": ""}
    columns = {"route": st.column_config.SelectboxColumn("Route", options=ROUTES),
               "frequency": st.column_config.SelectboxColumn("Frequency", options=FREQUENCIES),
               "duration_days": st.column_config.NumberColumn("Duration (days)", min_value=1, max_value=365),
               "quantity": st.column_config.NumberColumn("Quantity", min_value=1, max_value=10000)}
    with st.form("prescription_edit"):
        notes = st.text_area("Prescription notes", prescription["notes"] or "")
        items = st.data_editor(pd.DataFrame(prescription["items"] or [empty_item]), num_rows="dynamic",
                               use_container_width=True, hide_index=True, column_config=columns,
                               key="prescription_items")
        save = st.form_submit_button("Save draft")
    if not save:
        return
    data = {"items": editor_rows(items, "medicine_name"), "notes": notes}
    if creating:
        data["encounter_id"] = encounter_id
        result = run(post, "/prescriptions", data, done="Prescription draft saved")
    else:
        result = run(put, f"/prescriptions/{prescription_id}", data, done="Prescription draft saved")
    if result:
        st.session_state.pop("prescription_encounter_id", None)
        go("prescription", id=result["id"])


def prescription_page():
    prescription_id = query_id()
    creating = prescription_id == 0
    encounter_id = None
    if creating:
        encounter_id = st.session_state.get("prescription_encounter_id")
        encounter = load(f"/consultations/{encounter_id}")
        prescription = {"items": [], "notes": "", "status": "draft"}
        st.title(f"New prescription · {encounter['patient_name']}")
    else:
        if not prescription_id:
            st.error("Select a prescription first")
            return
        prescription = load(f"/prescriptions/{prescription_id}")
        st.title(f"Prescription · {prescription['patient_name']}")
    status = prescription["status"]
    status_badge(status)
    if not creating:
        fhir_button("prescription", prescription_id, status)
    writer = can_prescribe("prescription:write")
    if status in {"draft", "rejected"} and writer:
        prescription_form(prescription, prescription_id, encounter_id)
    if creating:
        return
    if prescription["items"]:
        table(prescription["items"])
    st.write(prescription["notes"] or "")
    path = f"/prescriptions/{prescription_id}"
    if status in {"draft", "rejected"} and writer and st.button("Submit for approval"):
        if run(post, f"{path}/submit", done="Prescription submitted"):
            st.rerun()
    if status == "pending_approval":
        if writer and st.button("Approve prescription"):
            if run(post, f"{path}/approve", done="Prescription approved"):
                st.rerun()
        reason = st.text_input("Return reason")
        if writer and st.button("Return for changes"):
            if run(post, f"{path}/reject", {"reason": reason}, done="Prescription returned"):
                st.rerun()
    if status in {"draft", "pending_approval", "rejected", "approved"} and writer:
        cancel_controls("prescription", f"{path}/cancel")
