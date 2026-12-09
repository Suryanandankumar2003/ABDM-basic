import streamlit as st
import pandas as pd
from api import ApiError, get, login, logout, patch, post, put
from ui import can, format_date, go, load, metric_row, paged_table, query_id, run, show_flash, user

NETWORK_DETAIL_PAGE = None
NETWORK_LIST_PAGE = None

def login_page():
    st.title("Sign in")
    st.warning("SIMULATION · Synthetic demonstration data only")
    show_flash()
    st.caption("Hospital staff use their username. Patients can sign in with their ABHA address when the portal is available.")
    reason = st.query_params.get("reason")
    if reason: st.info(reason.replace("+", " "))
    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submit = st.form_submit_button("Sign in")
    if submit:
        try:
            login(username, password)
            st.rerun()
        except ApiError as error:
            st.error(error.message)

def dashboard_page():
    st.title("Dashboard")
    result = load(lambda: get("/dashboard"))
    metric_row(result["stats"])
    if result["recent_patients"]:
        st.subheader("Recent patients")
        st.dataframe(pd.DataFrame(result["recent_patients"]), use_container_width=True, hide_index=True)
    if result["recent_activity"]:
        st.subheader("Recent activity")
        activity = [{**row, "created_at": format_date(row["created_at"])} for row in result["recent_activity"]]
        st.dataframe(pd.DataFrame(activity), use_container_width=True, hide_index=True)
    elif not result["recent_patients"]:
        st.info("No recent activity yet")

def account_page():
    st.title("My account")
    with st.form("change_password"):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password")
        if st.form_submit_button("Change password"):
            result = run(lambda: post("/auth/change-password", {"current_password": current, "new_password": new}))
            if result:
                st.session_state.auth["access_token"] = result["access_token"]
                st.success("Password changed")

    if st.button("Sign out everywhere"):
        try: logout(everywhere=True)
        except ApiError: st.session_state.clear()
        st.rerun()

def staff_page():
    st.title("Staff accounts")
    col1, col2 = st.columns(2)
    search = col1.text_input("Search username or name")
    role_filter = col2.selectbox("Role filter", ["All", "hospital_admin", "doctor", "receptionist", "health_info_staff"])
    page_number = st.session_state.get("staff_page", 1)
    params = {"q": search or None, "role": None if role_filter == "All" else role_filter, "page": page_number}
    result = load(lambda: get("/staff", params))
    rows = result["items"]
    paged_table(result, "staff")
    with st.expander("Add staff account"):
        with st.form("new_staff"):
            username = st.text_input("Username")
            full_name = st.text_input("Full name")
            password = st.text_input("Temporary password", type="password")
            role = st.selectbox("Role", ["hospital_admin", "doctor", "receptionist", "health_info_staff"])
            email = st.text_input("Email")
            phone = st.text_input("Phone")
            if st.form_submit_button("Create account"):
                created = run(lambda: post("/staff", {"username": username, "full_name": full_name,
                    "password": password, "role": role, "email": email or None, "phone": phone or None}), "Account created")
                if created: st.rerun()
    if rows:
        staff_ids = {f"{row['username']} · {row['full_name']}": row["id"] for row in rows}
        selected = st.selectbox("Edit a staff account", list(staff_ids))
        member = next(row for row in rows if row["id"] == staff_ids[selected])
        with st.form("edit_staff"):
            full_name = st.text_input("Full name", member["full_name"])
            email = st.text_input("Email", member["email"] or "")
            phone = st.text_input("Phone", member["phone"] or "")
            roles = ["hospital_admin", "doctor", "receptionist", "health_info_staff"]
            role = st.selectbox("Role", roles, index=roles.index(member["role"]), disabled=member["id"] == user()["id"])
            active = st.checkbox("Active", member["is_active"], disabled=member["id"] == user()["id"])
            new_password = st.text_input("Reset password (optional)", type="password")
            if st.form_submit_button("Save changes"):
                changes = {"full_name": full_name, "email": email or None, "phone": phone or None,
                           "role": role, "is_active": active}
                if new_password: changes["password"] = new_password
                if run(lambda: patch(f"/staff/{member['id']}", changes), "Staff account updated"): st.rerun()

def doctors_page():
    st.title("Doctors")
    search = st.text_input("Search doctor")
    page_number = st.session_state.get("doctors_page", 1)
    result = load(lambda: get("/doctors", {"q": search or None, "page": page_number}))
    rows = result["items"]
    paged_table(result, "doctors")
    users = load(lambda: get("/staff", {"role": "doctor", "page_size": 100}))["items"]
    with st.expander("Add doctor"):
        with st.form("new_doctor"):
            full_name = st.text_input("Full name")
            registration = st.text_input("Registration number")
            specialization = st.text_input("Specialization")
            qualification = st.text_input("Qualification")
            department = st.text_input("Department")
            choices = ["None"] + [f"{item['username']} · #{item['id']}" for item in users]
            linked = st.selectbox("Linked doctor login", choices)
            if st.form_submit_button("Add doctor"):
                user_id = int(linked.split("#")[-1]) if linked != "None" else None
                created = run(lambda: post("/doctors", {"full_name": full_name, "registration_number": registration,
                    "specialization": specialization or None, "qualification": qualification or None,
                    "department": department or None, "user_id": user_id}), "Doctor added")
                if created: st.rerun()
    if rows:
        labels = {f"{row['full_name']} · {row['registration_number']}": row for row in rows}
        selected = st.selectbox("Edit a doctor profile", list(labels))
        doctor = labels[selected]
        with st.form("edit_doctor"):
            full_name = st.text_input("Full name", doctor["full_name"])
            registration = st.text_input("Registration number", doctor["registration_number"])
            specialization = st.text_input("Specialization", doctor["specialization"] or "")
            qualification = st.text_input("Qualification", doctor["qualification"] or "")
            department = st.text_input("Department", doctor["department"] or "")
            choices = ["None"] + [f"{item['username']} · #{item['id']}" for item in users]
            current_index = next((index + 1 for index, item in enumerate(users) if item["id"] == doctor["user_id"]), 0)
            linked = st.selectbox("Linked doctor login", choices, index=current_index)
            active = st.checkbox("Profile active", doctor["is_active"])
            if st.form_submit_button("Save doctor"):
                user_id = int(linked.split("#")[-1]) if linked != "None" else None
                updated = run(lambda: patch(f"/doctors/{doctor['id']}", {"full_name": full_name,
                    "registration_number": registration, "specialization": specialization or None,
                    "qualification": qualification or None, "department": department or None,
                    "user_id": user_id, "is_active": active}), "Doctor profile updated")
                if updated: st.rerun()

def hospital_profile_page():
    st.title("Hospital profile")
    hospital = load(lambda: get("/hospital"))
    if not can("hospital:update"):
        st.json(hospital)
        return
    with st.form("hospital_profile"):
        fields = {"name": "Hospital name", "facility_type": "Facility type", "hfr_id": "HFR ID",
                  "abdm_hip_id": "ABDM HIP ID", "abdm_hiu_id": "ABDM HIU ID", "address": "Address",
                  "city": "City", "state": "State", "pincode": "Pincode", "phone": "Phone", "email": "Email"}
        values = {key: st.text_input(label, hospital.get(key) or "") for key, label in fields.items()}
        if st.form_submit_button("Save profile"):
            updated = run(lambda: put("/hospital", {key: value or None for key, value in values.items()}), "Hospital profile updated")
            if updated: st.rerun()

def audit_page():
    st.title("Audit log")
    cols = st.columns(4)
    action = cols[0].text_input("Action prefix")
    entity_type = cols[1].text_input("Entity type")
    entity_id = cols[2].text_input("Entity ID")
    user_id = cols[3].text_input("User ID")
    page_number = st.session_state.get("audit_page", 1)
    params = {"action": action or None, "entity_type": entity_type or None, "entity_id": entity_id or None,
              "user_id": int(user_id) if user_id.isdigit() else None, "page": page_number}
    result = load(lambda: get("/audit-logs", params))
    rows = [{**row, "created_at": format_date(row["created_at"])} for row in result["items"]]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    from ui import pager
    pager(result, "audit")

def network_page():
    st.title("Network hospitals")
    page_number = st.session_state.get("network_page", 1)
    result = load(lambda: get("/network/hospitals", {"page": page_number}))
    rows = result["items"]
    paged_table(result, "network")
    with st.expander("Add hospital"):
        with st.form("hospital_add"):
            code = st.text_input("Code")
            name = st.text_input("Name")
            city = st.text_input("City")
            admin = st.text_input("First administrator username")
            password = st.text_input("First administrator password", type="password")
            full_name = st.text_input("Administrator full name")
            if st.form_submit_button("Create hospital"):
                created = run(lambda: post("/network/hospitals", {"code": code, "name": name, "city": city or None,
                    "admin": {"username": admin, "password": password, "full_name": full_name}}), "Hospital created")
                if created: st.rerun()
    if rows and NETWORK_DETAIL_PAGE:
        choices = {f"{row['code']} · {row['name']}": row["id"] for row in rows}
        selected = st.selectbox("Open hospital details", list(choices))
        if st.button("Open selected hospital"):
            go(NETWORK_DETAIL_PAGE, id=choices[selected])

def network_hospital_page():
    st.title("Network hospital details")
    hospital_id = query_id()
    if not hospital_id:
        st.error("Select a hospital from the network list")
        return
    hospital = load(lambda: get(f"/network/hospitals/{hospital_id}"))
    if st.button("Back to network hospitals"):
        go(NETWORK_LIST_PAGE)
    st.json(hospital["stats"])
    with st.form(f"hospital_edit_{hospital_id}"):
        values = {"name": st.text_input("Hospital name", hospital["name"]),
                  "city": st.text_input("City", hospital["city"] or ""),
                  "state": st.text_input("State", hospital["state"] or ""),
                  "address": st.text_input("Address", hospital["address"] or ""),
                  "facility_type": st.text_input("Facility type", hospital["facility_type"] or ""),
                  "hfr_id": st.text_input("HFR ID", hospital["hfr_id"] or ""),
                  "abdm_hip_id": st.text_input("ABDM HIP ID", hospital["abdm_hip_id"] or ""),
                  "abdm_hiu_id": st.text_input("ABDM HIU ID", hospital["abdm_hiu_id"] or ""),
                  "phone": st.text_input("Phone", hospital["phone"] or ""),
                  "email": st.text_input("Email", hospital["email"] or "")}
        active = st.checkbox("Hospital active", hospital["is_active"])
        if st.form_submit_button("Save hospital"):
            values["is_active"] = active
            updated = run(lambda: patch(f"/network/hospitals/{hospital_id}",
                                       {key: value or None if isinstance(value, str) else value for key, value in values.items()}), "Hospital updated")
            if updated: st.rerun()

    staff_result = load(lambda: get(f"/network/hospitals/{hospital_id}/staff", {"page": st.session_state.get("network_staff_page", 1)}))
    members = staff_result["items"]
    st.subheader("Staff accounts")
    paged_table(staff_result, "network_staff")
    with st.expander("Add staff account"):
        with st.form(f"network_staff_add_{hospital_id}"):
            username = st.text_input("Username")
            full_name = st.text_input("Full name")
            password = st.text_input("Temporary password", type="password")
            role = st.selectbox("Role", ["hospital_admin", "doctor", "receptionist", "health_info_staff"])
            if st.form_submit_button("Create staff"):
                created = run(lambda: post(f"/network/hospitals/{hospital_id}/staff", {"username": username,
                    "full_name": full_name, "password": password, "role": role}), "Staff account created")
                if created: st.rerun()
    if members:
        labels = {f"{member['username']} · #{member['id']}": member for member in members}
        selected = st.selectbox("Edit staff member", list(labels))
        member = labels[selected]
        with st.form(f"network_staff_edit_{hospital_id}"):
            full_name = st.text_input("Full name", member["full_name"])
            roles = ["hospital_admin", "doctor", "receptionist", "health_info_staff"]
            role = st.selectbox("Role", roles, index=roles.index(member["role"]))
            active = st.checkbox("Account active", member["is_active"])
            password = st.text_input("Reset password (optional)", type="password")
            if st.form_submit_button("Save staff"):
                changes = {"full_name": full_name, "role": role, "is_active": active}
                if password: changes["password"] = password
                updated = run(lambda: patch(f"/network/staff/{member['id']}", changes), "Staff account updated")
                if updated: st.rerun()
