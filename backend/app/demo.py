from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Doctor, Hospital, Patient, Role, User
from app.security import ROLE_NAMES, hash_password

DEMO_HOSPITALS = [
    {"code": "CGH", "name": "City General Hospital", "city": "Mumbai", "state": "Maharashtra", "hip": "SIM_HIP_CGH", "hiu": "SIM_HIU_CGH",
     "staff": [("admin", "hospital_admin", "Hospital Administrator"), ("dr.mehta", "doctor", "Dr. Mehta"), ("dr.rao", "doctor", "Dr. Rao"), ("reception", "receptionist", "Reception Staff"), ("hims", "health_info_staff", "Health Information Staff")],
     "doctors": [("dr.mehta", "MH-MED-1001", "General Medicine"), ("dr.rao", "MH-MED-1002", "Cardiology")]},
    {"code": "GVH", "name": "Green Valley Multispeciality Hospital", "city": "Bengaluru", "state": "Karnataka", "hip": "SIM_HIP_GVH", "hiu": "SIM_HIU_GVH",
     "staff": [("gvh.admin", "hospital_admin", "GVH Administrator"), ("gvh.shetty", "doctor", "Dr. Shetty"), ("gvh.kulkarni", "doctor", "Dr. Kulkarni"), ("gvh.reception", "receptionist", "GVH Reception"), ("gvh.hims", "health_info_staff", "GVH Health Information Staff")],
     "doctors": [("gvh.shetty", "KA-MED-2001", "Cardiology"), ("gvh.kulkarni", "KA-MED-2002", "Endocrinology")]},
    {"code": "RMC", "name": "Riverside Medical Centre", "city": "New Delhi", "state": "Delhi", "hip": "SIM_HIP_RMC", "hiu": "SIM_HIU_RMC",
     "staff": [("rmc.admin", "hospital_admin", "RMC Administrator"), ("rmc.malhotra", "doctor", "Dr. Malhotra"), ("rmc.sheikh", "doctor", "Dr. Sheikh"), ("rmc.reception", "receptionist", "RMC Reception"), ("rmc.hims", "health_info_staff", "RMC Health Information Staff")],
     "doctors": [("rmc.malhotra", "DL-MED-3001", "General Medicine"), ("rmc.sheikh", "DL-MED-3002", "Pulmonology")]}
]

# name, gender, date of birth, mobile, ABHA address, ABHA number, hospitals where registered
DEMO_PATIENTS = [
    ("Surya Prakash", "M", date(1990, 5, 14), "9999000001", "surya@abdm", "91100000000001", ["CGH", "GVH", "RMC"]),
    ("Ramesh Kumar", "M", date(1978, 4, 12), "9999000002", "ramesh.kumar@abdm", "91100000000002", ["CGH", "GVH"]),
    ("Sita Devi", "F", date(1985, 9, 3), "9999000003", "sita.devi@abdm", "91100000000003", ["CGH", "RMC"]),
    ("Arjun Singh", "M", date(2012, 1, 25), "9999000004", "arjun.singh@abdm", "91100000000004", ["CGH"]),
    ("Meera Nair", "F", date(1972, 11, 2), "9999000005", "meera.nair@abdm", "91100000000005", ["GVH", "RMC"]),
    ("Farhan Ali", "M", date(1965, 7, 19), "9999000006", "farhan.ali@abdm", "91100000000006", ["GVH"]),
    ("Lakshmi Iyer", "F", date(1958, 3, 8), "9999000007", "lakshmi.iyer@abdm", "91100000000007", ["RMC"]),
]


def seed_roles(db: Session) -> None:
    for code, name in ROLE_NAMES.items():
        if not db.scalar(select(Role).where(Role.code == code)):
            db.add(Role(code=code, name=name, description="System role"))
    db.flush()


def seed_demo(db: Session) -> None:
    seed_roles(db)
    for item in DEMO_HOSPITALS:
        hospital = db.scalar(select(Hospital).where(Hospital.code == item["code"]))
        if not hospital:
            hospital = Hospital(code=item["code"], name=item["name"], city=item["city"], state=item["state"],
                                abdm_hip_id=item["hip"], abdm_hiu_id=item["hiu"])
            db.add(hospital)
            db.flush()
        for username, role_code, full_name in item["staff"]:
            user = db.scalar(select(User).where(User.username == username))
            if not user:
                role = db.scalar(select(Role).where(Role.code == role_code))
                password = settings.admin_password if username == settings.admin_username else "Demo@1234"
                user = User(hospital_id=hospital.id, role_id=role.id, username=username.lower(),
                            password_hash=hash_password(password), full_name=full_name, is_active=True)
                db.add(user)
                db.flush()
        for username, registration, specialty in item["doctors"]:
            user = db.scalar(select(User).where(User.username == username))
            if not db.scalar(select(Doctor).where(Doctor.user_id == user.id)):
                db.add(Doctor(hospital_id=hospital.id, user_id=user.id, full_name=user.full_name,
                              registration_number=registration, specialization=specialty,
                              qualification="MBBS, MD", department=specialty))
    db.flush()
    for name, gender, birth_date, mobile, abha_address, abha_number, hospital_codes in DEMO_PATIENTS:
        for code in hospital_codes:
            hospital = db.scalar(select(Hospital).where(Hospital.code == code))
            if db.scalar(select(Patient.id).where(Patient.hospital_id == hospital.id,
                                                  Patient.abha_address == abha_address)):
                continue
            admin = db.scalar(select(User).where(User.hospital_id == hospital.id, User.username.like("%admin")))
            patient = Patient(hospital_id=hospital.id, patient_code="pending", full_name=name,
                              date_of_birth=birth_date, year_of_birth=birth_date.year, gender=gender,
                              mobile=mobile, abha_address=abha_address, abha_number=abha_number,
                              registered_by_id=admin.id)
            db.add(patient)
            db.flush()
            patient.patient_code = f"{hospital.code}-{patient.id:06d}"
    if settings.portal_password:
        # Patient portal accounts sign in with their ABHA address as the username.
        role = db.scalar(select(Role).where(Role.code == "patient"))
        for name, gender, birth_date, mobile, abha_address, abha_number, hospital_codes in DEMO_PATIENTS:
            if not db.scalar(select(User.id).where(User.username == abha_address)):
                db.add(User(hospital_id=None, role_id=role.id, username=abha_address, full_name=name,
                            password_hash=hash_password(settings.portal_password)))
