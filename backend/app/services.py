"""Small helpers shared by the API modules."""
from datetime import datetime, timezone
from difflib import SequenceMatcher
from fastapi import HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models import AuditLog, Doctor, User, utcnow

NO_HOSPITAL = "This account does not belong to a hospital"


def audit(db: Session, user: User | None, action: str, entity_type: str, entity_id=None,
          details: dict | None = None, request: Request | None = None, hospital_id: int | None = None) -> None:
    """Add an audit log row. The caller commits it together with the change it describes."""
    if hospital_id is None and user is not None:
        hospital_id = user.hospital_id
    ip_address = None
    if request is not None and request.client is not None:
        ip_address = request.client.host
    db.add(AuditLog(hospital_id=hospital_id, user_id=user.id if user else None, action=action,
                    entity_type=entity_type, entity_id=None if entity_id is None else str(entity_id),
                    details=details or {}, ip_address=ip_address))


def get_or_404(db: Session, model, record_id: int, hospital_id: int | None = None):
    """Load a record by id. When hospital_id is given, records of other hospitals look like missing ones."""
    record = db.get(model, record_id)
    if record is None or (hospital_id is not None and record.hospital_id != hospital_id):
        raise HTTPException(404, f"{model.__name__} not found")
    return record


def get_in_status(db: Session, model, record_id: int, hospital_id: int, allowed: set[str], action: str):
    """Load a hospital record and make sure its workflow status allows the action."""
    record = get_or_404(db, model, record_id, hospital_id)
    if record.status not in allowed:
        raise HTTPException(409, f"Cannot {action}: record is {record.status}")
    return record


def page_params(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> tuple[int, int]:
    """FastAPI dependency for the usual ?page=&page_size= query parameters."""
    return page, page_size


def paginate(db: Session, query, paging: tuple[int, int], view) -> dict:
    """Run one page of a query and convert every row with view()."""
    page, page_size = paging
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [view(row) for row in rows], "total": total, "page": page, "page_size": page_size}


def commit_or_409(db: Session, message: str) -> None:
    """Commit, turning a unique-constraint failure into a 409 Conflict."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, message)


def changed_fields(record, values: dict) -> list[str]:
    """Copy values onto a record and return the names of the fields that really changed."""
    changed = []
    for field, value in values.items():
        if getattr(record, field) != value:
            setattr(record, field, value)
            changed.append(field)
    return changed


def aware_utc(value: datetime | None) -> str | None:
    """Database times are stored as naive UTC; return them as ISO text with the +00:00 offset."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat()


def hospital_only(user: User) -> int:
    """Return the user's hospital id, or refuse accounts that do not belong to a hospital."""
    if user.hospital_id is None:
        raise HTTPException(403, NO_HOSPITAL)
    return user.hospital_id


def current_doctor(db: Session, user: User) -> Doctor:
    doctor = db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.hospital_id == user.hospital_id,
                                            Doctor.is_active.is_(True)))
    if doctor is None:
        raise HTTPException(403, "Your account is not linked to an active doctor profile")
    return doctor


def mark_approved(record, user: User) -> None:
    record.status = "approved"
    record.status_reason = None
    record.approved_by_id = user.id
    record.approved_at = utcnow()


def name_similarity(first: str, second: str) -> float:
    """Compare two names (0 to 1), ignoring case, extra spaces and word order."""
    first = " ".join(first.casefold().split())
    second = " ".join(second.casefold().split())
    direct = SequenceMatcher(None, first, second).ratio()
    sorted_first = " ".join(sorted(first.split()))
    sorted_second = " ".join(sorted(second.split()))
    return max(direct, SequenceMatcher(None, sorted_first, sorted_second).ratio())


def page(query, db, page_number=1, page_size=20, max_page_size=100):  # TEMP shim until stage 6
    return paginate(db, query, (page_number, page_size), lambda row: row)
