"""Clinical document upload and review, and FHIR record pages."""
import pandas as pd
import streamlit as st
from api import ApiError, get, get_bytes, post, put, upload
from ui import can, current_page, go, load, pager, query_id, run, status_badge, table, user

DOCUMENT_TYPES = ["prescription", "lab_report", "opd_consultation", "discharge_summary", "immunization", "wellness",
                  "clinical_note", "other"]
# Rows of each list in a document's reviewed data, and their columns
LIST_FIELDS = {
    "diagnoses": ["text", "icd10_code"], "allergies": ["substance", "reaction"],
    "vitals": ["name", "value", "unit"],
    "medications": ["name", "dosage", "route", "frequency", "duration", "quantity", "instructions"],
    "lab_results": ["test_name", "value", "unit", "reference_range", "flag", "panel_name"],
    "immunizations": ["vaccine", "date", "dose_number", "lot_number"],
}


# ---------- FHIR records ----------

def fhir_button(source_type: str, source_id: int, status: str) -> None:
    """'Generate FHIR record' button for an approved consultation, prescription or document."""
    if not can("fhir:generate") or status != "approved":
        return
    if st.button("Generate FHIR record", key=f"fhir_{source_type}_{source_id}"):
        record = run(post, "/fhir/records", {"source_type": source_type, "source_id": source_id},
                     done="FHIR record generated")
        if record:
            go("fhir-record", id=record["id"])


def fhir_records_page():
    st.title("FHIR records")
    status = st.selectbox("Validation status", ["All", "not_validated", "valid", "invalid", "error"])
    source = st.selectbox("Source", ["All", "consultation", "prescription", "document"])
    patient_id = st.number_input("Patient ID (optional)", min_value=0, step=1)
    params = {"validation_status": None if status == "All" else status,
              "source_type": None if source == "All" else source, "patient_id": patient_id or None,
              "page": current_page("fhir_records")}
    result = load("/fhir/records", params)
    records = result.get("items", [])
    rows = []
    for row in records:
        rows.append({"ID": row["id"], "Title": row["title"], "Patient": row["patient_name"],
                     "Source": row["source_type"], "FHIR type": row["record_type"], "Version": row["version"],
                     "Validation": row["validation_status"], "HIP eligible": row["hip_eligible"],
                     "Generated": row["generated_at"]})
    table(rows)
    pager(result, "fhir_records")
    if records:
        choices = {f"{row['id']} · {row['title']}": row["id"] for row in records}
        choice = st.selectbox("Open record", list(choices))
        if st.button("View FHIR record"):
            go("fhir-record", id=choices[choice])


def fhir_record_page():
    record_id = query_id()
    if not record_id:
        st.error("Open a FHIR record from the records page.")
        return
    record = load(f"/fhir/records/{record_id}")
    st.title(record["title"])
    st.caption(f"{record['record_type']} · {record['source_type']} #{record['source_id']} · version {record['version']}")
    st.caption("FHIR R4 4.0.1 | NRCES ndhm.in#6.5.0")
    st.write({key: record[key] for key in ("patient_name", "validator", "validated_at", "source_approved", "hip_eligible")})
    status_badge(record["validation_status"])
    can_change = can("fhir:generate") and record["source_approved"]
    if can_change and st.button("Regenerate FHIR"):
        data = {"source_type": record["source_type"], "source_id": record["source_id"]}
        if run(post, "/fhir/records", data, done="FHIR record regenerated"):
            st.rerun()
    if can_change and st.button("Validate with HL7 FHIR Validator"):
        with st.spinner("Running FHIR profile and terminology validation..."):
            updated = run(post, f"/fhir/records/{record_id}/validate")
        if updated:
            st.rerun()
    if record.get("prechecks"):
        st.subheader("Local pre-checks")
        table(record["prechecks"])
    if record.get("validation_issues"):
        st.subheader("Official validation issues")
        table(record["validation_issues"])
    st.subheader("Resources")
    table(record["resources"])
    st.subheader("FHIR JSON")
    st.json(record["bundle"])
    content = get_bytes(f"/fhir/records/{record_id}/download")
    st.download_button("Download FHIR JSON", content, file_name=f"{record['record_type']}-v{record['version']}.json",
                       mime="application/fhir+json")


# ---------- Documents ----------

def load_patients() -> list[dict]:
    if not can("patient:read"):
        return []
    return load("/patients", {"page_size": 100})["items"]


def patient_choices(patients: list[dict], first_label: str) -> dict:
    """{label: patient id} for a select box, starting with first_label -> None."""
    choices = {first_label: None}
    for patient in patients:
        choices[f"{patient['patient_code']} · {patient['full_name']}"] = patient["id"]
    return choices


def cell(value):
    """An edited table cell; pandas uses NaN for empty number cells, which is not valid JSON."""
    if isinstance(value, float) and value != value:
        return None
    return value


def documents_page():
    st.title("Clinical documents")
    st.caption("SIMULATION · Upload synthetic demonstration records only")
    patients = load_patients()
    patient_filter = patient_choices(patients, "All patients")
    if can("document:write"):
        upload_patients = patient_choices(patients, "No patient selected")
        with st.form("document_upload"):
            patient_label = st.selectbox("Patient (optional)", list(upload_patients))
            document_type = st.selectbox("Document type", ["other"] + DOCUMENT_TYPES[:-1])
            file = st.file_uploader("Choose a document", type=["pdf", "png", "jpg", "jpeg", "gif", "webp", "docx", "txt"])
            submitted = st.form_submit_button("Upload and extract")
        if submitted and file:
            form = {"patient_id": upload_patients[patient_label], "document_type": document_type}
            document = run(upload, "/documents", file.name, file.getvalue(), file.type or "application/octet-stream",
                           form, done="Document uploaded")
            if document:
                st.info("Extraction runs in the background. Open the document to see its progress.")
    status = st.selectbox("Status filter", ["All", "draft", "pending_approval", "approved", "rejected", "cancelled"])
    patient_label = st.selectbox("Patient filter", list(patient_filter))
    query = st.text_input("Search original filename")
    params = {"status": None if status == "All" else status, "patient_id": patient_filter[patient_label],
              "q": query or None, "page_size": 100}
    documents = load("/documents", params)["items"]
    if not documents:
        st.info("No matching documents.")
        return
    rows = []
    for document in documents:
        rows.append({"ID": document["id"], "File": document["file_name"], "Type": document["document_type"],
                     "Extraction": document["extraction_status"], "Status": document["status"]})
    table(rows)
    choices = {f"{document['id']} · {document['file_name']}": document["id"] for document in documents}
    selected = st.selectbox("Open document", list(choices))
    if st.button("Review document"):
        go("document-review", id=choices[selected])


def field_at(data: dict, path: str) -> dict:
    """The field dict at a path such as 'patient.name'."""
    field = data
    for key in path.split("."):
        field = field[int(key)] if key.isdigit() else field[key]
    return field


def field_rows(data, prefix: str = "") -> list[dict]:
    """One table row per single-value field (the list fields are edited in their own tables)."""
    rows = []
    if not isinstance(data, dict):
        return rows
    if "value" in data:
        rows.append({"field": prefix, "value": data.get("value"), "confidence": data.get("confidence"),
                     "evidence": data.get("evidence"), "status": data.get("status"), "review": data.get("review")})
        return rows
    for key, item in data.items():
        rows.extend(field_rows(item, f"{prefix}.{key}" if prefix else key))
    return rows


def list_rows(items: list[dict], columns: list[str]) -> list[dict]:
    """Table rows for one list (e.g. medications) with an 'accept_ocr' tick when all its values were accepted."""
    rows = []
    for item in items:
        row = {}
        accepted = True
        for key in columns:
            field = item.get(key, {})
            row[key] = field.get("value")
            if field.get("value") not in (None, "") and field.get("review") != "accepted":
                accepted = False
        row["accept_ocr"] = accepted
        rows.append(row)
    return rows


def edit_lists(data: dict, doc_id: int) -> dict:
    edited_lists = {}
    for name, columns in LIST_FIELDS.items():
        st.markdown(f"**{name.replace('_', ' ').title()}**")
        frame = pd.DataFrame(list_rows(data.get(name, []), columns), columns=columns + ["accept_ocr"])
        edited = st.data_editor(frame, use_container_width=True, hide_index=True, num_rows="dynamic",
                                key=f"{name}_{doc_id}")
        rows = []
        for row in edited.to_dict("records"):
            rows.append({key: cell(value) for key, value in row.items()})
        edited_lists[name] = rows
    return edited_lists


def wrap_manual(value) -> dict:
    empty = value in (None, "")
    return {"value": value or None, "confidence": None, "evidence": None, "source": "manual",
            "status": "missing" if empty else "extracted", "review": "pending" if empty else "edited"}


def reviewed_list(name: str, rows: list[dict], originals: list[dict]) -> list[dict]:
    """Rows of an edited list table as fields. Changed values become manual; unchanged ones keep their OCR data."""
    reviewed = []
    for index, row in enumerate(rows):
        if not any(row.values()):
            continue
        original = originals[index] if index < len(originals) else {}
        fields = {}
        for key in LIST_FIELDS[name]:
            if row.get(key) in (None, ""):
                continue
            old_field = original.get(key, {})
            if old_field.get("value") != row[key]:
                fields[key] = wrap_manual(row[key])
            else:
                fields[key] = dict(old_field)
                if row.get("accept_ocr") and fields[key].get("source") == "ai":
                    fields[key]["review"] = "accepted"
        reviewed.append(fields)
    return reviewed


def document_review_page():
    doc_id = query_id()
    if not doc_id:
        st.error("Open a document from the documents page.")
        return
    doc = load(f"/documents/{doc_id}")
    st.title(doc["file_name"])
    st.caption(f"{doc['document_type'].replace('_', ' ').title()} · {doc['status'].replace('_', ' ').title()} · "
               f"Extraction: {doc['extraction_status']}")
    fhir_button("document", doc_id, doc["status"])
    if doc["extraction_status"] == "pending":
        @st.fragment(run_every="3s")
        def refresh_extraction():
            latest = load(f"/documents/{doc_id}")
            st.info("Reading document… This page refreshes automatically.")
            if latest["extraction_status"] != "pending":
                st.rerun(scope="app")
        refresh_extraction()
    if doc.get("extraction_error"):
        st.warning(doc["extraction_error"])
    if doc.get("patient_mismatch"):
        st.warning(" · ".join(doc.get("warnings", [])) + ". Verify before submission.")
    left, right = st.columns(2)
    with left:
        try:
            content = get_bytes(f"/documents/{doc_id}/file")
            if doc["content_type"] == "application/pdf":
                st.pdf(content, height=600)
            elif doc["content_type"].startswith("image/"):
                st.image(content, use_container_width=True)
            st.download_button("Download original", content, file_name=doc["file_name"])
        except ApiError as error:
            st.error(error.message)
        with st.expander("Extracted text"):
            st.text(doc.get("text") or "No text extracted. You can enter reviewed information manually.")
    data = doc.get("data") or {}
    with right:
        patient_options = patient_choices(load_patients(), "Select patient")
        doctor_options = {"Select doctor": None}
        if can("doctor:read"):
            for doctor in load("/doctors", {"page_size": 100})["items"]:
                doctor_options[f"{doctor['full_name']} · {doctor['registration_number']}"] = doctor["id"]
        patient_ids = list(patient_options.values())
        doctor_ids = list(doctor_options.values())
        patient_index = patient_ids.index(doc.get("patient_id")) if doc.get("patient_id") in patient_ids else 0
        doctor_index = doctor_ids.index(doc.get("author_doctor_id")) if doc.get("author_doctor_id") in doctor_ids else 0
        patient_label = st.selectbox("Registered patient", list(patient_options), index=patient_index)
        doctor_label = st.selectbox("Responsible doctor", list(doctor_options), index=doctor_index)
        doc_type = st.selectbox("Document type", DOCUMENT_TYPES, index=DOCUMENT_TYPES.index(doc["document_type"]))
        edited_lists = edit_lists(data, doc_id)
        edited = st.data_editor(pd.DataFrame(field_rows(data)), use_container_width=True, hide_index=True,
                                num_rows="fixed", disabled=["field", "confidence", "evidence", "status"],
                                key=f"doc_fields_{doc_id}")
        # Copy the reviewer's values and accept/reject choices into the data; the backend marks changed
        # values as manual corrections.
        for row in edited.to_dict("records"):
            if row.get("field"):
                field = field_at(data, row["field"])
                field["value"] = cell(row.get("value"))
                if row.get("review") in {"accepted", "rejected"}:
                    field["review"] = row["review"]
        for name, rows in edited_lists.items():
            data[name] = reviewed_list(name, rows, data.get(name, []))
        if doc.get("submission_problems"):
            st.warning(" · ".join(doc["submission_problems"]))
        review = {"data": data, "document_type": doc_type, "patient_id": patient_options.get(patient_label),
                  "author_doctor_id": doctor_options.get(doctor_label)}
        if doc["status"] in {"draft", "rejected"} and can("document:write"):
            if st.button("Save Review", type="primary"):
                if run(put, f"/documents/{doc_id}", review, done="Review saved"):
                    st.rerun()
            if st.button("Submit for Approval"):
                if run(put, f"/documents/{doc_id}", review):
                    run(post, f"/documents/{doc_id}/submit", done="Submitted for approval")
                    st.rerun()
            if st.button("Retry Extraction", disabled=doc["extraction_status"] == "pending"):
                run(post, f"/documents/{doc_id}/extract", done="Extraction started")
                st.rerun()
        # OCR never approves anything: only a doctor can approve, after staff have reviewed the fields.
        if doc["status"] == "pending_approval" and can("document:approve") and user().get("doctor_id"):
            if st.button("Approve", type="primary"):
                run(post, f"/documents/{doc_id}/approve", done="Document approved")
                st.rerun()
            reason = st.text_input("Reason for returning")
            if st.button("Return for Correction") and reason:
                run(post, f"/documents/{doc_id}/reject", {"reason": reason}, done="Document returned")
                st.rerun()
        if doc["status"] in {"draft", "pending_approval", "rejected"} and can("document:write"):
            reason = st.text_input("Cancellation reason", key="cancel_reason")
            if st.button("Cancel Document") and reason:
                run(post, f"/documents/{doc_id}/cancel", {"reason": reason}, done="Document cancelled")
                st.rerun()
