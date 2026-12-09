import argparse
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from app.config import settings
from app.database import SessionLocal, engine
from app.demo import seed_demo, seed_roles
from app.models import Hospital, Role, User
from app.security import hash_password

def run_migrations() -> None:
    config = Config("alembic.ini")
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    if "users" in tables and "alembic_version" not in tables:
        command.stamp(config, "44e6a60bc9bf")
    command.upgrade(config, "head")

def initialize(demo: bool = False) -> None:
    if not settings.admin_password or settings.admin_password.lower().startswith("change-me"):
        raise SystemExit("Set a strong ADMIN_PASSWORD in backend/.env before initializing")
    run_migrations()
    with SessionLocal() as db:
        seed_roles(db)
        hospital = db.scalar(select(Hospital).where(Hospital.code == settings.hospital_code.upper()))
        if not hospital:
            hospital = Hospital(code=settings.hospital_code.upper(), name=settings.hospital_name,
                                abdm_hip_id=f"SIM_HIP_{settings.hospital_code.upper()}",
                                abdm_hiu_id=f"SIM_HIU_{settings.hospital_code.upper()}")
            db.add(hospital)
            db.flush()
        admin = db.scalar(select(User).where(User.username == settings.admin_username.lower()))
        if not admin:
            role = db.scalar(select(Role).where(Role.code == "hospital_admin"))
            db.add(User(hospital_id=hospital.id, role_id=role.id, username=settings.admin_username.lower(),
                        password_hash=hash_password(settings.admin_password), full_name="Hospital Administrator"))
        if demo:
            seed_demo(db)
        db.commit()
    print("Database is ready" + (" with synthetic demo data" if demo else ""))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="seed the three synthetic demo hospitals")
    initialize(parser.parse_args().demo)
