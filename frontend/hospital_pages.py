"""Sign-in, dashboard, account, staff, doctors, hospital profile, audit log and network administration pages."""
import streamlit as st
from api import ApiError, get, login, logout, patch, post, put
from ui import (can, current_page, format_date, go, has_page, load, metric_row, paged_table, pager, query_id, run,
                show_flash, table, user, with_formatted_date)

STAFF_ROLES = ["hospital_admin", "doctor", "receptionist", "health_info_staff"]


def login_page():
    st.title("Sign in")
    st.warning("SIMULATION · Synthetic demonstration data only")
    show_flash()
    st.caption("Hospital staff use their username. Patients can sign in with their ABHA address when the portal is available.")
    reason = st.query_params.get("reason")
    if reason:
        st.info(reason.replace("+", " "))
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
    result = load("/dashboard")
    metric_row(result["stats"])
    if result["recent_patients"]:
        st.subheader("Recent patients")
        table(result["recent_patients"])
    if result["recent_activity"]:
        st.subheader("Recent activity")
        table(with_formatted_date(result["recent_activity"], "created_at"))
    elif not result["recent_patients"]:
        st.info("No recent activity yet")


def account_page():
    st.title("My account")
    with st.form("change_password"):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password")
        if st.form_submit_button("Change password"):
            result = run(post, "/auth/change-password", {"current_password": current, "new_password": new})
            if result:
                # Changing the password ends other sessions; this session continues with a new token.
                st.session_state.auth["access_token"] = result["access_token"]
                st.success("Password changed")
    if st.button("Sign out everywhere"):
        try:
            logout(everywhere=True)
        except ApiError:
            st.session_state.clear()
        st.rerun()


def staff_page():
    st.title("Staff accounts")
    col1, col2 = st.columns(2)
    search = col1.text_input("Search username or name")
    role_filter = col2.selectbox("Role filter", ["All"] + STAFF_ROLES)
    params = {"q": search or None, "role": None if role_filter == "All" else role_filter, "page": current_page("staff")}
    result = load("/staff", params)
    rows = result["items"]
    paged_table(result, "staff")
    with st.expander("Add staff account"):
        with st.form("new_staff"):
            username = st.text_input("Username")
            full_name = st.text_input("Full name")
            password = st.text_input("Temporary password", type="password")
            role = st.selectbox("Role", STAFF_ROLES)
            email = st.text_input("Email")
            phone = st.text_input("Phone")
            if st.form_submit_button("Create account"):
                data = {"username": username, "full_name": full_name, "password": password, "role": role,
                        "email": email or None, "phone": phone or None}
                if run(post, "/staff", data, done="Account created"):
                    st.rerun()
    if not rows:
        return
    members = {f"{row['username']} · {row['full_name']}": row for row in rows}
    member = members[st.selectbox("Edit a staff account", list(members))]
    is_me = member["id"] == user()["id"]  # you cannot change your own role or deactivate yourself
    with st.form("edit_staff"):
        full_name = st.text_input("Full name", member["full_name"])
        email = st.text_input("Email", member["email"] or "")
        phone = st.text_input("Phone", member["phone"] or "")
        role = st.selectbox("Role", STAFF_ROLES, index=STAFF_ROLES.index(member["role"]), disabled=is_me)
        active = st.checkbox("Active", member["is_active"], disabled=is_me)
        new_password = st.text_input("Reset password (optional)", type="password")
        if st.form_submit_button("Save changes"):
            changes = {"full_name": full_name, "email": email or None, "phone": phone or None, "role": role,
                       "is_active": active}
            if new_password:
                changes["password"] = new_password
            if run(patch, f"/staff/{member['id']}", changes, done="Staff account updated"):
                st.rerun()


def login_choices(users: list[dict]) -> list[str]:
    return ["None"] + [f"{item['username']} · #{item['id']}" for item in users]


def chosen_user_id(choice: str) -> int | None:
    """'dr.rao · #12' -> 12"""
    if choice == "None":
        return None
    return int(choice.split("#")[-1])


def doctors_page():
    st.title("Doctors")
    search = st.text_input("Search doctor")
    result = load("/doctors", {"q": search or None, "page": current_page("doctors")})
    rows = result["items"]
    paged_table(result, "doctors")
    users = load("/staff", {"role": "doctor", "page_size": 100})["items"]
    with st.expander("Add doctor"):
        with st.form("new_doctor"):
            full_name = st.text_input("Full name")
            registration = st.text_input("Registration number")
            specialization = st.text_input("Specialization")
            qualification = st.text_input("Qualification")
            department = st.text_input("Department")
            linked = st.selectbox("Linked doctor login", login_choices(users))
            if st.form_submit_button("Add doctor"):
                data = {"full_name": full_name, "registration_number": registration,
                        "specialization": specialization or None, "qualification": qualification or None,
                        "department": department or None, "user_id": chosen_user_id(linked)}
                if run(post, "/doctors", data, done="Doctor added"):
                    st.rerun()
    if not rows:
        return
    doctors = {f"{row['full_name']} · {row['registration_number']}": row for row in rows}
    doctor = doctors[st.selectbox("Edit a doctor profile", list(doctors))]
    linked_index = 0
    for index, item in enumerate(users):
        if item["id"] == doctor["user_id"]:
            linked_index = index + 1  # +1 because "None" is the first choice
            break
    with st.form("edit_doctor"):
        full_name = st.text_input("Full name", doctor["full_name"])
        registration = st.text_input("Registration number", doctor["registration_number"])
        specialization = st.text_input("Specialization", doctor["specialization"] or "")
        qualification = st.text_input("Qualification", doctor["qualification"] or "")
        department = st.text_input("Department", doctor["department"] or "")
        linked = st.selectbox("Linked doctor login", login_choices(users), index=linked_index)
        active = st.checkbox("Profile active", doctor["is_active"])
        if st.form_submit_button("Save doctor"):
            data = {"full_name": full_name, "registration_number": registration,
                    "specialization": specialization or None, "qualification": qualification or None,
                    "department": department or None, "user_id": chosen_user_id(linked), "is_active": active}
            if run(patch, f"/doctors/{doctor['id']}", data, done="Doctor profile updated"):
                st.rerun()


def hospital_profile_page():
    st.title("Hospital profile")
    hospital = load("/hospital")
    if not can("hospital:update"):
        st.json(hospital)
        return
    fields = {"name": "Hospital name", "facility_type": "Facility type", "hfr_id": "HFR ID",
              "abdm_hip_id": "ABDM HIP ID", "abdm_hiu_id": "ABDM HIU ID", "address": "Address", "city": "City",
              "state": "State", "pincode": "Pincode", "phone": "Phone", "email": "Email"}
    with st.form("hospital_profile"):
        values = {}
        for key, label in fields.items():
            values[key] = st.text_input(label, hospital.get(key) or "")
        if st.form_submit_button("Save profile"):
            data = {key: value or None for key, value in values.items()}
            if run(put, "/hospital", data, done="Hospital profile updated"):
                st.rerun()


def audit_page():
    st.title("Audit log")
    cols = st.columns(4)
    action = cols[0].text_input("Action prefix")
    entity_type = cols[1].text_input("Entity type")
    entity_id = cols[2].text_input("Entity ID")
    user_id = cols[3].text_input("User ID")
    params = {"action": action or None, "entity_type": entity_type or None, "entity_id": entity_id or None,
              "user_id": int(user_id) if user_id.isdigit() else None, "page": current_page("audit")}
    result = load("/audit-logs", params)
    table(with_formatted_date(result["items"], "created_at"))
    pager(result, "audit")


def network_page():
    st.title("Network hospitals")
    result = load("/network/hospitals", {"page": current_page("network")})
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
                data = {"code": code, "name": name, "city": city or None,
                        "admin": {"username": admin, "password": password, "full_name": full_name}}
                if run(post, "/network/hospitals", data, done="Hospital created"):
                    st.rerun()
    if rows and has_page("network-hospital"):
        choices = {f"{row['code']} · {row['name']}": row["id"] for row in rows}
        selected = st.selectbox("Open hospital details", list(choices))
        if st.button("Open selected hospital"):
            go("network-hospital", id=choices[selected])


def network_hospital_page():
    st.title("Network hospital details")
    hospital_id = query_id()
    if not hospital_id:
        st.error("Select a hospital from the network list")
        return
    hospital = load(f"/network/hospitals/{hospital_id}")
    if st.button("Back to network hospitals"):
        go("network-hospitals")
    st.json(hospital["stats"])
    fields = {"name": "Hospital name", "city": "City", "state": "State", "address": "Address",
              "facility_type": "Facility type", "hfr_id": "HFR ID", "abdm_hip_id": "ABDM HIP ID",
              "abdm_hiu_id": "ABDM HIU ID", "phone": "Phone", "email": "Email"}
    with st.form(f"hospital_edit_{hospital_id}"):
        values = {}
        for key, label in fields.items():
            values[key] = st.text_input(label, hospital[key] or "")
        active = st.checkbox("Hospital active", hospital["is_active"])
        if st.form_submit_button("Save hospital"):
            data = {key: value or None for key, value in values.items()}
            data["is_active"] = active
            if run(patch, f"/network/hospitals/{hospital_id}", data, done="Hospital updated"):
                st.rerun()

    staff_result = load(f"/network/hospitals/{hospital_id}/staff", {"page": current_page("network_staff")})
    members = staff_result["items"]
    st.subheader("Staff accounts")
    paged_table(staff_result, "network_staff")
    with st.expander("Add staff account"):
        with st.form(f"network_staff_add_{hospital_id}"):
            username = st.text_input("Username")
            full_name = st.text_input("Full name")
            password = st.text_input("Temporary password", type="password")
            role = st.selectbox("Role", STAFF_ROLES)
            if st.form_submit_button("Create staff"):
                data = {"username": username, "full_name": full_name, "password": password, "role": role}
                if run(post, f"/network/hospitals/{hospital_id}/staff", data, done="Staff account created"):
                    st.rerun()
    if not members:
        return
    choices = {f"{member['username']} · #{member['id']}": member for member in members}
    member = choices[st.selectbox("Edit staff member", list(choices))]
    with st.form(f"network_staff_edit_{hospital_id}"):
        full_name = st.text_input("Full name", member["full_name"])
        role = st.selectbox("Role", STAFF_ROLES, index=STAFF_ROLES.index(member["role"]))
        active = st.checkbox("Account active", member["is_active"])
        password = st.text_input("Reset password (optional)", type="password")
        if st.form_submit_button("Save staff"):
            changes = {"full_name": full_name, "role": role, "is_active": active}
            if password:
                changes["password"] = password
            if run(patch, f"/network/staff/{member['id']}", changes, done="Staff account updated"):
                st.rerun()
