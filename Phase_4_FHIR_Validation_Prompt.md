# Phase 4 coding prompt — FHIR R4 document bundles and HL7 validation

## Current assignment

Implement FHIR R4 document generation, the seven pinned ABDM profiles, local pre-checks, official HL7 validation and export. Implement only Phase 4.

**Prerequisites:** Phases 1–3 must pass. Approved consultations, prescriptions and reviewed documents must be available.

**Expected application files to create or update (only as needed):** backend/app/fhir.py, existing models.py, schemas.py, documents.py, config.py, main.py and manage.py; backend/setup_validator.ps1; existing frontend/records_pages.py and clinical_pages.py; migration and Phase 4 tests.

Act as an experienced Python developer teaching a beginner-to-intermediate Python developer. Work directly in the existing project directory. Do not merely provide sample snippets; implement and test the actual working project. Do not recreate completed files or overwrite unrelated work.

This is a standalone extract of the master specification: its common sections describe the complete system for context, but only the phase detailed below is in scope. Later-phase functionality mentioned in common sections is not to be implemented early. Apply future-only settings or helpers only when this phase requires them. Any reference to another phase means reuse already implemented behaviour or defer future functionality until that phase. The explicit compact physical layout takes precedence over logical filenames.

---

## Implementation instructions — read before writing any code

You are a senior Python developer building this system for a junior developer who should be able to understand, explain, debug and extend every important part. Implement real working code, not a tutorial-only skeleton. Use beginner-to-intermediate Python, a compact folder structure and the minimum practical number of lines of code. The goal is **simple, readable, working software**, not code golf or enterprise architecture for its own sake.

### A. Coding level and style (mandatory)

- Prefer ordinary `def` functions, variables, lists, dictionaries, sets, tuples, `if/elif/else`, `for` loops, straightforward comprehensions, `try/except`, and context managers. Use clear names such as `patient`, `hospital_id`, `get_patient`, `verify_consent`.
- Use basic classes for SQLAlchemy models, Pydantic schemas and settings, because these frameworks need them. Keep framework-required types, decorators and dependencies. Otherwise prefer functions over classes. Use basic type hints for inputs and return values where they clarify the code.
- Prefer synchronous FastAPI route functions and standard SQLAlchemy sessions for ordinary database work. Use `async` only where an integration truly needs it; use FastAPI `BackgroundTasks` for document extraction as specified. No Celery, Redis, message broker, microservices or additional servers unless explicitly requested.
- Avoid metaclasses, custom decorators (beyond framework-required ones), complex inheritance, unnecessary abstract base classes, custom dependency containers, repositories layered over the ORM, factory patterns, generic service classes, plugin systems, dynamic code generation, nested lambdas and clever one-liners. Use the required framework schemas and small shared helpers rather than building new abstractions. Existing specification requirements such as the clinical record mixin, generic pagination/review schemas and permission dependency factory can remain simple framework-level exceptions.
- Use normal parameterized SQLAlchemy queries; no string interpolation into SQL. Use standard library functions or established dependencies for dates, regular expressions, authentication and cryptography. Never implement cryptographic primitives yourself.
- Keep meaningful error handling, input validation, authentication, permission checks, hospital isolation and auditing. Use early returns or guards when they reduce nesting. Catch expected exceptions specifically, and do not silently swallow errors.
- Keep functions focused: aim for 10–35 lines where practical. Split only when a function has multiple responsibilities or repeated logic. Longer FHIR/OCR mappings may be necessary. No arbitrary maximum that damages readability.
- Comments should explain important business logic or security decisions, not obvious Python syntax. Short docstrings for complex functions are useful. No verbose AI-style comments or decorative section banners.

### B. Reduce lines and files without reducing functionality

1. Reuse `get_or_404`, `require`, `audit`, pagination, clinical status transition helpers and shared Streamlit API functions. Implement each common operation once.
2. Group related routes with `APIRouter`. Keep the direct database query inside the route when it is simple. Extract a helper when logic is reused, difficult to test or genuinely complex. Do not add a controller/service/repository layer for every entity.
3. Store clinical terminology and role-permission mappings in readable dictionaries. Reuse them instead of repeating conditional blocks. Avoid excessive abstraction just to remove a few lines.
4. Use SQLAlchemy relationships, Pydantic validation and FastAPI's dependency injection as intended rather than manually reimplementing their features. Keep response schemas that protect against leaking sensitive fields.
5. Use Streamlit's built-in `st.form`, `st.columns`, `st.tabs`, `st.dataframe`, `st.data_editor`, `st.selectbox`, `st.file_uploader`, `st.metric` and `st.download_button`. Use a common API wrapper and simple page functions. Avoid custom JavaScript, HTML/CSS frameworks, duplicating forms, or creating individual files for every small widget.
6. Do not install extra packages for functionality already supplied by the selected stack or standard library. Keep separate frontend and backend `requirements.txt` files.
7. Never reduce lines by compressing several statements onto one line, deleting tests, skipping migrations, omitting FHIR resources, removing consent scope checks, or returning fake success. A smaller number of readable lines is preferable to a smaller number of characters.
8. Do not impose a fixed total LOC limit or falsely claim a minimum is mathematically optimal. Measure application Python files/lines separately from tests, generated migrations, sample data and documentation after each phase; explain any necessary growth.

### C. Phase-by-phase working process

- First read the complete specification below and inspect the existing workspace. If this is a fresh project, create only the Phase 1 files needed. If files already exist, reuse compatible code and do not overwrite unrelated changes. Do not duplicate features or restructure working modules unnecessarily.
- Before implementing each phase, give a short explanation of its goal, the real problem solved, the backend-to-frontend data flow, the tables and API routes required, and the files to create or update. Then implement the phase in the workspace.
- Within each phase: implement settings/database and schemas first, then business functions and API routes, then frontend screens, then tests. Run migrations and test the backend before connecting the UI. Keep the previously completed features working.
- Run the relevant tests, including negative cases and cross-hospital checks. Fix failures. Do not mark a phase complete because the code looks correct; report actual test output. If an external key, validator, dependency or network service is unavailable, state the blocker, run offline tests where possible and mark the external acceptance check as pending. Do not fabricate a passing integration test or validation status.
- After the current phase, show the updated folder tree, files created/modified, concise implementation explanation, exact Windows PowerShell commands to run and test, actual test results, known limitations, application file/line counts, and a short explanation of how the implementation stays simple.
- Stop after completing the requested phase and its acceptance criteria. If no phase is specified, start with Phase 1 only. Continue to the next phase only when I ask and all mandatory checks for the previous phase have passed. Never prebuild future phases or leave unused placeholder files. If asked for all five at once, still implement and validate sequentially.

### D. Safety and scope — higher priority than fewer lines

This is a **local, synthetic-data educational/demo hospital platform**, not a production-certified ABDM integration. Use the original specification's simulated gateway, consent manager and ABHA registry. Show `SIMULATION` in the UI and never claim successful live NHA integration or regulatory compliance. Do not submit real patient data to OCR.space or any external service. Use established crypto libraries and verify the specified interoperability test vectors; enforce unique AES-GCM key/nonce pairs (fresh encryption key material per record as specified), authenticated sessions, consent scope and retention. If interoperability cannot be established, report it, do not label it verified.

Keep all clinical and security behaviour in the specification. Interpret the public-endpoint rule with the documented authenticated account-management routes (`/me`, logout, password change and MFA) using session-user checks so that MFA setup is possible; all domain endpoints require named permissions. Only return credentials that the documented authenticated protocol explicitly requires (login JWT or temporary MFA setup secret, delivered only to the authorized client); never log them or disclose server-held secrets. Preserve the explicit prescription cancellation transition while preventing edits to approved clinical content; cancelled records must not remain eligible for new FHIR generation or HIP sharing. Audit field names and metadata, not patient field values. Keep the original FHIR/ABDM version pins as project requirements, not assertions that they are the latest available standards. If a requirement conflicts with another or cannot be safely implemented, identify the conflict and choose the least permissive safe behaviour, explaining it before proceeding.

**Priority order:** patient safety and security → correct specified behaviour and test results → readability → fewer files → fewer lines. The compact physical structure in section 0.3 supersedes any original per-component file names in later sections. Exact endpoint names, database fields, status values, permissions, workflow rules and acceptance criteria remain binding unless a clearly stated safety clarification above applies.

---

## 0. What you are building

A **local hospital system** for India that keeps its own clinical records and exchanges them through India's
**Ayushman Bharat Digital Mission (ABDM)**, always under the **patient's consent**. One installation can host
**several hospitals** on one network. Each hospital is both:

- a **Health Information Provider (HIP)**: it shares its own records with other hospitals, and
- a **Health Information User (HIU)**: it requests a patient's records held at other hospitals.

It also has **document OCR**: staff upload old paper records (PDF, scans, phone photos, DOCX, TXT). OCR reads them,
rules split the text into fields, staff review the fields, and a doctor approves. Every approved record becomes a
**FHIR R4 document Bundle** that follows the ABDM (NRCES `ndhm.in`) profiles and is checked with the official HL7
FHIR validator.

| Area | Summary |
|---|---|
| Hospital | Hospital profile, staff accounts, doctors, role-based permissions, audit log, cookie/Bearer sessions with idle timeout, optional TOTP two-step sign-in, network administrator over all hospitals |
| Patients | Registration with duplicate checks, search, ABHA identifiers that are never trusted until verified |
| Clinical | Consultations (vitals, diagnoses with ICD-10), prescriptions with doctor approval, medical history |
| Document OCR | Upload → OCR.space → rule-based field extraction → staff review → doctor approval |
| FHIR | FHIR R4 4.0.1 document Bundles for the 7 ABDM record types (IG `ndhm.in` 6.5.0), local pre-checks + HL7 validator |
| ABDM HIP | ABHA verification, care contexts, linking, consent checks, encrypted sharing |
| ABDM HIU | Consent requests, artefact validation, encrypted retrieval, sealed storage, retention/erasure, timeline, lab trends |
| Patient portal | Patient signs in with their ABHA address, sees their approved records from every hospital, approves/denies/revokes consent, approves sharing basic details |

### 0.1 Non-negotiable principles (apply in every phase)

1. **Hospital isolation.** Every hospital user sees only their own hospital's data. Every lookup by id checks
   `obj.hospital_id == user.hospital_id` and returns **404** (not 403) otherwise.
2. **Permission on every endpoint.** Every endpoint except `/api/health` and `/api/auth/login` requires a named
   permission. No endpoint is reachable without one.
3. **OCR only suggests.** OCR never writes clinical records, never approves anything, never decides access.
   People review, a doctor approves.
4. **Only the patient consents.** No staff, doctor or administrator account can grant, deny or revoke consent or
   approve sharing of basic details. (A config flag `ALLOW_STAFF_CONSENT_SIMULATION`, default `false`, may enable
   staff "simulate patient" buttons for demos/tests only.)
5. **ABHA is never trusted until verified** (by ABDM link token, ABDM profile share or an explicit staff check).
6. **Audit everything important**, but audit logs store ids, field names, counts and actions, **never patient
   details** (no names, mobiles, diagnoses in `details`).
7. **Plain-language errors.** Users see clear messages (`"Chief complaint is required before finalizing"`).
   Unexpected errors return a generic 500 without internals.
8. **No secrets in code or logs.** Secrets come only from `backend/.env` (gitignored). Link tokens, keys, OTPs,
   passwords are never returned or logged. Access logs drop query strings.
9. **All times are stored as naive UTC** (`datetime.now(timezone.utc).replace(tzinfo=None)`), and serialized with
   a UTC timezone in API responses.
10. **All demo data is synthetic.** No real patients anywhere.

### 0.2 Tech stack (use exactly this)

- **Backend:** Python 3.11+, FastAPI, Pydantic 2 + pydantic-settings, SQLAlchemy 2 (typed `Mapped[...]` models),
  Alembic migrations, SQLite by default (`DATABASE_URL` switchable to PostgreSQL), PyJWT, `cryptography`, `httpx`,
  Pillow, python-multipart, uvicorn, pytest.
- **Frontend:** Streamlit **≥ 1.57** (multipage via `st.navigation` / `st.Page`), `requests`, pandas.
- **External:** OCR.space API (document OCR), HL7 FHIR Validator CLI 7.x on a bundled Java 21 runtime, FHIR
  terminology server `https://tx.fhir.org`.

### 0.3 Compact repository layout (mandatory physical structure)

Use the following as the default final structure. Create files only when their phase needs them. Do not create empty folders, placeholders, duplicate routers, one-function files, or a file for every screen. Related features belong together, but keep independent security and domain boundaries clear.

```text
ABDM-Hospital/
├── README.md
├── .gitignore
├── database/                     # local hospital.db, ignored; .gitkeep
├── prescription/                 # five synthetic OCR samples
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── migrations/               # Alembic-generated migration files
│   ├── init_db.py                # migrations and idempotent seeding
│   ├── manage.py                 # network admin, password reset, reseal, demo seeding, FHIR conformance
│   ├── setup_validator.ps1       # Java and HL7 validator setup
│   ├── pytest.ini
│   ├── tests/                    # one test file per phase + shared fixtures when needed
│   └── app/
│       ├── main.py               # FastAPI, middleware, router registration
│       ├── config.py             # settings and environment variables
│       ├── database.py           # engine, sessions, Base, get_db
│       ├── models.py             # all SQLAlchemy database models
│       ├── schemas.py            # Pydantic schemas and clinical constants
│       ├── security.py           # auth routes, roles, permissions, sessions, passwords, TOTP, sealing
│       ├── services.py           # common query, audit, pagination and lifecycle helpers
│       ├── hospital.py           # hospital, network, staff, doctors, dashboard, audit routes
│       ├── clinical.py           # patient, consultation, prescription, history routes
│       ├── documents.py          # upload, OCR client, rules, review and approval routes
│       ├── fhir.py               # pure mapping functions, source loading, validation and FHIR routes
│       ├── abdm.py               # HIP, HIU, gateway simulator, consent, patient portal and profile routes
│       └── demo.py               # synthetic hospitals, patients, staff and ABHA registry
└── frontend/
    ├── requirements.txt
    ├── .streamlit/config.toml    # simple clinical theme
    ├── streamlit_app.py          # entry, login gate, sidebar, navigation
    ├── api.py                    # shared HTTP client
    ├── ui.py                     # reusable forms, pickers, tables and messages
    ├── hospital_pages.py         # login, account, dashboard, administration, audit
    ├── clinical_pages.py         # patients, consultations, prescriptions, history
    ├── records_pages.py          # OCR review and FHIR screens
    └── abdm_pages.py             # HIP, HIU, consent and patient portal screens
```

**Physical-file budget:** aim for about 13 backend application Python files and 7 frontend Python files, excluding migrations, tests, configuration, setup scripts and sample documents. This is a target, not a reason to create an unreadable giant file. If a module becomes difficult to understand, especially ABDM or FHIR, make the smallest justified split (e.g. `hip.py` and `hiu.py`) and explain the decision before doing it. Do not sacrifice a required workflow to meet a line or file count.

**Logical module references in this specification:** later sections describe named components and screens. Their original filenames are logical labels, NOT instructions to generate additional files. Use these mappings consistently:

| Logical component | Actual file |
|---|---|
| Auth router, MFA, sealing | `backend/app/security.py` |
| Hospital, network, staff, doctors, dashboard, audit routers | `backend/app/hospital.py` |
| Patient, consultation, prescription, terminology and history routers | `backend/app/clinical.py` |
| OCR engine, parser, extraction and documents router | `backend/app/documents.py` |
| FHIR mapping engine and FHIR router | `backend/app/fhir.py` |
| HIP, HIU, ABHA profile, portal, simulation | `backend/app/abdm.py` |
| Login, dashboard, account, staff, doctors, hospital profile, audit, network pages | `frontend/hospital_pages.py` |
| Patients, registration, patient detail/history, consultations, prescriptions | `frontend/clinical_pages.py` |
| Documents and FHIR list/detail pages | `frontend/records_pages.py` |
| HIP, HIU, my records, my consents pages | `frontend/abdm_pages.py` |
| Patient form, staff admin widgets, ABHA fetch widget | `frontend/ui.py` (or the relevant existing page module if not reused) |

Use `APIRouter` in each backend domain file and register it once in `main.py`; preserve every endpoint path and permission. Use plain named functions as Streamlit pages with `st.Page(function, title=..., url_path=...)`. Multiple pages can be in the same Python file. Preserve all navigation and detail screens, including query parameters. Do not import database models in the frontend or call the database directly from Streamlit.

Consolidate the original Python scripts into a single `backend/manage.py` using standard-library `argparse` subcommands: `create-network-admin`, `reset-password`, `reseal-records`, `fhir-conformance`, `seed-shared-records`, `seed-more-patients`. Preserve each script's behaviour, arguments and safety checks; update README and tests to use these commands. Keep `setup_validator.ps1` in `backend/` and `python init_db.py --demo` unchanged. Later references to the original individual script names mean these subcommands. Avoid unnecessary assets; use Streamlit's built-in icons and theme instead of separate logo/icon files.

### 0.4 Global backend conventions

- All routers are mounted under the prefix **`/api`**. `GET /api/health` → `{"status": "ok"}`.
- **Pagination:** list endpoints take `page` (≥1, default 1) and `page_size` (1–100, default 20) and return
  `{"items": [...], "total": n, "page": p, "page_size": s}` (generic `Page[T]` schema).
- **Helpers in `services.py`:**
  - `audit(db, user, action, entity_type=None, entity_id=None, details=None, request=None, hospital_id=None)` →
    adds an `AuditLog` row (`hospital_id` defaults to the user's; `ip_address` from `request.client.host`).
  - `get_or_404(db, Model, id, hospital_id)` → 404 `"<Model> not found"` if missing or other hospital.
  - `get_in_status(db, Model, id, hospital_id, *allowed, action=...)` → also 409
    `"Cannot <action>: record is <status>"` when status not allowed.
  - `mark_approved(record, user)` → status `approved`, clear `status_reason`, set `approved_by_id`, `approved_at`.
  - `current_doctor(db, user)` → the active `Doctor` linked to this user, else 403
    `"Your account is not linked to an active doctor profile"`.
  - `changed_fields(obj, data)` → applies changes, returns changed field names for audit (never patient values).
  - `name_similarity(a, b)` → max of `SequenceMatcher` ratio on normalized names and on token-sorted names.
- **HTTP status codes:** 401 not signed in / session ended; 403 no permission; 404 not found or other hospital;
  409 wrong state / duplicate / conflict; 413 too large; 415 bad file type; 422 validation or business rule;
  429 throttled.
- **Clinical record lifecycle** (mixin `ClinicalRecord` shared by consultations, prescriptions, documents):
  columns `status` (default `draft`), `status_reason`, `created_by_id`, `approved_by_id`, `approved_at`,
  `created_at`, `updated_at`, and properties `created_by_name`, `approved_by_name`. States:
  `draft → pending_approval → approved`; `pending_approval → rejected (reason)`; `rejected → pending_approval`
  (after fixing); `draft|pending_approval(|rejected) → cancelled (reason)`. `approved` records are locked.

### 0.5 Global frontend conventions

- `api.py`: `BASE_URL = env ABDM_API_URL or "http://127.0.0.1:8000/api"`, timeout 900 s (OCR and HL7 validation
  can take minutes). Sends `Authorization: Bearer <token>` from `st.session_state.auth`. On **401** (outside
  `/auth/`), clear the session, store "Your session ended. Please sign in again." and rerun → login page.
  `ApiError(message, status, code, detail)` turns FastAPI errors into readable text (dict `detail` with `message`,
  `requirements` list joined with `; `, duplicates; list `detail` → `"field: msg; ..."`). Helpers: `get`, `post`,
  `put`, `patch`, `delete`, `get_bytes`, `upload`, `login`, `logout(everywhere)`, `refresh_user`.
- `streamlit_app.py`: refuse to run on Streamlit < 1.57 with a clear message; `set_page_config(layout="wide")`;
  use a simple built-in title; if not signed in show only the hidden-nav **Sign in** page. Otherwise build the sidebar menu from a
  `MENU` table of `(permission, page function, title, material icon, help text)` grouped into sections
  (`""`, `Clinical`, `Records`, `ABDM`, `Administration`, `Account`), showing only pages the user's permissions
  allow (`ui.can(permission)` checks `user["permissions"]`). Detail pages (patient, history, consultation,
  prescription, document, FHIR record, network hospital) are registered as hidden pages opened with
  `?id=...` query params. If `user.mfa_setup_required`, show **only** the account page with a warning.
  Sidebar card: user's name, role name, hospital name, **Sign out** button.
- `ui.py`: `can()`, `user()`, `go(page, **params)`, `query_id()`, `flash()/show_flash()`, `run(fn, done_msg)`
  (calls API, shows error or success), `load(fn)` (stop page on error), `reason_dialog(title, path, done)`
  (`st.dialog` asking for a reason ≥ 3 chars), date formatting, `status_badge` (colour per status), `abha_badge`,
  `patient_banner`, `patient_picker` (search box → select), `pager`, `paged_table`, `metric_row`, `lab_trend`
  (chart), `fhir_button`.
- Theme (`.streamlit/config.toml`): clinical teal brand with light and dark themes, primary `#0F766E` (light) /
  `#2DD4BF` (dark), Inter font, JetBrains Mono for code, 8 px radius, widget and sidebar borders on.

---

---

## PHASE 4 — FHIR R4 document bundles and HL7 validation

**Goal:** every approved consultation, prescription or document can be turned into a FHIR R4 **document Bundle**
following the ABDM NRCES profiles (IG `ndhm.in` **6.5.0**), checked locally and with the official HL7 validator.
Only records whose current version validates are eligible for sharing (Phase 5).

### 4.1 Table

**fhir_records**: `id`, `hospital_id`, `patient_id`, `source_type` (`consultation|prescription|document`),
`source_id` (unique together with source_type), `record_type`, `title`, `version`(int), `bundle`(JSON),
`prechecks`(JSON list), `validation_status` (`not_validated|valid|invalid|error`), `validation_issues`,
`validator`(string), `validated_at`, `generated_by_id`, `generated_at`. Property `hip_eligible` =
`validation_status == "valid"`.

### 4.2 Pure mapping engine (`app/fhir.py`) — no database access, no business rules

- Constants: `FHIR_VERSION="4.0.1"`, `IG_PACKAGE="ndhm.in#6.5.0"`, profile base
  `https://nrces.in/ndhm/fhir/r4/StructureDefinition/`, systems SNOMED `http://snomed.info/sct`, LOINC
  `http://loinc.org`, UCUM `http://unitsofmeasure.org`, ICD-10 `http://hl7.org/fhir/sid/icd-10`, HL7 code systems
  `http://terminology.hl7.org/CodeSystem/`.
- Input `ClinicalContent` (Pydantic): `record_type` (one of the 7), `key` (e.g. `consultation-12`), `title`,
  `date`, `encounter?` {start, end, reason, inpatient, status}, lists `conditions, allergies, observations,
  medications, orders, reports, immunizations`, `attachment?` {content_type, data(base64), title}, `text` dict
  (chief_complaint, history, findings, plan, follow_up, notes, hospital_course).
- Deterministic resource ids: `uuid5(NAMESPACE_URL, f"abdm-hospital/{kind}/{key}")`; references are
  `urn:uuid:<id>`. Every resource gets `meta.profile` (NRCES profile) and a generated XHTML narrative
  (`text.div`, HTML-escaped). Drop empty values.
- **Organization**: identifier PRN `https://facility.ndhm.gov.in` = HFR ID if set, else local
  `urn:abdm-hospital:<code>:organization`.
- **Patient**: identifier MR (local patient code); plus ABHA identifier (system `https://healthid.ndhm.gov.in`,
  formatted `NN-NNNN-NNNN-NNNN`, type code `ABHA` from `https://nrces.in/ndhm/fhir/r4/CodeSystem/ndhm-identifier-type-code`)
  **only if the ABHA is verified**; name text, mobile `+91…`, gender, birthDate (DOB or year).
- **Practitioner** (HPR ID `https://doctor.ndhm.gov.in` if set + local registration number) and
  **PractitionerRole** (author at organization, specialty).
- **Encounter**: class AMB (outpatient) or IMP (inpatient), period, reason, serviceProvider.
- **Condition**: clinical/verification status codings, ICD-10 coding only if verified (see 4.3), text, onset, note.
- **AllergyIntolerance**, **Observation** vital signs (category vital-signs, LOINC from VITAL_SIGNS, UCUM
  quantities; systolic+diastolic as one **BP panel `85354-9`** with components; in Wellness records use profiles
  `ObservationVitalSigns` / `ObservationBodyMeasurement` for weight/height) and other observations by name.
- **MedicationRequest**: medication text, dosage text, `timing.repeat` from FREQUENCIES with `boundsDuration` days,
  `asNeededBoolean` for SOS, route coded in SNOMED, patient instruction, dispense quantity, requester.
- **ServiceRequest** (investigation orders), **DiagnosticReport** (profile `DiagnosticReportLab`, category SNOMED
  15220000 Laboratory test) with lab **Observations** (category laboratory, value quantity or string, reference
  range low/high/text, interpretation H/L/A/N in `v3-ObservationInterpretation`), conclusion,
  resultsInterpreter (approving doctor). Lab tests are identified **by name only** (no LOINC) — allowed by the ABDM
  lab profiles; vital signs keep fixed LOINC codes.
- **Immunization** (vaccine text, occurrence date YYYY/YYYY-MM/YYYY-MM-DD, dose number, lot), **DocumentReference**
  (original file as base64 attachment) or **Binary** (for prescriptions).
- **Composition** types (SNOMED): OPConsultRecord 371530004 "Clinical consultation report"; PrescriptionRecord
  440545006 "Prescription record"; DiagnosticReportRecord 721981007 "Diagnostic studies report";
  DischargeSummaryRecord 373942005 "Discharge summary"; ImmunizationRecord 41000179103 "Immunization record";
  HealthDocumentRecord 419891008 "Record artifact"; WellnessRecord uses text "Wellness Record".
- **Sections**: OP consult → Chief complaints (422843007), Allergies (722446000), Physical examination (425044008),
  Investigation advice (721963009), Medications (721912009), Follow up (390906007), Document reference. Discharge
  summary → Chief complaints, Allergies, Medical history (1003642006), Physical examination, Investigations
  (721981007), Medications (1003606003), Care plan (734163000), Document reference. Wellness → Vital Signs, Body
  Measurement, Other Observations, Document Reference. Prescription / Diagnostic report / Immunization / Health
  document → one section with their entries. Omit empty sections.
- Composition: status final, title, identifier, date, subject, encounter, author, attester (legal = author's
  PractitionerRole) **plus every doctor not otherwise referenced (e.g. a different approving doctor) as a
  professional attester** — otherwise validation fails ("not reachable from the Composition"); custodian.
- **Bundle**: `type: "document"`, `meta.versionId` = record version, `meta.profile` = `DocumentBundle`,
  identifier, timestamp, entries `[Composition, Patient, Practitioner(s), PractitionerRole, Organization,
  …resources]` each with `fullUrl: urn:uuid:<id>`.

### 4.3 Sources → ClinicalContent (`routers/fhir.py`)

Only records with status `approved` (409 otherwise). A record with no responsible doctor → 422.

- **Consultation** → OPConsultRecord (`key consultation-<id>`, date = approved_at): encounter (visit, reason),
  conditions, vitals, medications from **approved prescriptions of the same doctor** for that consultation, text
  sections, follow-up `"Review on YYYY-MM-DD."`.
- **Prescription** → PrescriptionRecord: encounter status finished/in-progress, medications, notes.
- **Document** → by document type (`prescription→PrescriptionRecord, lab_report→DiagnosticReportRecord,
  opd_consultation→OPConsultRecord, discharge_summary→DischargeSummaryRecord, immunization→ImmunizationRecord,
  wellness→WellnessRecord`, others → HealthDocumentRecord), using **only non-rejected reviewed values**: dates must be
  `YYYY-MM-DD` (else warning, unused); normalize route words (po/by mouth→oral, intravenous→iv, s/c→sc, eye→
  ophthalmic …) and frequency words (1-0-1→BD, tid→TDS, prn→SOS …) or keep free text; duration `x 5 days` /
  `2 weeks` → days; lab reference range `a - b` → low/high else text; flags (H/HIGH/↑, L/LOW/↓, */A/ABNORMAL,
  N/NORMAL); one panel name → report name else "Laboratory report"; attach the original file; approving doctor as
  extra doctor.
- **ICD-10**: look up the display on the terminology server (`GET {FHIR_TX_SERVER}/r4/CodeSystem/$lookup?system=…&code=…`,
  cached, 20 s timeout). If the code cannot be verified, export the diagnosis **as text only** and add a warning.

### 4.4 Checks and validation

- **Pre-checks** (instant, local): bundle type `document` with Composition first; every `urn:uuid` reference
  resolves inside the bundle; required elements — DiagnosticReport: result, conclusion, resultsInterpreter;
  MedicationRequest: dosageInstruction, requester; Immunization: occurrenceDateTime; Composition: section, author.
  Source warnings become `warning` issues. Issue shape `{severity, category, message, location}`.
- **HL7 validator**: `java -jar validator_cli.jar bundle.json -version 4.0.1 -ig ndhm.in#6.5.0 -tx <FHIR_TX_SERVER>
  -output outcome.json` in a temp dir, timeout 900 s. Java = `JAVA_PATH`, else `backend/tools/jdk-*/bin/java(.exe)`,
  else `java`. Map OperationOutcome issues (fatal→error) with a readable location (`Bundle.entry[n]` → resource
  description). Status `invalid` if any error else `valid`; `error` if the validator is missing/can't run (with a
  message to run the setup script). Validator string records tool version, FHIR version, IG and terminology server.
- `setup_validator.ps1` downloads a Java 21 JDK and the HL7 `validator_cli.jar` into `backend/tools/`
  (gitignored) and pre-loads the IG. `FHIR_TX_SERVER=n/a` = offline (no code checks).

### 4.5 Endpoints (`/api/fhir`)

- `GET /records` (fhir:read) filters `patient_id`, `validation_status`, `source_type`; paged.
- `POST /records` `{source_type, source_id}` (fhir:generate): build; if a record exists for that source,
  **increment version** and reset validation to `not_validated`; store pre-checks; audit `fhir.generate`.
- `GET /records/{id}`; `POST /records/{id}/validate` (fhir:generate, audit status/version/error count);
  `GET /records/{id}/download` → `application/fhir+json` attachment `<type>-<source>-<id>-v<version>.json`
  (audit `fhir.download`).
- Document approval (Phase 3) now calls `store_record` automatically.

### 4.6 Frontend

- `fhir_records.py`: table (title, patient, record type, source, version, validation badge, HIP eligible).
- `fhir_record.py`: summary, pre-check issues, **Validate** button (shows spinner — takes ~1 minute), HL7 issues
  table, resource list, JSON viewer, download button. "Generate FHIR" buttons (`ui.fhir_button`) on approved
  consultations, prescriptions and documents.

### 4.7 Acceptance criteria

- [ ] `python manage.py fhir-conformance` builds one bundle for each of the 7 record types and all validate with **0 errors** (HL7 validator 7.x, FHIR 4.0.1, ndhm.in#6.5.0).
- [ ] Bundles from real workflows (consultation + prescription, approved OCR documents of each type) validate.
- [ ] Unapproved sources → 409; regeneration increments the version and resets validation.
- [ ] Unverified ABHA is never put in the Patient resource; an unverifiable ICD-10 code becomes text + warning.
- [ ] Pre-checks catch dangling references and missing required elements. Tests that need Java are marked so they can be skipped (`pytest -k "not hl7"`).

---

## Required local run commands (Windows PowerShell)

Document these in README and verify them in the actual environment where possible. From the project root:

```powershell
cd backend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Configure a strong JWT secret, admin password and other required settings in .env.
python init_db.py --demo
python -m uvicorn app.main:app --reload --port 8000
```

In another terminal from the project root:

```powershell
cd frontend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

From `backend/` with its virtual environment active, run `python -m pytest` and the quick subset `python -m pytest -k "not hl7 and not e2e"`. Run the validator setup and management subcommands only when the relevant phase is reached. Document local HTTP versus production HTTPS cookie settings; do not turn off production security to make the demo run.

---

## Phase 4 completion and handoff

1. Run the previous phase tests (if any), the current phase acceptance tests and the appropriate regression checks. Report actual commands and results. Never claim tests or external integrations passed unless executed successfully.
2. Provide the updated directory tree, files added/modified, API and database changes, a concise workflow explanation and a short manual test walkthrough.
3. Count application Python files and lines separately for frontend and backend; exclude tests, migrations, sample data and third-party code. Explain any justified extra files or complexity.
4. Provide Windows PowerShell run/test commands and disclose limitations, missing credentials or external dependencies. Do not reset an existing database or replace an existing `.env` during setup.
5. Stop after Phase 4. Do not start Phase 5 until I provide the next prompt and the current mandatory checks pass.
