import pandas as pd
import streamlit as st

from api import ApiError, get, get_bytes, post, put, upload
from ui import can, load, pager, query_id, run, status_badge, user

REVIEW_PAGE = None
FHIR_DETAIL_PAGE = None

def fhir_button(source_type, source_id, status):
    if not can("fhir:generate") or status != "approved":
        return
    if st.button("Generate FHIR record", key=f"fhir_{source_type}_{source_id}"):
        record = run(lambda: post("/fhir/records", {"source_type": source_type, "source_id": source_id}),
                     "FHIR record generated")
        if record:
            st.query_params["id"] = str(record["id"])
            st.switch_page(FHIR_DETAIL_PAGE)

def fhir_records_page():
    st.title("FHIR records")
    status = st.selectbox("Validation status", ["All", "not_validated", "valid", "invalid", "error"])
    source = st.selectbox("Source", ["All", "consultation", "prescription", "document"])
    patient_id = st.number_input("Patient ID (optional)", min_value=0, step=1)
    params = {"validation_status": None if status == "All" else status,
              "source_type": None if source == "All" else source, "patient_id": patient_id or None,
              "page": st.session_state.get("fhir_records_page", 1)}
    result = load(lambda: get("/fhir/records", params))
    records = result.get("items", [])
    st.dataframe(pd.DataFrame([{ "ID": row["id"], "Title": row["title"], "Patient": row["patient_name"],
        "Source": row["source_type"], "FHIR type": row["record_type"], "Version": row["version"],
        "Validation": row["validation_status"], "HIP eligible": row["hip_eligible"],
        "Generated": row["generated_at"]} for row in records]), use_container_width=True, hide_index=True)
    pager(result, "fhir_records")
    if records:
        choice = st.selectbox("Open record", [f"{row['id']} · {row['title']}" for row in records])
        if st.button("View FHIR record"):
            st.query_params["id"] = choice.split(" · ", 1)[0]
            st.switch_page(FHIR_DETAIL_PAGE)

def fhir_record_page():
    record_id = query_id()
    if not record_id:
        st.error("Open a FHIR record from the records page.")
        return
    record = load(lambda: get(f"/fhir/records/{record_id}"))
    st.title(record["title"])
    st.caption(f"{record['record_type']} · {record['source_type']} #{record['source_id']} · version {record['version']}")
    st.caption("FHIR R4 4.0.1 | NRCES ndhm.in#6.5.0")
    st.write({key: record[key] for key in ("patient_name", "validator", "validated_at", "source_approved", "hip_eligible")})
    status_badge(record["validation_status"])
    if can("fhir:generate") and record["source_approved"] and st.button("Regenerate FHIR"):
        updated = run(lambda: post("/fhir/records", {"source_type": record["source_type"], "source_id": record["source_id"]}),
                      "FHIR record regenerated")
        if updated: st.rerun()
    if can("fhir:generate") and record["source_approved"] and st.button("Validate with HL7 FHIR Validator"):
        with st.spinner("Running FHIR profile and terminology validation..."):
            updated = run(lambda: post(f"/fhir/records/{record_id}/validate"))
        if updated: st.rerun()
    if record.get("prechecks"):
        st.subheader("Local pre-checks")
        st.dataframe(pd.DataFrame(record["prechecks"]), use_container_width=True, hide_index=True)
    if record.get("validation_issues"):
        st.subheader("Official validation issues")
        st.dataframe(pd.DataFrame(record["validation_issues"]), use_container_width=True, hide_index=True)
    st.subheader("Resources")
    st.dataframe(pd.DataFrame(record["resources"]), use_container_width=True, hide_index=True)
    st.subheader("FHIR JSON")
    st.json(record["bundle"])
    content = get_bytes(f"/fhir/records/{record_id}/download")
    st.download_button("Download FHIR JSON", content, file_name=f"{record['record_type']}-v{record['version']}.json",
                       mime="application/fhir+json")

def documents_page():
    st.title("Clinical documents")
    st.caption("SIMULATION · Upload synthetic demonstration records only")
    patients = load(lambda: get("/patients", {"page_size": 100})) if can("patient:read") else {"items": []}
    patient_options = {"All patients": None}
    patient_options.update({f"{p['patient_code']} · {p['full_name']}": p["id"] for p in patients["items"]})
    if can("document:write"):
        upload_patients = {"No patient selected": None}
        upload_patients.update({f"{p['patient_code']} · {p['full_name']}": p["id"] for p in patients["items"]})
        with st.form("document_upload"):
            patient_label = st.selectbox("Patient (optional)", list(upload_patients))
            document_type = st.selectbox("Document type", ["other", "prescription", "lab_report", "opd_consultation",
                                          "discharge_summary", "immunization", "wellness", "clinical_note"])
            file = st.file_uploader("Choose a document", type=["pdf", "png", "jpg", "jpeg", "gif", "webp", "docx", "txt"])
            submitted = st.form_submit_button("Upload and extract")
        if submitted and file:
            document = run(lambda: upload("/documents", file.name, file.getvalue(), file.type or "application/octet-stream",
                                          {"patient_id": upload_patients[patient_label], "document_type": document_type}), "Document uploaded")
            if document: st.info("Extraction runs in the background. Open the document to see its progress.")
    status = st.selectbox("Status filter", ["All", "draft", "pending_approval", "approved", "rejected", "cancelled"])
    patient_label = st.selectbox("Patient filter", list(patient_options))
    query = st.text_input("Search original filename")
    params = {"status": None if status == "All" else status, "patient_id": patient_options[patient_label], "q": query or None, "page_size": 100}
    result = load(lambda: get("/documents", params))
    if not result["items"]:
        st.info("No matching documents.")
        return
    st.dataframe(pd.DataFrame([{ "ID": d["id"], "File": d["file_name"], "Type": d["document_type"],
                                 "Extraction": d["extraction_status"], "Status": d["status"]} for d in result["items"]]),
                 use_container_width=True, hide_index=True)
    selected = st.selectbox("Open document", [f"{d['id']} · {d['file_name']}" for d in result["items"]])
    if st.button("Review document"):
        st.query_params["id"] = selected.split(" · ", 1)[0]
        st.switch_page(REVIEW_PAGE)

def set_path(target, path, value):
    keys = path.split(".")
    for key in keys[:-1]: target = target[int(key)] if key.isdigit() else target[key]
    target[int(keys[-1])] = value if keys[-1].isdigit() else value

def field_rows(data, prefix=""):
    rows = []
    if isinstance(data, dict):
        if "value" in data:
            rows.append({"field": prefix, "value": data.get("value"), "confidence": data.get("confidence"),
                         "evidence": data.get("evidence"), "status": data.get("status"), "review": data.get("review")})
        else:
            for key, item in data.items(): rows.extend(field_rows(item, f"{prefix}.{key}" if prefix else key))
    return rows

LIST_FIELDS = {
    "diagnoses": ["text", "icd10_code"], "allergies": ["substance", "reaction"],
    "vitals": ["name", "value", "unit"],
    "medications": ["name", "dosage", "route", "frequency", "duration", "quantity", "instructions"],
    "lab_results": ["test_name", "value", "unit", "reference_range", "flag", "panel_name"],
    "immunizations": ["vaccine", "date", "dose_number", "lot_number"],
}

def edit_lists(data, doc_id):
    edited_lists = {}
    for name, columns in LIST_FIELDS.items():
        rows = [{**{key: item.get(key, {}).get("value") for key in columns},
                 "accept_ocr": all(item.get(key, {}).get("review") == "accepted" for key in columns
                                    if item.get(key, {}).get("value") not in (None, ""))}
                for item in data.get(name, [])]
        st.markdown(f"**{name.replace('_', ' ').title()}**")
        edited = st.data_editor(pd.DataFrame(rows, columns=columns + ["accept_ocr"]), use_container_width=True, hide_index=True,
                                num_rows="dynamic", key=f"{name}_{doc_id}")
        edited_lists[name] = edited.to_dict("records")
    return edited_lists

def wrap_manual(value):
    return {"value": value or None, "confidence": None, "evidence": None, "source": "manual",
            "status": "missing" if value in (None, "") else "extracted",
            "review": "pending" if value in (None, "") else "edited"}

def document_review_page():
    doc_id = query_id()
    if not doc_id:
        st.error("Open a document from the documents page.")
        return
    doc = load(lambda: get(f"/documents/{doc_id}"))
    st.title(doc["file_name"])
    st.caption(f"{doc['document_type'].replace('_', ' ').title()} · {doc['status'].replace('_', ' ').title()} · Extraction: {doc['extraction_status']}")
    fhir_button("document", doc_id, doc["status"])
    if doc["extraction_status"] == "pending":
        @st.fragment(run_every="3s")
        def refresh_extraction():
            latest = load(lambda: get(f"/documents/{doc_id}"))
            st.info("Reading document… This page refreshes automatically.")
            if latest["extraction_status"] != "pending": st.rerun(scope="app")
        refresh_extraction()
    if doc.get("extraction_error"): st.warning(doc["extraction_error"])
    if doc.get("patient_mismatch"): st.warning(" · ".join(doc.get("warnings", [])) + ". Verify before submission.")
    left, right = st.columns(2)
    with left:
        try:
            content = get_bytes(f"/documents/{doc_id}/file")
            if doc["content_type"] == "application/pdf": st.pdf(content, height=600)
            elif doc["content_type"].startswith("image/"): st.image(content, use_container_width=True)
            st.download_button("Download original", content, file_name=doc["file_name"])
        except ApiError as error: st.error(error.message)
        with st.expander("Extracted text"):
            st.text(doc.get("text") or "No text extracted. You can enter reviewed information manually.")
    data = doc.get("data") or {}
    rows = field_rows(data)
    with right:
        patient_result = load(lambda: get("/patients", {"page_size": 100})) if can("patient:read") else {"items": []}
        doctors_result = load(lambda: get("/doctors", {"page_size": 100})) if can("doctor:read") else {"items": []}
        patient_options = {f"{p['patient_code']} · {p['full_name']}": p["id"] for p in patient_result["items"]}
        doctor_options = {f"{d['full_name']} · {d['registration_number']}": d["id"] for d in doctors_result["items"]}
        patient_labels = list(patient_options)
        doctor_labels = list(doctor_options)
        current_patient = next((k for k, v in patient_options.items() if v == doc.get("patient_id")), None)
        current_doctor = next((k for k, v in doctor_options.items() if v == doc.get("author_doctor_id")), None)
        patient_label = st.selectbox("Registered patient", ["Select patient"] + patient_labels,
                                     index=patient_labels.index(current_patient) + 1 if current_patient else 0)
        doctor_label = st.selectbox("Responsible doctor", ["Select doctor"] + doctor_labels,
                                    index=doctor_labels.index(current_doctor) + 1 if current_doctor else 0)
        type_options = ["prescription", "lab_report", "opd_consultation", "discharge_summary", "immunization", "wellness", "clinical_note", "other"]
        doc_type = st.selectbox("Document type", type_options, index=type_options.index(doc["document_type"]))
        edited_lists = edit_lists(data, doc_id)
        edited = st.data_editor(pd.DataFrame(rows), use_container_width=True, hide_index=True, num_rows="fixed",
                                disabled=["field", "confidence", "evidence", "status"], key=f"doc_fields_{doc_id}")
        for row in edited.to_dict("records"):
            if row.get("field"):
                set_path(data, row["field"], row.get("value"))
                field = data
                for key in row["field"].split("."):
                    field = field[int(key)] if key.isdigit() else field[key]
                if row.get("review") in {"accepted", "rejected"}: field["review"] = row["review"]
        for name, items in edited_lists.items():
            reviewed = []
            for index, row in enumerate(items):
                if not any(row.values()): continue
                original = data[name][index] if index < len(data.get(name, [])) else {}
                fields = {}
                for key in LIST_FIELDS[name]:
                    if row.get(key) in (None, ""): continue
                    old_field = original.get(key, {})
                    if old_field.get("value") != row[key]: fields[key] = wrap_manual(row[key])
                    else:
                        fields[key] = dict(old_field)
                        if row.get("accept_ocr") and fields[key].get("source") == "ai": fields[key]["review"] = "accepted"
                reviewed.append(fields)
            data[name] = reviewed
        if doc.get("submission_problems"): st.warning(" · ".join(doc["submission_problems"]))
        editable = doc["status"] in {"draft", "rejected"} and can("document:write")
        if editable:
            if st.button("Save Review", type="primary"):
                saved = run(lambda: put(f"/documents/{doc_id}", {"data": data, "document_type": doc_type,
                                  "patient_id": patient_options.get(patient_label), "author_doctor_id": doctor_options.get(doctor_label)}), "Review saved")
                if saved: st.rerun()
            if can("document:write") and st.button("Submit for Approval"):
                saved = run(lambda: put(f"/documents/{doc_id}", {"data": data, "document_type": doc_type,
                          "patient_id": patient_options.get(patient_label), "author_doctor_id": doctor_options.get(doctor_label)}))
                if saved:
                    run(lambda: post(f"/documents/{doc_id}/submit"), "Submitted for approval")
                    st.rerun()
            if st.button("Retry Extraction", disabled=doc["extraction_status"] == "pending"):
                run(lambda: post(f"/documents/{doc_id}/extract"), "Extraction started")
                st.rerun()
        if doc["status"] == "pending_approval" and can("document:approve") and user().get("doctor_id"):
            if st.button("Approve", type="primary"):
                run(lambda: post(f"/documents/{doc_id}/approve"), "Document approved")
                st.rerun()
            reason = st.text_input("Reason for returning")
            if st.button("Return for Correction") and reason:
                run(lambda: post(f"/documents/{doc_id}/reject", {"reason": reason}), "Document returned")
                st.rerun()
        if doc["status"] in {"draft", "pending_approval", "rejected"} and can("document:write"):
            reason = st.text_input("Cancellation reason", key="cancel_reason")
            if st.button("Cancel Document") and reason:
                run(lambda: post(f"/documents/{doc_id}/cancel", {"reason": reason}), "Document cancelled")
                st.rerun()
