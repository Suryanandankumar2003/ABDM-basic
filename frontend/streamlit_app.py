"""Streamlit entry point: sign-in, the sidebar menu (filtered by permissions) and page navigation.

Run with: streamlit run streamlit_app.py
"""
import re
import streamlit as st
from abdm_pages import (hip_page, hiu_new_page, hiu_records_page, hiu_requests_page, portal_consents_page,
                        portal_records_page)
from api import ApiError, logout, refresh_user
from clinical_pages import (consultation_page, consultations_page, patient_history_page, patient_page,
                            patient_register_page, patients_page, prescription_page, prescriptions_page)
from hospital_pages import (account_page, audit_page, dashboard_page, doctors_page, hospital_profile_page, login_page,
                            network_hospital_page, network_page, staff_page)
from records_pages import document_review_page, documents_page, fhir_record_page, fhir_records_page
from ui import can, register_page, show_flash

version = re.match(r"^(\d+)\.(\d+)", st.__version__)
if (int(version.group(1)), int(version.group(2))) < (1, 57):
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

# Sidebar menu: (section, permission needed, page function, title, icon, help text)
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
# Detail pages that are opened from other pages (not shown in the menu): (section, permission, function, title, URL)
HIDDEN_PAGES = [
    ("Administration", "network:manage", network_hospital_page, "Hospital details", "network-hospital"),
    ("Clinical", None, patient_page, "Patient profile", "patient"),
    ("Clinical", None, patient_register_page, "Patient registration", "patient-register"),
    ("Clinical", None, patient_history_page, "Medical history", "patient-history"),
    ("Clinical", None, consultation_page, "Consultation", "consultation"),
    ("Clinical", None, prescription_page, "Prescription", "prescription"),
    ("Clinical", None, document_review_page, "Document review", "document-review"),
    ("Clinical", None, fhir_record_page, "FHIR record", "fhir-record"),
]

st.session_state["page_registry"] = {}  # rebuilt on every run; ui.go() looks pages up here
pages_by_section = {}
for section, permission, function, title, icon, help_text in MENU:
    if can(permission):
        url_path = title.lower().replace(" ", "-")
        page = st.Page(function, title=title, icon=icon, help=help_text, url_path=url_path)
        register_page(url_path, page)
        pages_by_section.setdefault(section, []).append(page)
for section, permission, function, title, url_path in HIDDEN_PAGES:
    if can(permission):
        page = st.Page(function, title=title, url_path=url_path, visibility="hidden")
        register_page(url_path, page)
        pages_by_section.setdefault(section, []).append(page)

page = st.navigation(pages_by_section, position="sidebar")
if st.sidebar.button("Sign out"):
    try:
        logout()
    except ApiError:
        st.session_state.clear()
    st.rerun()
page.run()
