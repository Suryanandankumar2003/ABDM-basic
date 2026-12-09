"""Reading text from uploaded files (TXT, DOCX, OCR.space) and rule-based field extraction.

Every extracted value is stored as a "field":
    {"value", "confidence", "evidence" (the source line), "source" (ai/manual), "status", "review"}
so staff can see where it came from. Nothing extracted here is ever approved automatically.
"""
import io
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree
import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps
from app.config import settings

MIME_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp", ".txt": "text/plain",
              ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
# The first bytes every file of that type must start with, so a renamed file is rejected.
FILE_SIGNATURES = {".pdf": (b"%PDF-",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",),
                   ".jpeg": (b"\xff\xd8\xff",), ".gif": (b"GIF87a", b"GIF89a"), ".docx": (b"PK\x03\x04",)}
REVIEW_KEYS = {"confidence", "evidence", "source", "status", "review"}


# ---------- File checks and text extraction ----------

def content_matches(suffix: str, content: bytes) -> bool:
    if suffix == ".txt":
        return True
    if suffix == ".webp":
        return content.startswith(b"RIFF") and content[8:12] == b"WEBP"
    return content.startswith(FILE_SIGNATURES[suffix])


def validate_file(name: str, content: bytes) -> str:
    """Check extension, size and real content of an upload; return the lower-case extension."""
    suffix = Path(name).suffix.lower()
    if suffix not in MIME_TYPES:
        raise HTTPException(415, "Unsupported document format")
    if not content:
        raise HTTPException(422, "Document is empty or exceeds the upload limit")
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "Document is empty or exceeds the upload limit")
    if not content_matches(suffix, content):
        raise HTTPException(415, "File content does not match its extension")
    if suffix == ".docx":
        try:
            read_docx(content)
        except ValueError as error:
            raise HTTPException(415, str(error)) from error
    return suffix


def read_docx(content: bytes) -> str:
    """Return the paragraphs of a .docx file (a zip archive containing word/document.xml)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if archive.getinfo("word/document.xml").file_size > 5_000_000:
                raise ValueError("DOCX text is too large")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError, ValueError):
        raise ValueError("The DOCX document is malformed or too large")
    paragraphs = []
    for node in root.iter():
        if node.tag.endswith("}p"):  # <w:p> is a Word paragraph
            paragraphs.append("".join(node.itertext()))
    return "\n".join(paragraphs)


def resize_image(content: bytes, suffix: str) -> tuple[bytes, str]:
    """Convert an image to a JPEG that fits OCR.space's size limit. Returns (bytes, "jpg")."""
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(content)))
    if image.mode in {"RGBA", "LA"}:
        # Put transparent images on white, otherwise the transparent parts turn black.
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    else:
        image = image.convert("RGB")
    for size in (2600, 2000, 1600, 1300, 1000):
        smaller = image.copy()
        smaller.thumbnail((size, size))
        output = io.BytesIO()
        smaller.save(output, format="JPEG", quality=80, optimize=True)
        if len(output.getvalue()) <= settings.ocr_space_max_kb * 1024:
            return output.getvalue(), "jpg"
    raise ValueError("Image is too large to process safely")


def ocr_text(content: bytes, suffix: str) -> str:
    """Send a PDF or image to OCR.space and return the text. Engine 2 is tried if the first engine fails."""
    if not settings.ocr_space_api_key:
        raise ValueError("OCR is not configured: set OCR_SPACE_API_KEY in backend/.env")
    max_bytes = settings.ocr_space_max_kb * 1024
    if suffix in IMAGE_TYPES and (suffix == ".webp" or len(content) > max_bytes):
        content, _ = resize_image(content, suffix)
        suffix = ".jpg"
    if len(content) > max_bytes:
        raise ValueError("Document exceeds OCR_SPACE_MAX_KB")
    engines = [settings.ocr_space_engine]
    if settings.ocr_space_engine != 2:
        engines.append(2)
    file_types = {".pdf": "PDF", ".gif": "GIF", ".png": "PNG"}
    last_error = ""
    for engine in engines:
        form = {"language": "auto" if engine >= 2 else "eng", "OCREngine": str(engine),
                "filetype": file_types.get(suffix, "JPG"), "detectOrientation": "true", "scale": "true",
                "isTable": "true"}
        try:
            response = httpx.post(settings.ocr_space_url, headers={"apikey": settings.ocr_space_api_key}, data=form,
                                  files={"file": (f"document{suffix}", content, MIME_TYPES[suffix])}, timeout=180)
            response.raise_for_status()
            result = response.json()
        except httpx.HTTPStatusError as error:
            if error.response.status_code in {401, 403}:
                raise ValueError("OCR.space API key is invalid") from error
            last_error = error.response.text[:300]
            continue
        except httpx.HTTPError as error:
            last_error = str(error)[:300]
            continue
        except ValueError:  # the reply was not JSON
            last_error = response.text[:300]
            continue
        if not result.get("IsErroredOnProcessing"):
            pages = [page.get("ParsedText", "") for page in result.get("ParsedResults", [])]
            text = "\n".join(pages)
            if text.strip():
                return text
        if result.get("ErrorMessage"):
            last_error = str(result["ErrorMessage"])
    raise ValueError(f"OCR.space could not read the document: {last_error or 'no text was detected'}")


def read_text(content: bytes, suffix: str) -> str:
    if suffix == ".txt":
        return content.decode("utf-8", errors="replace")
    if suffix == ".docx":
        return read_docx(content)
    return ocr_text(content, suffix)


# ---------- Field helpers ----------

def blank_field() -> dict:
    return {"value": None, "confidence": None, "evidence": None, "source": "ai", "status": "missing", "review": "pending"}


def blank_group(names: str) -> dict:
    return {name: blank_field() for name in names.split()}


def blank_data(document_type: str = "other") -> dict:
    """The empty structure every document's reviewed data follows."""
    return {"document_type": document_type, "document_date": blank_field(),
            "patient": blank_group("name age gender date_of_birth mobile abha_number hospital_patient_id"),
            "doctor": blank_group("name registration_number qualification specialization facility_name"),
            "encounter": blank_group("visit_date admission_date discharge_date chief_complaint "
                                     "history_of_present_illness examination_findings hospital_course "
                                     "treatment_plan follow_up instructions"),
            "diagnoses": [], "allergies": [], "vitals": [], "medications": [], "lab_results": [],
            "immunizations": [], "report_conclusion": blank_field(), "notes": blank_field()}


def wrap(value, confidence=None, evidence=None) -> dict:
    """Wrap an extracted value. Values below 0.8 confidence or without evidence need human review."""
    if value in (None, "", []):
        status = "missing"
    elif (confidence is not None and confidence < 0.8) or not evidence:
        status = "uncertain"
    else:
        status = "extracted"
    review = "accepted" if status == "extracted" else "pending"
    return {"value": value, "confidence": confidence, "evidence": evidence, "source": "ai",
            "status": status, "review": review}


def optional(value, line: str, confidence: float = 0.82) -> dict:
    """Wrap a value that may be missing: a missing value gets no confidence and no evidence."""
    if value:
        return wrap(value, confidence, line)
    return wrap(value)


def put_field(data: dict, path: str, value, confidence, evidence) -> None:
    """Store a wrapped value at 'group.name' (for example 'patient.age') or at a top-level name."""
    if "." in path:
        group, name = path.split(".")
        data[group][name] = wrap(value, confidence, evidence)
    else:
        data[path] = wrap(value, confidence, evidence)


def field_value(field):
    """The value of a field, or None if a reviewer rejected it."""
    if isinstance(field, dict):
        if field.get("review") == "rejected":
            return None
        return field.get("value")
    return field


def value_map(data):
    """Document data without review metadata, used to tell whether anyone changed a value."""
    if isinstance(data, dict):
        return {key: value_map(item) for key, item in data.items() if key not in REVIEW_KEYS}
    if isinstance(data, list):
        return [value_map(item) for item in data]
    return data


def normalize_date(text: str) -> str | None:
    """Read the first DD/MM/YYYY, DD-MM-YY or YYYY-MM-DD date in text and return it as YYYY-MM-DD."""
    match = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b|\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if not match:
        return None
    try:
        if match.group(4):
            return date(int(match.group(4)), int(match.group(5)), int(match.group(6))).isoformat()
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000 if year < 50 else 1900
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def valid_partial_date(text: str) -> bool:
    """A full date, a year (YYYY) or a year and month (YYYY-MM)."""
    if normalize_date(text):
        return True
    if re.fullmatch(r"\d{4}", text):
        return 1900 <= int(text) <= 2100
    match = re.fullmatch(r"(\d{4})-(\d{2})", text)
    return bool(match and 1900 <= int(match.group(1)) <= 2100 and 1 <= int(match.group(2)) <= 12)


# ---------- Extraction rules ----------

# Labelled lines such as "Patient Name: Asha". The first pattern that matches a line wins.
LABELS = [
    ("patient.name", r"(?:patient\s*name|patient|name)\s*[:\-]\s*(.+)"),
    ("patient.age", r"age\s*[:\-]?\s*(\d{1,3})\s*(?:years?|yrs?)?\b"),
    ("patient.gender", r"(?:gender|sex)\s*[:\-]\s*(male|female|other|m|f)\b"),
    ("patient.mobile", r"(?:mobile|phone|contact)\s*[:\-]?\s*(\+?\d[\d -]{8,14}\d)"),
    ("patient.abha_number", r"abha(?:\s*(?:number|no))?\s*[:\-]\s*([\d-]{14,20})"),
    ("patient.date_of_birth", r"(?:date of birth|dob)\s*[:\-]\s*(.+)"),
    ("patient.hospital_patient_id", r"(?:patient\s*id|uhid|mrn)\s*[:\-]\s*([\w/-]+)"),
    ("doctor.name", r"(?:doctor|consultant|physician)\s*(?:name)?\s*[:\-]\s*(.+)"),
    ("doctor.registration_number", r"(?:registration|reg(?:istration)?\.?\s*no)\s*[:\-]\s*([\w/-]+)"),
    ("doctor.qualification", r"qualification\s*[:\-]\s*(.+)"),
    ("doctor.specialization", r"speciali[sz]ation\s*[:\-]\s*(.+)"),
    ("doctor.facility_name", r"(?:hospital|facility)\s*(?:name)?\s*[:\-]\s*(.+)"),
    ("encounter.chief_complaint", r"(?:chief complaint|presenting complaint|complaint)\s*[:\-]\s*(.+)"),
    ("encounter.history_of_present_illness", r"(?:medical history|history)\s*[:\-]\s*(.+)"),
    ("encounter.examination_findings", r"(?:examination|clinical findings)\s*[:\-]\s*(.+)"),
    ("encounter.treatment_plan", r"(?:treatment plan|treatment|plan)\s*[:\-]\s*(.+)"),
    ("encounter.follow_up", r"(?:follow[ -]?up|review)\s*[:\-]\s*(.+)"),
    ("report_conclusion", r"(?:impression|conclusion|interpretation)\s*[:\-]\s*(.+)"),
]
# A heading line (on its own) starts a section; the following lines belong to it.
SECTION_HEADINGS = {
    "diagnosis": "diagnosis", "diagnoses": "diagnosis", "assessment": "diagnosis",
    "complaint": "chief_complaint", "chief complaint": "chief_complaint",
    "history": "history_of_present_illness", "medical history": "history_of_present_illness",
    "findings": "examination_findings", "examination": "examination_findings",
    "course": "hospital_course", "hospital course": "hospital_course", "condition at discharge": "hospital_course",
    "advice": "instructions", "instructions": "instructions", "follow-up": "follow_up", "follow up": "follow_up",
    "conclusion": "report_conclusion", "impression": "report_conclusion",
    "medicines": "medications", "medications": "medications", "prescription": "medications", "rx": "medications",
}
TEXT_SECTIONS = {"chief_complaint", "history_of_present_illness", "examination_findings", "hospital_course",
                 "treatment_plan", "follow_up", "instructions", "report_conclusion"}
GENDER_WORDS = {"m": "male", "f": "female"}
DATE_LABEL = re.compile(r"(?:visit date|date of visit|admission date|admitted on|discharge date|discharged on|"
                        r"date of birth|dob|reported on|collected on|^date)\s*[:\-]\s*(.+)", re.I)
ICD_CODE = r"\b([A-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b"
VITAL_PATTERNS = [
    ("temperature", r"(?:temp(?:erature)?)\s*[:=]?\s*(\d{2,3}(?:\.\d+)?)\s*(°?[cf])?"),
    ("pulse", r"(?:pulse|heart rate|hr)\s*[:=]?\s*(\d{2,3})\s*(bpm)?"),
    ("blood_pressure", r"(?:blood pressure|bp)\s*[:=]?\s*(\d{2,3}/\d{2,3})"),
    ("respiratory_rate", r"(?:respiratory rate|rr)\s*[:=]?\s*(\d{1,2})"),
    ("spo2", r"(?:spo2|oxygen saturation)\s*[:=]?\s*(\d{2,3})\s*%?"),
    ("weight", r"weight\s*[:=]?\s*(\d{1,3}(?:\.\d+)?)\s*(kg|g)?"),
    ("height", r"height\s*[:=]?\s*(\d{2,3}(?:\.\d+)?)\s*(cm|m)?"),
]
# "Hemoglobin 13.2 g/dL 12.0-16.0 L" -> name, value, unit, reference range, flag
LAB_LINE = re.compile(r"([A-Za-z][A-Za-z /-]+?)\s+([<>]?\d+(?:\.\d+)?)\s*([A-Za-z/%³µ]+)?"
                      r"(?:\s+([\d.]+\s*[-–]\s*[\d.]+))?(?:\s+(H|L|HIGH|LOW))?", re.I)
# "1. Tab Paracetamol 500 mg twice daily" -> name, dose, rest of the line
MEDICINE_LINE = re.compile(r"(?:\d+[.)]?\s*)?(?:(?:tab(?:let)?|cap(?:sule)?|syp|syrup|susp(?:ension)?|"
                           r"inj(?:ection)?|drops?|ointment|cream|gel|lotion|inhaler|sachet|spray)\.?\s+)?"
                           r"([A-Za-z][\w-]+)\s+([\d.]+\s*(?:mg|mcg|g|ml|%))\s*(.*)", re.I)
FREQUENCY_WORDS = re.compile(r"(1-1-1-1|\bQID\b|1-1-1|\bTDS\b|\bTID\b|thrice(?: daily)?|1-0-1|1-1-0|0-1-1|\bBD\b|"
                             r"\bBID\b|twice(?: daily)?|weekly|1-0-0|0-1-0|\bOD\b|once(?: daily)?|0-0-1|\bHS\b|"
                             r"at night|\bSOS\b|\bPRN\b|as needed|\bQ6H\b|\bQ8H\b|\bSTAT\b)", re.I)
ROUTE_WORDS = re.compile(r"\b(oral|topical|inhaled|intravenous|iv|im|subcutaneous|sc|ophthalmic)\b", re.I)
OTHER_ROUTE_WORDS = re.compile(r"\b(nasal|inhalation|neb|eye|otic|ear|ointment|cream)\b", re.I)


def find_section(heading: str, section: str) -> str:
    if heading in SECTION_HEADINGS:
        section = SECTION_HEADINGS[heading]
    if "lab" in heading or "investigation" in heading or heading in {"tests", "test results"}:
        section = "labs"
    return section


def read_age_and_gender(heading: str, line: str, data: dict) -> None:
    """Lines such as '45 years / male' or '6 months, F'."""
    match = re.match(r"(\d{1,3})\s*(?:years?|yrs?|y|months?)\s*[,/]\s*(male|female|m|f)\b", heading)
    if not match:
        return
    age = match.group(1)
    if "month" in heading:
        age = f"{age} months"
    put_field(data, "patient.age", age, 0.82, line)
    put_field(data, "patient.gender", GENDER_WORDS.get(match.group(2), match.group(2)), 0.82, line)


def read_labelled_field(line: str, data: dict) -> bool:
    """Read a 'Label: value' line. Returns True when a label matched."""
    for path, pattern in LABELS:
        found = re.search(pattern, line, re.I)
        if not found:
            continue
        text = found.group(1).strip(" .;,")
        if path == "patient.name":
            # "Asha, Age: 30" -> "Asha"
            text = re.split(r",\s*(?:age|gender|sex)\s*[:=]?", text, flags=re.I)[0].strip()
        elif path == "patient.gender":
            text = GENDER_WORDS.get(text.casefold(), text.casefold())
        elif path == "patient.date_of_birth":
            text = normalize_date(text)
        elif path == "patient.abha_number" and len(re.sub(r"\D", "", text)) != 14:
            text = None
        put_field(data, path, text, 0.90 if text else None, line if text else None)
        return True
    return False


def read_dates(line: str, data: dict) -> None:
    found = DATE_LABEL.search(line)
    if not found:
        return
    value = normalize_date(found.group(1))
    if not value:
        return
    label = line.split(":", 1)[0].casefold()
    if "birth" in label or "dob" in label:
        put_field(data, "patient.date_of_birth", value, 0.90, line)
        return
    if "admission" in label or "admitted" in label:
        field = "admission_date"
    elif "discharge" in label:
        field = "discharge_date"
    else:
        field = "visit_date"
    put_field(data, f"encounter.{field}", value, 0.90, line)
    put_field(data, "document_date", value, 0.90, line)


def read_section_line(section: str, heading: str, line: str, data: dict) -> None:
    """Add a line to the section it is under: one diagnosis per line, or more text for a text section."""
    if section == "diagnosis":
        if re.match(r"diagnos|assessment", heading):
            return
        code = re.search(ICD_CODE, line, re.I)
        icd10 = code.group(1).upper() if code else None
        data["diagnoses"].append({"text": wrap(line, 0.82, line), "icd10_code": optional(icd10, line, 0.90)})
    elif section in TEXT_SECTIONS and heading not in SECTION_HEADINGS:
        path = section if section == "report_conclusion" else f"encounter.{section}"
        if "." in path:
            previous = data["encounter"][section]["value"]
        else:
            previous = data[section]["value"]
        text = f"{previous}\n{line}" if previous else line
        put_field(data, path, text, 0.82, line)


def read_vitals(line: str, data: dict) -> None:
    for name, pattern in VITAL_PATTERNS:
        found = re.search(pattern, line, re.I)
        if not found:
            continue
        groups = found.groups()
        unit = groups[1] if len(groups) > 1 else None
        data["vitals"].append({"name": wrap(name, 0.90, line), "value": wrap(groups[0], 0.90, line),
                               "unit": wrap(unit, 0.90, line)})


def read_lab_result(line: str, data: dict) -> None:
    found = LAB_LINE.match(line)
    if not found:
        return
    name, value, unit, reference_range, flag = found.groups()
    data["lab_results"].append({"test_name": wrap(name.strip(), 0.82, line), "value": wrap(value, 0.82, line),
                                "unit": wrap(unit, 0.82, line), "reference_range": wrap(reference_range, 0.82, line),
                                "flag": wrap(flag, 0.82, line), "panel_name": wrap(None)})


def read_medication(line: str, data: dict) -> None:
    if not re.match(r"[A-Za-z][\w -]+\s+\d", line):
        return
    found = MEDICINE_LINE.match(line)
    if not found:
        return
    name, dose, rest = found.groups()
    frequency = FREQUENCY_WORDS.search(rest)
    duration = re.search(r"(\d+)\s*(days?|weeks?)", rest, re.I)
    quantity = re.search(r"(?:qty|quantity)\s*[:=]?\s*(\d+)", rest, re.I)
    route = ROUTE_WORDS.search(rest) or OTHER_ROUTE_WORDS.search(rest)
    if route:
        route = route.group(1)
    elif re.search(r"\b(tab|tablet|cap|capsule|syrup|susp)\b", line, re.I):
        route = "oral"
    data["medications"].append({
        "name": wrap(name, 0.82, line), "dosage": wrap(dose, 0.90, line), "route": optional(route, line),
        "frequency": optional(frequency.group(1) if frequency else None, line),
        "duration": optional(f"{duration.group(1)} {duration.group(2)}" if duration else None, line),
        "quantity": optional(quantity.group(1) if quantity else None, line),
        "instructions": optional(rest or None, line)})


def read_allergy_and_vaccine(line: str, data: dict) -> None:
    allergy = re.match(r"(?:allergy|allergies)\s*[:\-]\s*(.+)", line, re.I)
    if allergy:
        data["allergies"].append({"substance": wrap(allergy.group(1), 0.90, line), "reaction": wrap(None)})
    vaccine = re.match(r"(?:vaccine|vaccination)\s*[:\-]\s*(.+)", line, re.I)
    if vaccine:
        data["immunizations"].append({"vaccine": wrap(vaccine.group(1), 0.90, line),
                                      "date": optional(normalize_date(line), line, 0.90),
                                      "dose_number": wrap(None), "lot_number": wrap(None)})


def read_diagnosis_labels(lines: list[str], data: dict) -> None:
    """Fallback when no diagnosis section was found: 'Diagnosis: Asthma (J45.9)' lines."""
    for line in lines:
        found = re.search(r"diagnosis\s*[:\-]\s*(.+)", line, re.I)
        if not found:
            continue
        code = re.search(r"\b([A-TV-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b", found.group(1), re.I)
        icd10 = code.group(1).upper() if code else None
        data["diagnoses"].append({"text": wrap(found.group(1), 0.90, line), "icd10_code": optional(icd10, line, 0.90)})


def classify_document(text: str, data: dict) -> str:
    low = text.casefold()
    if "discharge summary" in low:
        return "discharge_summary"
    if len(data["lab_results"]) > 1 and not data["medications"]:
        return "lab_report"
    if data["medications"] or "prescription" in low:
        return "prescription"
    if data["diagnoses"] or data["encounter"]["chief_complaint"]["value"]:
        return "opd_consultation"
    for field in data["encounter"].values():
        if field_value(field):
            return "clinical_note"
    return "other"


def extract_text_fields(text: str) -> dict:
    """Extract structured fields from document text, one line at a time."""
    data = blank_data()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    section = ""
    for line in lines:
        heading = line.casefold().strip(" :")
        section = find_section(heading, section)
        read_age_and_gender(heading, line, data)
        matched_label = read_labelled_field(line, data)
        read_dates(line, data)
        if not matched_label:
            read_section_line(section, heading, line, data)
        read_vitals(line, data)
        if section == "labs":
            read_lab_result(line, data)
        if section == "medications":
            read_medication(line, data)
        read_allergy_and_vaccine(line, data)
    if not data["diagnoses"]:
        read_diagnosis_labels(lines, data)
    data["document_type"] = classify_document(text, data)
    return data
