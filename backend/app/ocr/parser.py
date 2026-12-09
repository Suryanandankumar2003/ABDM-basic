import re
from datetime import date

def blank_field():
    return {"value": None, "confidence": None, "evidence": None, "source": "ai", "status": "missing", "review": "pending"}

def blank_data(document_type="other"):
    def fields(names): return {name: blank_field() for name in names.split()}
    return {"document_type": document_type, "document_date": blank_field(),
            "patient": fields("name age gender date_of_birth mobile abha_number hospital_patient_id"),
            "doctor": fields("name registration_number qualification specialization facility_name"),
            "encounter": fields("visit_date admission_date discharge_date chief_complaint history_of_present_illness examination_findings hospital_course treatment_plan follow_up instructions"),
            "diagnoses": [], "allergies": [], "vitals": [], "medications": [], "lab_results": [],
            "immunizations": [], "report_conclusion": blank_field(), "notes": blank_field()}

def wrap(value, confidence=None, evidence=None):
    status = "missing" if value in (None, "", []) else "uncertain" if confidence is not None and confidence < .8 or not evidence else "extracted"
    review = "accepted" if status == "extracted" else "pending"
    return {"value": value, "confidence": confidence, "evidence": evidence, "source": "ai", "status": status, "review": review}

def put_field(data, path, value, confidence, evidence):
    parent = data
    for key in path[:-1]: parent = parent[key]
    parent[path[-1]] = wrap(value, confidence, evidence)

def normalize_date(text):
    match = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b|\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if not match: return None
    try:
        if match.group(4): return date(int(match.group(4)), int(match.group(5)), int(match.group(6))).isoformat()
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100: year += 2000 if year < 50 else 1900
        return date(year, month, day).isoformat()
    except ValueError:
        return None

def valid_partial_date(text):
    if normalize_date(text): return True
    if re.fullmatch(r"\d{4}", text): return 1900 <= int(text) <= 2100
    match = re.fullmatch(r"(\d{4})-(\d{2})", text)
    return bool(match and 1900 <= int(match.group(1)) <= 2100 and 1 <= int(match.group(2)) <= 12)

LABELS = {
    "patient.name": (r"(?:patient\s*name|patient|name)\s*[:\-]\s*(.+)", "patient", "name"),
    "patient.age": (r"age\s*[:\-]?\s*(\d{1,3})\s*(?:years?|yrs?)?\b", "patient", "age"),
    "patient.gender": (r"(?:gender|sex)\s*[:\-]\s*(male|female|other|m|f)\b", "patient", "gender"),
    "patient.mobile": (r"(?:mobile|phone|contact)\s*[:\-]?\s*(\+?\d[\d -]{8,14}\d)", "patient", "mobile"),
    "patient.abha_number": (r"abha(?:\s*(?:number|no))?\s*[:\-]\s*([\d-]{14,20})", "patient", "abha_number"),
    "patient.date_of_birth": (r"(?:date of birth|dob)\s*[:\-]\s*(.+)", "patient", "date_of_birth"),
    "patient.hospital_patient_id": (r"(?:patient\s*id|uhid|mrn)\s*[:\-]\s*([\w/-]+)", "patient", "hospital_patient_id"),
    "doctor.name": (r"(?:doctor|consultant|physician)\s*(?:name)?\s*[:\-]\s*(.+)", "doctor", "name"),
    "doctor.registration_number": (r"(?:registration|reg(?:istration)?\.?\s*no)\s*[:\-]\s*([\w/-]+)", "doctor", "registration_number"),
    "doctor.qualification": (r"qualification\s*[:\-]\s*(.+)", "doctor", "qualification"),
    "doctor.specialization": (r"speciali[sz]ation\s*[:\-]\s*(.+)", "doctor", "specialization"),
    "doctor.facility_name": (r"(?:hospital|facility)\s*(?:name)?\s*[:\-]\s*(.+)", "doctor", "facility_name"),
    "encounter.chief_complaint": (r"(?:chief complaint|presenting complaint|complaint)\s*[:\-]\s*(.+)", "encounter", "chief_complaint"),
    "encounter.history_of_present_illness": (r"(?:medical history|history)\s*[:\-]\s*(.+)", "encounter", "history_of_present_illness"),
    "encounter.examination_findings": (r"(?:examination|clinical findings)\s*[:\-]\s*(.+)", "encounter", "examination_findings"),
    "encounter.treatment_plan": (r"(?:treatment plan|treatment|plan)\s*[:\-]\s*(.+)", "encounter", "treatment_plan"),
    "encounter.follow_up": (r"(?:follow[ -]?up|review)\s*[:\-]\s*(.+)", "encounter", "follow_up"),
    "report_conclusion": (r"(?:impression|conclusion|interpretation)\s*[:\-]\s*(.+)", "report_conclusion"),
}

def extract_text_fields(text):
    data = blank_data()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    section = ""
    for line in lines:
        low = line.casefold().strip(" :")
        sections = {"diagnosis": "diagnosis", "diagnoses": "diagnosis", "assessment": "diagnosis",
                    "complaint": "chief_complaint", "chief complaint": "chief_complaint",
                    "history": "history_of_present_illness", "medical history": "history_of_present_illness",
                    "findings": "examination_findings", "examination": "examination_findings",
                    "course": "hospital_course", "hospital course": "hospital_course",
                    "condition at discharge": "hospital_course", "advice": "instructions",
                    "instructions": "instructions", "follow-up": "follow_up", "follow up": "follow_up",
                    "conclusion": "report_conclusion", "impression": "report_conclusion"}
        if low in sections: section = sections[low]
        if low in {"medicines", "medications", "prescription", "rx"}: section = "medications"
        if "lab" in low or "investigation" in low or low in {"tests", "test results"}: section = "labs"
        if re.match(r"\d{1,3}\s*(?:years?|yrs?|y|months?)\s*[,/]\s*(male|female|m|f)\b", low):
            age_gender = re.match(r"(\d{1,3})\s*(?:years?|yrs?|y|months?)\s*[,/]\s*(male|female|m|f)", low)
            age = f"{age_gender.group(1)} months" if "month" in low else age_gender.group(1)
            put_field(data, ["patient", "age"], age, .82, line)
            gender = {"m": "male", "f": "female"}.get(age_gender.group(2), age_gender.group(2))
            put_field(data, ["patient", "gender"], gender, .82, line)
        matched_label = False
        for key, (pattern, *path) in LABELS.items():
            found = re.search(pattern, line, re.I)
            if found:
                value = found.group(1).strip(" .;,")
                if key == "patient.name": value = re.split(r",\s*(?:age|gender|sex)\s*[:=]?", value, flags=re.I)[0].strip()
                if key == "patient.gender": value = {"m": "male", "f": "female"}.get(value.casefold(), value.casefold())
                if key == "patient.date_of_birth": value = normalize_date(value)
                if key == "patient.abha_number" and len(re.sub(r"\D", "", value)) != 14: value = None
                put_field(data, path, value, .90 if value else None, line if value else None)
                matched_label = True
                break
        date_match = re.search(r"(?:visit date|date of visit|admission date|admitted on|discharge date|discharged on|date of birth|dob|reported on|collected on|^date)\s*[:\-]\s*(.+)", line, re.I)
        if date_match:
            label = line.split(":", 1)[0].casefold()
            target = "date_of_birth" if "birth" in label or "dob" in label else "admission_date" if "admission" in label or "admitted" in label else "discharge_date" if "discharge" in label else "visit_date"
            parent = "patient" if target == "date_of_birth" else "encounter"
            value = normalize_date(date_match.group(1))
            if value: put_field(data, [parent, target], value, .90, line)
            if target != "date_of_birth" and value: put_field(data, ["document_date"], value, .90, line)
        icd = re.search(r"\b([A-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b", line, re.I)
        if section == "diagnosis" and not matched_label and not re.match(r"diagnos|assessment", low):
            data["diagnoses"].append({"text": wrap(line, .82, line), "icd10_code": wrap(icd.group(1).upper() if icd else None, .90 if icd else None, line if icd else None)})
        elif section in {"chief_complaint", "history_of_present_illness", "examination_findings", "hospital_course", "treatment_plan", "follow_up", "instructions", "report_conclusion"} and not matched_label:
            parent = "encounter" if section not in {"report_conclusion"} else None
            field = data["encounter"][section] if parent else data[section]
            previous = value(field)
            put_field(data, [parent, section] if parent else [section], f"{previous}\n{line}".strip() if previous else line, .82, line)
        vital_patterns = [("temperature", r"(?:temp(?:erature)?)\s*[:=]?\s*(\d{2,3}(?:\.\d+)?)\s*(°?[cf])?"), ("pulse", r"(?:pulse|heart rate|hr)\s*[:=]?\s*(\d{2,3})\s*(bpm)?"), ("blood_pressure", r"(?:blood pressure|bp)\s*[:=]?\s*(\d{2,3}/\d{2,3})"), ("respiratory_rate", r"(?:respiratory rate|rr)\s*[:=]?\s*(\d{1,2})"), ("spo2", r"(?:spo2|oxygen saturation)\s*[:=]?\s*(\d{2,3})\s*%?"), ("weight", r"weight\s*[:=]?\s*(\d{1,3}(?:\.\d+)?)\s*(kg|g)?"), ("height", r"height\s*[:=]?\s*(\d{2,3}(?:\.\d+)?)\s*(cm|m)?")]
        for name, pattern in vital_patterns:
            found = re.search(pattern, line, re.I)
            if found: data["vitals"].append({"name": wrap(name, .90, line), "value": wrap(found.group(1), .90, line), "unit": wrap(found.group(2) if found.lastindex > 1 and found.group(2) else None, .90, line)})
        if section == "labs":
            lab = re.match(r"([A-Za-z][A-Za-z /-]+?)\s+([<>]?\d+(?:\.\d+)?)\s*([A-Za-z/%³µ]+)?(?:\s+([\d.]+\s*[-–]\s*[\d.]+))?(?:\s+(H|L|HIGH|LOW))?", line, re.I)
            if lab: data["lab_results"].append({"test_name": wrap(lab.group(1).strip(), .82, line), "value": wrap(lab.group(2), .82, line), "unit": wrap(lab.group(3), .82, line), "reference_range": wrap(lab.group(4), .82, line), "flag": wrap(lab.group(5), .82, line), "panel_name": wrap(None)})
        if section == "medications" and re.match(r"[A-Za-z][\w -]+\s+\d", line):
            med = re.match(r"(?:\d+[.)]?\s*)?(?:(?:tab(?:let)?|cap(?:sule)?|syp|syrup|susp(?:ension)?|inj(?:ection)?|drops?|ointment|cream|gel|lotion|inhaler|sachet|spray)\.?\s+)?([A-Za-z][\w-]+)\s+([\d.]+\s*(?:mg|mcg|g|ml|%))\s*(.*)", line, re.I)
            if med:
                rest = med.group(3)
                freq = re.search(r"(1-1-1-1|\bQID\b|1-1-1|\bTDS\b|\bTID\b|thrice(?: daily)?|1-0-1|1-1-0|0-1-1|\bBD\b|\bBID\b|twice(?: daily)?|weekly|1-0-0|0-1-0|\bOD\b|once(?: daily)?|0-0-1|\bHS\b|at night|\bSOS\b|\bPRN\b|as needed|\bQ6H\b|\bQ8H\b|\bSTAT\b)", rest, re.I)
                duration = re.search(r"(\d+)\s*(days?|weeks?)", rest, re.I)
                route = re.search(r"\b(oral|topical|inhaled|intravenous|iv|im|subcutaneous|sc|ophthalmic)\b", rest, re.I)
                if not route: route = re.search(r"\b(nasal|inhalation|neb|eye|otic|ear|ointment|cream)\b", rest, re.I)
                if not route and re.search(r"\b(tab|tablet|cap|capsule|syrup|susp)\b", line, re.I): route_value = "oral"
                else: route_value = route.group(1) if route else None
                quantity = re.search(r"(?:qty|quantity)\s*[:=]?\s*(\d+)", rest, re.I)
                data["medications"].append({"name": wrap(med.group(1), .82, line), "dosage": wrap(med.group(2), .90, line), "route": wrap(route_value, .82 if route_value else None, line if route_value else None), "frequency": wrap(freq.group(1) if freq else None, .82 if freq else None, line if freq else None), "duration": wrap(f"{duration.group(1)} {duration.group(2)}" if duration else None, .82 if duration else None, line if duration else None), "quantity": wrap(quantity.group(1) if quantity else None, .82 if quantity else None, line if quantity else None), "instructions": wrap(rest or None, .82 if rest else None, line if rest else None)})
        allergy = re.match(r"(?:allergy|allergies)\s*[:\-]\s*(.+)", line, re.I)
        if allergy: data["allergies"].append({"substance": wrap(allergy.group(1), .90, line), "reaction": wrap(None)})
        vaccine = re.match(r"(?:vaccine|vaccination)\s*[:\-]\s*(.+)", line, re.I)
        if vaccine:
            date_value = normalize_date(line)
            data["immunizations"].append({"vaccine": wrap(vaccine.group(1), .90, line), "date": wrap(date_value, .90 if date_value else None, line if date_value else None), "dose_number": wrap(None), "lot_number": wrap(None)})
    if not data["diagnoses"]:
        for line in lines:
            found = re.search(r"diagnosis\s*[:\-]\s*(.+)", line, re.I)
            if found:
                code = re.search(r"\b([A-TV-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b", found.group(1), re.I)
                data["diagnoses"].append({"text": wrap(found.group(1), .90, line), "icd10_code": wrap(code.group(1).upper() if code else None, .90 if code else None, line if code else None)})
    classify_document(text, data)
    return data

def classify_document(text, data):
    low = text.casefold()
    if "discharge summary" in low: kind = "discharge_summary"
    elif len(data["lab_results"]) > 1 and not data["medications"]: kind = "lab_report"
    elif data["medications"] or "prescription" in low: kind = "prescription"
    elif data["diagnoses"] or data["encounter"]["chief_complaint"]["value"]: kind = "opd_consultation"
    elif any(value(field) for field in data["encounter"].values()): kind = "clinical_note"
    else: kind = "other"
    data["document_type"] = kind

def value(field):
    if isinstance(field, dict): return None if field.get("review") == "rejected" else field.get("value")
    return field


def value_map(data):
    if isinstance(data, dict): return {key: value_map(item) for key, item in data.items() if key not in {"confidence", "evidence", "source", "status", "review"}}
    if isinstance(data, list): return [value_map(item) for item in data]
    return data

