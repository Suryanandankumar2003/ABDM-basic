import re
import streamlit as st
import hospital_pages as hospital_pages_module
import clinical_pages as clinical_pages_module
import records_pages as records_pages_module
from api import ApiError, logout, refresh_user
from hospital_pages import (account_page, audit_page, dashboard_page, doctors_page,
                            hospital_profile_page, login_page, network_hospital_page,
                            network_page, staff_page)
from clinical_pages import (consultation_page, consultations_page, patient_history_page,
                            patient_page, patient_register_page, patients_page,
                            prescription_page, prescriptions_page)
from records_pages import documents_page, document_review_page, fhir_records_page, fhir_record_page
from abdm_pages import (hip_page, hiu_new_page, hiu_requests_page, hiu_records_page,
                        portal_records_page, portal_consents_page)
from ui import can, show_flash, user

version = tuple(int(part) for part in re.match(r"^(\d+)\.(\d+)", st.__version__).groups())
if version < (1, 57):
    st.error("This app requires Streamlit 1.57 or newer. Upgrade with: python -m pip install -U streamlit")
    st.stop()

st.set_page_config(page_title="ABDM Hospital Platform", layout="wide")
st.title("ABDM Hospital Platform")

if not st.session_state.get("auth", {}).get("access_token"):
    sign_in = st.Page(login_page, title="Sign in", icon=":material/login:", url_path="sign-in")
    st.navigation([sign_in], position="hidden").run()
    st.stop()

try:
    current_user = refresh_user()
except ApiError as error:
    st.session_state.clear()
    st.session_state["flash_message"] = "Your session ended. Please sign in again."
    st.warning(error.message)
    st.rerun()

show_flash()
st.sidebar.title("ABDM Hospital")
st.sidebar.caption("SIMULATION · Synthetic data")
st.sidebar.write(f"{current_user['full_name']} · {current_user['role_name']}")
if current_user["hospital_name"]:
    st.sidebar.caption(current_user["hospital_name"])

MENU = [
    ("", "dashboard:view", dashboard_page, "Dashboard", ":material/dashboard:", "Hospital overview"),
    ("Clinical", "patient:read", patients_page, "Patients", ":material/personal_injury:", "Search and manage patients"),
    ("Clinical", "patient:create", patient_register_page, "Register patient", ":material/person_add:", "Register a synthetic patient"),
    ("Clinical", "clinical:read", consultations_page, "Consultations", ":material/stethoscope:", "Review clinical consultations"),
    ("Clinical", "clinical:read", prescriptions_page, "Prescriptions", ":material/medication:", "Review prescriptions"),
    ("Clinical", "document:read", documents_page, "Documents", ":material/description:", "Upload and review clinical documents"),
    ("Clinical", "fhir:read", fhir_records_page, "FHIR records", ":material/data_object:", "View generated FHIR documents"),
    ("ABDM", "hip:read", hip_page, "ABDM HIP", ":material/share:", "Link and share validated records"),
    ("ABDM", "hiu:request", hiu_new_page, "New HIU request", ":material/add_circle:", "Request records with patient consent"),
    ("ABDM", "hiu:read", hiu_requests_page, "HIU requests", ":material/approval:", "Track consent and transfers"),
    ("ABDM", "hiu:records", hiu_records_page, "Received records", ":material/folder_shared:", "Review received health records"),
    ("", "portal:view", portal_records_page, "My records", ":material/clinical_notes:", "Your verified records"),
    ("", "portal:view", portal_consents_page, "My consents", ":material/fact_check:", "Decide on sharing requests"),
    ("Administration", "staff:read", staff_page, "Staff", ":material/group:", "Manage staff accounts"),
    ("Administration", "doctor:read", doctors_page, "Doctors", ":material/medical_services:", "Manage doctor profiles"),
    ("Administration", "hospital:read", hospital_profile_page, "Hospital profile", ":material/local_hospital:", "View hospital details"),
    ("Administration", "audit:read", audit_page, "Audit log", ":material/history:", "Review changes"),
    ("Administration", "network:manage", network_page, "Network hospitals", ":material/domain:", "Manage the hospital network"),
    ("Account", None, account_page, "My account", ":material/manage_accounts:", "Password and sessions"),
]

pages_by_section = {}
for section, permission, function, title, icon, help_text in MENU:
    if can(permission):
        pages_by_section.setdefault(section, []).append(
            st.Page(function, title=title, icon=icon, help=help_text, url_path=title.lower().replace(" ", "-")))
if can("network:manage"):
    hospital_pages_module.NETWORK_LIST_PAGE = next(page for group in pages_by_section.values()
                                                   for page in group if page.title == "Network hospitals")
    hospital_pages_module.NETWORK_DETAIL_PAGE = st.Page(network_hospital_page, title="Hospital details",
                                                          url_path="network-hospital", visibility="hidden")
    pages_by_section.setdefault("Administration", []).append(hospital_pages_module.NETWORK_DETAIL_PAGE)
clinical_pages_module.REGISTER_PAGE = st.Page(patient_register_page, title="Patient registration", url_path="patient-register", visibility="hidden")
clinical_pages_module.PATIENT_DETAIL_PAGE = st.Page(patient_page, title="Patient profile", url_path="patient", visibility="hidden")
clinical_pages_module.HISTORY_PAGE = st.Page(patient_history_page, title="Medical history", url_path="patient-history", visibility="hidden")
clinical_pages_module.CONSULTATION_DETAIL_PAGE = st.Page(consultation_page, title="Consultation", url_path="consultation", visibility="hidden")
clinical_pages_module.PRESCRIPTION_DETAIL_PAGE = st.Page(prescription_page, title="Prescription", url_path="prescription", visibility="hidden")
records_pages_module.REVIEW_PAGE = st.Page(document_review_page, title="Document review", url_path="document-review", visibility="hidden")
records_pages_module.FHIR_DETAIL_PAGE = st.Page(fhir_record_page, title="FHIR record", url_path="fhir-record", visibility="hidden")
hidden_pages = [clinical_pages_module.PATIENT_DETAIL_PAGE, clinical_pages_module.REGISTER_PAGE,
                clinical_pages_module.HISTORY_PAGE, clinical_pages_module.CONSULTATION_DETAIL_PAGE,
                clinical_pages_module.PRESCRIPTION_DETAIL_PAGE]
hidden_pages.append(records_pages_module.REVIEW_PAGE)
hidden_pages.append(records_pages_module.FHIR_DETAIL_PAGE)
for hidden_page in hidden_pages:
    pages_by_section.setdefault("Clinical", []).append(hidden_page)
pages = pages_by_section

page = st.navigation(pages, position="sidebar")
if st.sidebar.button("Sign out"):
    try:
        logout()
    except ApiError:
        st.session_state.clear()
    st.rerun()
page.run()
