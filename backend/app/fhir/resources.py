import base64
import re
from datetime import datetime, timezone
from .content import (ABHA_TYPE, COMPOSITION_TYPES, FREQUENCIES, FREQUENCY_ALIASES, HL7_CODE, LOINC,
    PROFILE_BASE, ROUTES, ROUTE_ALIASES, SNOMED, UCUM, VITAL_SIGNS, ClinicalContent, clean,
    iso_date, make_resource, narrative, reference, resource_id)

def organization_resource(content: ClinicalContent) -> dict:
    hospital = content.organization
    hfr_id = hospital.get("hfr_id")
    identifier = {"system": "https://facility.ndhm.gov.in", "value": hfr_id} if hfr_id else {
        "system": f"urn:abdm-hospital:{hospital.get('code', 'local')}:organization", "value": hospital.get("code", "local")}
    address = {"line": [hospital.get("address")], "city": hospital.get("city"), "state": hospital.get("state"),
               "postalCode": hospital.get("pincode"), "country": "India"}
    return make_resource("Organization", content.key, hospital.get("name", "Hospital"), {
        "identifier": [identifier], "active": True, "name": hospital.get("name"),
        "telecom": [{"system": "phone", "value": hospital.get("phone")}, {"system": "email", "value": hospital.get("email")}],
        "address": [address]}, content)

def patient_resource(content: ClinicalContent) -> dict:
    patient = content.patient
    identifiers = [{"use": "usual", "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "MR"}]},
                    "system": f"urn:abdm-hospital:{content.organization.get('code', 'local')}:patient", "value": patient.get("patient_code")}]
    if patient.get("abha_verified") and patient.get("abha_number"):
        digits = re.sub(r"\D", "", patient["abha_number"])
        formatted = f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:14]}" if len(digits) == 14 else None
        if formatted:
            identifiers.append({"type": {"coding": [{"system": ABHA_TYPE, "code": "ABHA", "display": "ABHA number"}]},
                                "system": "https://healthid.ndhm.gov.in", "value": formatted})
    birth = patient.get("birth_date")
    if isinstance(birth, int): birth = str(birth)
    gender = {"M": "male", "F": "female", "O": "other", "U": "unknown"}.get(str(patient.get("gender", "U")).upper(), "unknown")
    telecom = [{"system": "phone", "value": "+91" + str(patient["mobile"]), "use": "mobile"}] if patient.get("mobile") else []
    return make_resource("Patient", content.key, patient.get("name", "Patient"), {
        "identifier": identifiers, "active": True, "name": [{"text": patient.get("name")}],
        "telecom": telecom, "gender": gender, "birthDate": birth}, content)

def practitioner_resources(content: ClinicalContent, key: str, doctor: dict) -> tuple[dict, dict]:
    ids = [{"system": f"urn:abdm-hospital:{content.organization.get('code', 'local')}:doctor-registration",
            "value": doctor.get("registration_number")}]
    if doctor.get("hpr_id"): ids.insert(0, {"system": "https://doctor.ndhm.gov.in", "value": doctor["hpr_id"]})
    practitioner = make_resource("Practitioner", key, doctor.get("name", "Doctor"), {
        "identifier": ids, "active": True, "name": [{"text": doctor.get("name"),
          "suffix": [doctor.get("qualification")] if doctor.get("qualification") else []}]}, content)
    role = make_resource("PractitionerRole", key, doctor.get("name", "Doctor"), {
        "active": True, "practitioner": reference(practitioner),
        "organization": {"reference": f"urn:uuid:{resource_id('Organization', content.key)}"},
        "specialty": [{"text": doctor.get("specialization")} ] if doctor.get("specialization") else []}, content)
    return practitioner, role

def encounter_resource(content: ClinicalContent, patient: dict, doctor_role: dict, organization: dict) -> dict | None:
    encounter = content.encounter
    if not encounter: return None
    code = "IMP" if encounter.get("inpatient") else "AMB"
    participant = []
    if doctor_role: participant.append({"individual": reference(doctor_role)})
    return make_resource("Encounter", content.key, "Clinical encounter", {
        "status": encounter.get("status") or "finished",
        "class": {"system": HL7_CODE + "v3-ActCode", "code": code,
                  "display": "inpatient encounter" if code == "IMP" else "ambulatory"},
        "subject": reference(patient), "participant": participant,
        "period": {"start": encounter.get("start"), "end": encounter.get("end")},
        "reasonCode": [{"text": encounter.get("reason")}] if encounter.get("reason") else [],
        "serviceProvider": reference(organization)}, content)

def condition_resource(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None, index: int) -> dict:
    coding = []
    if item.get("code"):
        coding.append({"system": ICD10, "code": item["code"], "display": item.get("code_display")})
    return make_resource("Condition", f"{content.key}-{index}", item.get("text") or "Condition", {
        "clinicalStatus": {"coding": [{"system": HL7_CODE + "condition-clinical", "code": item.get("clinical_status") or "active"}]},
        "verificationStatus": {"coding": [{"system": HL7_CODE + "condition-ver-status", "code": item.get("verification_status") or "provisional"}]},
        "code": {"coding": coding, "text": item.get("text")}, "subject": reference(patient),
        "encounter": reference(encounter) if encounter else None, "onsetDateTime": iso_date(item.get("onset")),
        "note": [{"text": item.get("note")}] if item.get("note") else []}, content)

def allergy_resource(content: ClinicalContent, item: dict, patient: dict, index: int) -> dict:
    return make_resource("AllergyIntolerance", f"{content.key}-{index}", item.get("substance") or "Allergy", {
        "clinicalStatus": {"coding": [{"system": HL7_CODE + "allergyintolerance-clinical", "code": "active"}]},
        "patient": reference(patient), "code": {"text": item.get("substance")},
        "reaction": [{"manifestation": [{"text": item.get("reaction")}]}] if item.get("reaction") else []}, content)

def vital_resource(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None, index: int) -> dict:
    name = item.get("name")
    if name == "blood_pressure":
        components = []
        for key in ("systolic_bp", "diastolic_bp"):
            if item.get(key) is not None:
                title, code, unit, low, high = VITAL_SIGNS[key]
                components.append({"code": {"coding": [{"system": LOINC, "code": code, "display": title}]},
                    "valueQuantity": {"value": float(item[key]), "unit": unit, "system": UCUM, "code": unit}})
        return make_resource("Observation", f"{content.key}-bp-{index}", "Blood pressure", {
            "status": "final", "category": [{"coding": [{"system": HL7_CODE + "observation-category", "code": "vital-signs"}]}],
            "code": {"coding": [{"system": LOINC, "code": "85354-9", "display": "Blood pressure panel"}]},
            "subject": reference(patient), "encounter": reference(encounter) if encounter else None,
            "effectiveDateTime": content.date, "component": components}, content, "ObservationVitalSigns")
    standard_name = {"hr": "pulse", "heart_rate": "pulse", "spo2": "spo2", "oxygen_saturation": "spo2",
                     "rr": "respiratory_rate", "blood_pressure_systolic": "systolic_bp",
                     "blood_pressure_diastolic": "diastolic_bp"}.get(name, name)
    title, code, unit, low, high = VITAL_SIGNS.get(standard_name, (str(name).replace("_", " ").title(), None, item.get("unit"), None, None))
    observation_code = {"coding": [{"system": LOINC, "code": code, "display": title}]} if code else {"text": title}
    try: value = float(item.get("value"))
    except (ValueError, TypeError): value = None
    quantity = {"value": value, "unit": unit or item.get("unit"), "system": UCUM,
                "code": unit or item.get("unit")} if value is not None else None
    profile = "ObservationBodyMeasurement" if standard_name in {"weight", "height"} else "ObservationVitalSigns"
    return make_resource("Observation", f"{content.key}-obs-{index}", title, {
        "status": "final", "category": [{"coding": [{"system": HL7_CODE + "observation-category", "code": "vital-signs"}]}],
        "code": observation_code, "subject": reference(patient), "encounter": reference(encounter) if encounter else None,
        "effectiveDateTime": content.date, "valueQuantity": quantity,
        "valueString": str(item.get("value")) if value is None and item.get("value") is not None else None}, content, profile)

def medication_resource(content: ClinicalContent, item: dict, patient: dict, doctor_role: dict, encounter: dict | None, index: int) -> dict:
    route = str(item.get("route") or "").strip().lower()
    route = ROUTE_ALIASES.get(route, route)
    route_info = ROUTES.get(route)
    frequency = str(item.get("frequency") or "").strip().upper()
    frequency = FREQUENCY_ALIASES.get(frequency, frequency)
    freq_info = FREQUENCIES.get(frequency)
    timing = {"repeat": dict(freq_info[1])} if freq_info and freq_info[1] else {}
    duration = item.get("duration_days")
    if duration is None and item.get("duration"):
        match = re.search(r"(\d+)\s*(day|week)s?", str(item["duration"]), re.I)
        if match: duration = int(match.group(1)) * (7 if match.group(2).lower() == "week" else 1)
    if duration is not None: timing.setdefault("repeat", {})["boundsDuration"] = {"value": int(duration), "unit": "days", "system": UCUM, "code": "d"}
    quantity = item.get("quantity")
    try: quantity = float(quantity) if quantity is not None else None
    except (TypeError, ValueError): quantity = None
    instructions = item.get("instructions")
    dosage = {"text": item.get("dosage"), "patientInstruction": instructions,
              "route": {"coding": [{"system": SNOMED, "code": route_info[1], "display": route_info[0]}]} if route_info else {"text": item.get("route")} if item.get("route") else None,
              "timing": {"repeat": timing["repeat"]} if timing.get("repeat") else
                       {"code": {"text": frequency}} if frequency else None,
              "asNeededBoolean": frequency == "SOS"}
    return make_resource("MedicationRequest", f"{content.key}-{index}", item.get("name", "Medication"), {
        "status": "active", "intent": "order", "medicationCodeableConcept": {"text": item.get("name")},
        "subject": reference(patient), "encounter": reference(encounter) if encounter else None,
        "authoredOn": content.date, "requester": reference(doctor_role), "dosageInstruction": [dosage],
        "dispenseRequest": {"quantity": {"value": quantity}} if quantity is not None else None}, content)

def lab_observation(content: ClinicalContent, item: dict, patient: dict, encounter: dict | None,
                    index: int, panel: str | None) -> dict:
    raw_value = item.get("value")
    try: value_quantity = {"value": float(raw_value), "unit": item.get("unit"), "system": UCUM, "code": item.get("unit")} if raw_value not in (None, "") else None
    except (ValueError, TypeError): value_quantity = None
    interpretation = {"H": "H", "HIGH": "H", "↑": "H", "L": "L", "LOW": "L", "↓": "L",
                       "*": "A", "A": "A", "ABNORMAL": "A", "N": "N", "NORMAL": "N"}.get(str(item.get("flag", "")).upper())
    reference_range = None
    ref = item.get("reference_range")
    if ref:
        match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[-–]\s*(-?\d+(?:\.\d+)?)\s*", str(ref))
        if match:
            reference_range = {"low": {"value": float(match.group(1)), "unit": item.get("unit"), "system": UCUM, "code": item.get("unit")},
                               "high": {"value": float(match.group(2)), "unit": item.get("unit"), "system": UCUM, "code": item.get("unit")}}
        else: reference_range = {"text": str(ref)}
    return make_resource("Observation", f"{content.key}-lab-{index}", item.get("test_name", "Laboratory result"), {
        "status": "final", "category": [{"coding": [{"system": HL7_CODE + "observation-category", "code": "laboratory"}]}],
        "code": {"text": item.get("test_name")}, "subject": reference(patient),
        "encounter": reference(encounter) if encounter else None, "effectiveDateTime": content.date,
        "valueQuantity": value_quantity, "valueString": str(raw_value) if raw_value is not None and value_quantity is None else None,
        "referenceRange": [reference_range] if reference_range else [],
        "interpretation": [{"coding": [{"system": HL7_CODE + "v3-ObservationInterpretation", "code": interpretation}]}] if interpretation else [],
        "note": [{"text": panel}] if panel else []}, content, "ObservationLab")

def report_resource(content: ClinicalContent, report: dict, patient: dict, doctor_role: dict,
                    encounter: dict | None, observations: list[dict], index: int) -> dict:
    report_observations = []
    for number, item in enumerate(report.get("results", [])):
        result = lab_observation(content, item, patient, encounter, f"{index}-{number}", report.get("name"))
        observations.append(result); report_observations.append(reference(result))
    return make_resource("DiagnosticReport", f"{content.key}-{index}", report.get("name") or "Laboratory report", {
        "status": "final", "category": [{"coding": [{"system": SNOMED, "code": "15220000", "display": "Laboratory test"}]}],
        "code": {"text": report.get("name") or "Laboratory report"}, "subject": reference(patient),
        "encounter": reference(encounter) if encounter else None, "effectiveDateTime": content.date,
        "result": report_observations, "conclusion": report.get("conclusion"),
        "resultsInterpreter": [reference(doctor_role)]}, content)

def immunization_resource(content: ClinicalContent, item: dict, patient: dict, doctor_role: dict,
                          encounter: dict | None, index: int) -> dict:
    date_value = iso_date(item.get("date"))
    performer = [{"actor": reference(doctor_role)}] if doctor_role else []
    return make_resource("Immunization", f"{content.key}-{index}", item.get("vaccine", "Immunization"), {
        "status": "completed", "vaccineCode": {"text": item.get("vaccine")}, "patient": reference(patient),
        "encounter": reference(encounter) if encounter else None, "occurrenceDateTime": date_value,
        "doseNumberString": str(item.get("dose_number")) if item.get("dose_number") is not None else None,
        "lotNumber": item.get("lot_number"), "performer": performer}, content)

def attachment_resource(content: ClinicalContent, index: int) -> dict | None:
    attachment = content.attachment
    if not attachment or not attachment.get("data"): return None
    if content.record_type == "PrescriptionRecord":
        return {"resourceType": "Binary", "id": resource_id("Binary", f"{content.key}-{index}"),
                "contentType": attachment.get("content_type"), "data": attachment.get("data")}
    return make_resource("DocumentReference", f"{content.key}-{index}", attachment.get("title", "Clinical document"), {
        "status": "current", "subject": {"reference": f"urn:uuid:{resource_id('Patient', content.key)}"},
        "date": content.date, "content": [{"attachment": {"contentType": attachment.get("content_type"),
          "data": attachment.get("data"), "title": attachment.get("title"), "size": len(base64.b64decode(attachment["data"]))}}]}, content)

SECTION_TYPES = {
    "chief": ("422843007", "Chief complaints"), "allergy": ("722446000", "Allergies"),
    "physical": ("425044008", "Physical examination"), "advice": ("721963009", "Investigation advice"),
    "medication": ("721912009", "Medications"), "followup": ("390906007", "Follow up"),
    "history": ("1003642006", "Medical history"), "investigations": ("721981007", "Investigations"),
    "discharge_medications": ("1003606003", "Medications"), "careplan": ("734163000", "Care plan"),
}

def build_sections(content: ClinicalContent, groups: dict) -> list[dict]:
    code = lambda key: {"coding": [{"system": SNOMED, "code": SECTION_TYPES[key][0], "display": SECTION_TYPES[key][1]}]}
    sections = []
    def add(name, title, entries=None, text=None):
        if entries or text:
            section = {"title": title}
            if name in SECTION_TYPES: section["code"] = code(name)
            else: section["code"] = {"text": title}
            if entries: section["entry"] = entries
            if text: section["text"] = narrative(title, [text])
            sections.append(clean(section))
    if content.record_type in {"OPConsultRecord", "DischargeSummaryRecord"}:
        add("chief", "Chief complaints", groups["conditions"], content.text.get("chief_complaint"))
        add("history", "Medical history", text=content.text.get("history"))
        add("allergy", "Allergies", groups["allergies"])
        add("physical", "Physical examination", groups["observations"], content.text.get("findings"))
        if content.record_type == "OPConsultRecord":
            add("advice", "Investigation advice", groups["orders"])
            add("medication", "Medications", groups["medications"])
            add("careplan", "Treatment plan", text=content.text.get("plan"))
            add("followup", "Follow up", text=content.text.get("follow_up"))
        else:
            add("investigations", "Investigations", groups["reports"])
            add("discharge_medications", "Medications", groups["medications"])
            add("careplan", "Care plan", text=" ".join(filter(None, [content.text.get("hospital_course"), content.text.get("plan"), content.text.get("follow_up")])))
    elif content.record_type == "WellnessRecord":
        add("", "Vital Signs", groups["vital_observations"])
        add("", "Body Measurement", groups["body_observations"])
        add("", "Other Observations", groups["other_observations"])
        add("", "Document Reference", groups["attachment"])
    else:
        title = {"PrescriptionRecord": "Prescription", "DiagnosticReportRecord": "Diagnostic Report",
                 "ImmunizationRecord": "Immunization", "HealthDocumentRecord": "Clinical Document"}.get(content.record_type, "Clinical Record")
        entries = groups["medications"] + groups["reports"] + groups["immunizations"] + groups["conditions"] + groups["attachment"]
        add("", title, entries, content.text.get("notes"))
    if content.record_type in {"OPConsultRecord", "DischargeSummaryRecord"}:
        add("", "Document Reference", groups["attachment"])
    return sections

def build_bundle(content: ClinicalContent, version: int = 1) -> dict:
    resources = []
    def add(kind, key, title, data, profile=None):
        resource = make_resource(kind, f"{content.key}-{key}", title, data, content, profile)
        resources.append(resource)
        return resource
    organization = organization_resource(content); resources.append(organization)
    patient = patient_resource(content); resources.append(patient)
    doctor_resource, doctor_role = practitioner_resources(content, content.key + "-author", content.doctor)
    resources.extend([doctor_resource, doctor_role])
    approving_role = None
    approved_doctor = content.text.get("approving_doctor")
    if approved_doctor and approved_doctor.get("id") != content.doctor.get("id"):
        approver, approving_role = practitioner_resources(content, content.key + "-approver", approved_doctor)
        resources.extend([approver, approving_role])
    encounter = encounter_resource(content, patient, doctor_role, organization)
    if encounter: resources.append(encounter)
    groups = {"conditions": [], "allergies": [], "observations": [], "vital_observations": [],
              "body_observations": [], "other_observations": [], "medications": [], "orders": [],
              "reports": [], "immunizations": [], "attachment": []}
    for index, item in enumerate(content.conditions):
        resource = condition_resource(content, item, patient, encounter, index); resources.append(resource); groups["conditions"].append(reference(resource))
    for index, item in enumerate(content.allergies):
        resource = allergy_resource(content, item, patient, index); resources.append(resource); groups["allergies"].append(reference(resource))
    for index, item in enumerate(content.observations):
        resource = vital_resource(content, item, patient, encounter, index); resources.append(resource)
        group = "body_observations" if item.get("name") in {"weight", "height"} else "vital_observations" if item.get("name") in VITAL_SIGNS or item.get("name") == "blood_pressure" else "other_observations"
        groups[group].append(reference(resource)); groups["observations"].append(reference(resource))
    for index, item in enumerate(content.medications):
        resource = medication_resource(content, item, patient, doctor_role, encounter, index); resources.append(resource); groups["medications"].append(reference(resource))
    for index, item in enumerate(content.orders):
        resource = add("ServiceRequest", f"order-{index}", item.get("name", "Investigation"), {
            "status": "active", "intent": "order", "code": {"text": item.get("name")},
            "subject": reference(patient), "encounter": reference(encounter) if encounter else None,
            "requester": reference(doctor_role), "authoredOn": content.date})
        groups["orders"].append(reference(resource))
    for index, report in enumerate(content.reports):
        resource = report_resource(content, report, patient, doctor_role, encounter, resources, index)
        resources.append(resource); groups["reports"].append(reference(resource))
    for index, item in enumerate(content.immunizations):
        resource = immunization_resource(content, item, patient, doctor_role, encounter, index)
        resources.append(resource); groups["immunizations"].append(reference(resource))
    attachment = attachment_resource(content, 0)
    if attachment:
        resources.append(attachment); groups["attachment"].append(reference(attachment))
    author = reference(doctor_role)
    attesters = [{"mode": [{"system": HL7_CODE + "composition-attestationmode", "code": "legal"}],
                  "time": content.date, "party": author}]
    if approving_role:
        attesters.append({"mode": [{"system": HL7_CODE + "composition-attestationmode", "code": "professional"}],
                          "time": content.date, "party": reference(approving_role)})
    type_code, type_display = COMPOSITION_TYPES[content.record_type]
    composition_type = {"text": type_display} if not type_code else {
        "coding": [{"system": SNOMED, "code": type_code, "display": type_display}], "text": type_display}
    composition = make_resource("Composition", content.key, content.title, {
        "status": "final", "identifier": {"system": "urn:ietf:rfc:3986", "value": f"urn:uuid:{resource_id('Composition', content.key)}"},
        "type": composition_type, "subject": reference(patient), "encounter": reference(encounter) if encounter else None,
        "date": content.date, "author": [author], "attester": attesters, "title": content.title,
        "custodian": reference(organization), "section": build_sections(content, groups)}, content)
    resources.insert(0, composition)
    entries = [{"fullUrl": f"urn:uuid:{resource['id']}", "resource": resource} for resource in resources]
    bundle = {"resourceType": "Bundle", "id": resource_id("Bundle", f"{content.key}-v{version}"),
        "meta": {"versionId": str(version), "profile": [PROFILE_BASE + "DocumentBundle"]}, "identifier": {
            "system": "urn:ietf:rfc:3986", "value": f"urn:uuid:{resource_id('Bundle', content.key)}-v{version}"},
        "type": "document", "timestamp": datetime.now(timezone.utc).isoformat(), "entry": entries}
    return clean(bundle)

