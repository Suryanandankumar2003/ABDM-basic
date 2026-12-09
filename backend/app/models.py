from datetime import date, datetime, timezone
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship
from app.database import Base

def utcnow() -> datetime:
    """Current UTC time without tzinfo, which is how every time is stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_today() -> date:
    return utcnow().date()


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    hfr_id: Mapped[str | None] = mapped_column(String(50), unique=True)
    abdm_hip_id: Mapped[str | None] = mapped_column(String(50), unique=True, index=True)
    abdm_hiu_id: Mapped[str | None] = mapped_column(String(50), unique=True, index=True)
    facility_type: Mapped[str | None] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(6))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    users: Mapped[list["User"]] = relationship(back_populates="hospital")


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(300), default="")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), index=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    hospital: Mapped[Hospital | None] = relationship(back_populates="users")
    role: Mapped[Role] = relationship(lazy="joined")
    @property
    def role_code(self) -> str:
        return self.role.code
    @property
    def role_name(self) -> str:
        return self.role.name


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


class LoginFailure(Base):
    __tablename__ = "login_failures"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), index=True)
    ip_address: Mapped[str] = mapped_column(String(80), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (UniqueConstraint("hospital_id", "registration_number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    registration_number: Mapped[str] = mapped_column(String(100))
    hpr_id: Mapped[str | None] = mapped_column(String(100))
    specialization: Mapped[str | None] = mapped_column(String(120))
    qualification: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    user: Mapped[User | None] = relationship()
    @property
    def username(self) -> str | None:
        return self.user.username if self.user else None


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(50), index=True)
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user: Mapped[User | None] = relationship()
    @property
    def user_name(self) -> str:
        return self.user.username if self.user else "system"


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (UniqueConstraint("hospital_id", "abha_number"), UniqueConstraint("hospital_id", "abha_address"))
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    year_of_birth: Mapped[int] = mapped_column(Integer)
    gender: Mapped[str] = mapped_column(String(1))
    mobile: Mapped[str] = mapped_column(String(10), index=True)
    email: Mapped[str | None] = mapped_column(String(200))
    address_line: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(6))
    abha_number: Mapped[str | None] = mapped_column(String(14))
    abha_address: Mapped[str | None] = mapped_column(String(100))
    abha_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    abha_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    abha_verified_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    abha_verification_method: Mapped[str | None] = mapped_column(String(50))
    emergency_contact_name: Mapped[str | None] = mapped_column(String(200))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(10))
    emergency_contact_relation: Mapped[str | None] = mapped_column(String(50))
    registered_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    registered_by: Mapped[User] = relationship(foreign_keys=[registered_by_id])
    abha_verified_by: Mapped[User | None] = relationship(foreign_keys=[abha_verified_by_id])
    @property
    def registered_by_name(self) -> str | None:
        return self.registered_by.full_name if self.registered_by else None
    @property
    def abha_verified_by_name(self) -> str | None:
        return self.abha_verified_by.full_name if self.abha_verified_by else None


class ClinicalRecord:
    """Workflow columns shared by consultations, prescriptions and documents.

    SQLAlchemy needs @declared_attr for relationships defined in a shared (mixin) class,
    because each table gets its own copy of the relationship.
    """
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    status_reason: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    @declared_attr
    def created_by(cls) -> Mapped[User]:
        return relationship(foreign_keys=[cls.created_by_id])
    @declared_attr
    def approved_by(cls) -> Mapped[User | None]:
        return relationship(foreign_keys=[cls.approved_by_id])
    @property
    def created_by_name(self) -> str | None:
        return self.created_by.full_name if self.created_by else None
    @property
    def approved_by_name(self) -> str | None:
        return self.approved_by.full_name if self.approved_by else None


class Encounter(ClinicalRecord, Base):
    __tablename__ = "encounters"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    visit_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    chief_complaint: Mapped[str | None] = mapped_column(Text)
    history_present_illness: Mapped[str | None] = mapped_column(Text)
    clinical_findings: Mapped[str | None] = mapped_column(Text)
    vitals: Mapped[dict] = mapped_column(JSON, default=dict)
    treatment_plan: Mapped[str | None] = mapped_column(Text)
    follow_up_instructions: Mapped[str | None] = mapped_column(Text)
    follow_up_date: Mapped[date | None] = mapped_column(Date)
    doctor_notes: Mapped[str | None] = mapped_column(Text)
    patient: Mapped[Patient] = relationship()
    doctor: Mapped[Doctor] = relationship()
    conditions: Mapped[list["Condition"]] = relationship(back_populates="encounter", cascade="all, delete-orphan", order_by="Condition.id")
    prescriptions: Mapped[list["Prescription"]] = relationship(back_populates="encounter")


class Condition(Base):
    __tablename__ = "conditions"
    id: Mapped[int] = mapped_column(primary_key=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    display: Mapped[str] = mapped_column(String(300))
    code: Mapped[str | None] = mapped_column(String(10))
    clinical_status: Mapped[str] = mapped_column(String(20), default="active")
    verification_status: Mapped[str] = mapped_column(String(20), default="provisional")
    onset_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    encounter: Mapped[Encounter] = relationship(back_populates="conditions")


class Prescription(ClinicalRecord, Base):
    __tablename__ = "prescriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[int] = mapped_column(ForeignKey("encounters.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    prescription_date: Mapped[date] = mapped_column(Date, default=utc_today)
    notes: Mapped[str | None] = mapped_column(Text)
    patient: Mapped[Patient] = relationship()
    encounter: Mapped[Encounter] = relationship(back_populates="prescriptions")
    doctor: Mapped[Doctor] = relationship()
    items: Mapped[list["PrescriptionItem"]] = relationship(back_populates="prescription", cascade="all, delete-orphan", order_by="PrescriptionItem.id")


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    prescription_id: Mapped[int] = mapped_column(ForeignKey("prescriptions.id"), index=True)
    medicine_name: Mapped[str] = mapped_column(String(200))
    dosage: Mapped[str] = mapped_column(String(100))
    route: Mapped[str] = mapped_column(String(30))
    frequency: Mapped[str] = mapped_column(String(30))
    duration_days: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int | None] = mapped_column(Integer)
    instructions: Mapped[str | None] = mapped_column(String(300))
    prescription: Mapped[Prescription] = relationship(back_populates="items")


class ClinicalDocument(ClinicalRecord, Base):
    __tablename__ = "clinical_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"), index=True)
    author_doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctors.id"))
    approved_by_doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctors.id"))
    document_type: Mapped[str] = mapped_column(String(30), default="other")
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(Integer)
    storage_name: Mapped[str] = mapped_column(String(100), unique=True)
    text: Mapped[str | None] = mapped_column(Text)
    extraction_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    extraction_error: Mapped[str | None] = mapped_column(String(500))
    ai_model: Mapped[str | None] = mapped_column(String(100))
    ai_output: Mapped[dict | None] = mapped_column(JSON)
    data: Mapped[dict | None] = mapped_column(JSON)
    patient: Mapped[Patient | None] = relationship()
    author_doctor: Mapped[Doctor | None] = relationship(foreign_keys=[author_doctor_id])
    approved_by_doctor: Mapped[Doctor | None] = relationship(foreign_keys=[approved_by_doctor_id])


class FHIRRecord(Base):
    __tablename__ = "fhir_records"
    __table_args__ = (UniqueConstraint("source_type", "source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[int] = mapped_column(Integer)
    record_type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer, default=1)
    bundle: Mapped[dict] = mapped_column(JSON)
    prechecks: Mapped[list] = mapped_column(JSON, default=list)
    validation_status: Mapped[str] = mapped_column(String(20), default="not_validated", index=True)
    validation_issues: Mapped[list] = mapped_column(JSON, default=list)
    validator: Mapped[str | None] = mapped_column(String(300))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime)
    generated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    patient: Mapped[Patient] = relationship()
    generated_by: Mapped[User] = relationship()

    @property
    def hip_eligible(self) -> bool:
        return self.validation_status == "valid"


class HIPPatientLink(Base):
    __tablename__ = "hip_patient_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), unique=True)
    abha_address: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    message: Mapped[str | None] = mapped_column(String(300))
    request_id: Mapped[str] = mapped_column(String(80))
    link_token: Mapped[str | None] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(20), default="simulation")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CareContext(Base):
    __tablename__ = "care_contexts"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    fhir_record_id: Mapped[int] = mapped_column(ForeignKey("fhir_records.id"), unique=True)
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    display: Mapped[str] = mapped_column(String(300))
    hi_type: Mapped[str] = mapped_column(String(50))
    record_date: Mapped[datetime] = mapped_column(DateTime)
    link_status: Mapped[str] = mapped_column(String(20), default="not_linked")
    linked_abha_address: Mapped[str | None] = mapped_column(String(100))
    link_method: Mapped[str | None] = mapped_column(String(30))
    linked_at: Mapped[datetime | None] = mapped_column(DateTime)
    request_id: Mapped[str | None] = mapped_column(String(80))
    message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    fhir_record: Mapped[FHIRRecord] = relationship()


class HIPConsent(Base):
    __tablename__ = "hip_consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    consent_id: Mapped[str] = mapped_column(String(80), unique=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    abha_address: Mapped[str] = mapped_column(String(100))
    hiu_id: Mapped[str] = mapped_column(String(80))
    purpose: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    status_reason: Mapped[str | None] = mapped_column(String(300))
    hi_types: Mapped[list] = mapped_column(JSON)
    care_contexts: Mapped[list] = mapped_column(JSON)
    date_from: Mapped[datetime] = mapped_column(DateTime)
    date_to: Mapped[datetime] = mapped_column(DateTime)
    data_erase_at: Mapped[datetime] = mapped_column(DateTime)
    artefact: Mapped[dict] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String(20), default="simulation")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HIUConsentRequest(Base):
    __tablename__ = "hiu_consent_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    requester_doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    abha_address: Mapped[str] = mapped_column(String(100))
    purpose_code: Mapped[str] = mapped_column(String(30))
    hi_types: Mapped[list] = mapped_column(JSON)
    date_from: Mapped[datetime] = mapped_column(DateTime)
    date_to: Mapped[datetime] = mapped_column(DateTime)
    data_erase_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(String(500))
    request_id: Mapped[str] = mapped_column(String(80), unique=True)
    consent_request_id: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="pending_consent")
    status_message: Mapped[str | None] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(20), default="simulation")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    artefacts: Mapped[list["HIUConsentArtefact"]] = relationship(back_populates="consent_request")


class HIUConsentArtefact(Base):
    __tablename__ = "hiu_consent_artefacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    consent_request_id: Mapped[int] = mapped_column(ForeignKey("hiu_consent_requests.id"), index=True)
    artefact_id: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="notified")
    status_message: Mapped[str | None] = mapped_column(String(300))
    fetch_request_id: Mapped[str | None] = mapped_column(String(80))
    hip_id: Mapped[str] = mapped_column(String(80))
    hi_types: Mapped[list] = mapped_column(JSON)
    care_contexts: Mapped[list] = mapped_column(JSON)
    date_from: Mapped[datetime] = mapped_column(DateTime)
    date_to: Mapped[datetime] = mapped_column(DateTime)
    data_erase_at: Mapped[datetime] = mapped_column(DateTime)
    detail: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime)
    consent_request: Mapped[HIUConsentRequest] = relationship(back_populates="artefacts")


class HIUDataRequest(Base):
    __tablename__ = "hiu_data_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    artefact_id: Mapped[int] = mapped_column(ForeignKey("hiu_consent_artefacts.id"), index=True)
    request_id: Mapped[str] = mapped_column(String(80), unique=True)
    transaction_id: Mapped[str] = mapped_column(String(80), unique=True)
    push_token: Mapped[str] = mapped_column(String(100), unique=True)
    key_material: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))
    status_message: Mapped[str | None] = mapped_column(String(300))
    pages_expected: Mapped[int] = mapped_column(Integer, default=1)
    pages_received: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RetrievedRecord(Base):
    __tablename__ = "retrieved_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    data_request_id: Mapped[int] = mapped_column(ForeignKey("hiu_data_requests.id"))
    consent_artefact_id: Mapped[int] = mapped_column(ForeignKey("hiu_consent_artefacts.id"))
    source_hip_id: Mapped[str] = mapped_column(String(80))
    source_name: Mapped[str] = mapped_column(String(200))
    care_context_reference: Mapped[str] = mapped_column(String(100))
    record_type: Mapped[str] = mapped_column(String(50))
    category: Mapped[str] = mapped_column(String(100))
    record_date: Mapped[datetime] = mapped_column(DateTime)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    content: Mapped[str] = mapped_column(Text)
    checksum_ok: Mapped[bool] = mapped_column(Boolean)
    validation_status: Mapped[str] = mapped_column(String(20), default="not_validated")
    validation_issues: Mapped[list] = mapped_column(JSON, default=list)
    erase_at: Mapped[datetime] = mapped_column(DateTime)
    mode: Mapped[str] = mapped_column(String(20), default="simulation")


class ABHAProfileRequest(Base):
    __tablename__ = "abha_profile_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    abha_address: Mapped[str] = mapped_column(String(100))
    method: Mapped[str] = mapped_column(String(20), default="app")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    profile: Mapped[dict | None] = mapped_column(JSON)
    message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    used_by_patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
