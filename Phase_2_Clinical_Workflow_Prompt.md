# Phase 2 coding prompt — Patients and the clinical workflow

## Current assignment

Extend the existing Phase 1 project with patient registration, ABHA verification, consultations, prescriptions and history. Implement only Phase 2.

**Prerequisites:** Phase 1 must be working: verify login, roles, hospital isolation and migrations before changes.

**Expected application files to create or update (only as needed):** backend/app/clinical.py and existing models.py, schemas.py, services.py, hospital.py, demo.py and main.py as needed; frontend/clinical_pages.py and existing shared helpers/navigation; a migration and Phase 2 tests.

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

## PHASE 2 — Patients and the clinical workflow

**Goal:** register and search patients (with duplicate detection and ABHA fields), run consultations with vitals
and diagnoses, write prescriptions with doctor approval, and show the patient's medical history.

### 2.1 Tables

- **patients**: `id`, `hospital_id`, `patient_code`(30, unique, format `<HOSPITALCODE>-<id:06d>` e.g. `CGH-000004`),
  `full_name`(indexed), `date_of_birth`(nullable), `year_of_birth`(required), `gender`(1: `M|F|O|U`),
  `mobile`(10, indexed), `address_line`, `city`, `state`, `pincode`, `abha_number`(14), `abha_address`(100),
  `abha_verified`(bool), `abha_verified_at`, `abha_verified_by_id`, `abha_verification_method`(50),
  `emergency_contact_name|phone|relation`, `registered_by_id`, `created_at`, `updated_at`. Unique
  `(hospital_id, abha_number)` and `(hospital_id, abha_address)`. Properties `registered_by_name`,
  `abha_verified_by_name`.
- **encounters** (ClinicalRecord): `id`, `hospital_id`, `patient_id`, `doctor_id`, `visit_at`, `chief_complaint`,
  `history_present_illness`, `clinical_findings`, `vitals`(JSON), `treatment_plan`, `follow_up_instructions`,
  `follow_up_date`, `doctor_notes`; relationship `conditions` (cascade delete-orphan, ordered).
- **conditions**: `id`, `encounter_id`, `patient_id`, `display`(300), `code`(ICD-10, nullable),
  `clinical_status`(default `active`), `verification_status`(default `provisional`), `onset_date`, `note`(500),
  timestamps.
- **prescriptions** (ClinicalRecord): `id`, `hospital_id`, `patient_id`, `encounter_id`, `doctor_id`,
  `prescription_date`(default today), `notes`; `items` (cascade).
- **prescription_items**: `id`, `prescription_id`, `medicine_name`, `dosage`(100), `route`(30), `frequency`(30),
  `duration_days`, `quantity`, `instructions`(300).

### 2.2 Input validation (`schemas.py`)

- Blank strings become `None`. Names 2–200 chars.
- Mobile: strip spaces/dashes/brackets and a leading `+91`, `91` or `0` (when > 10 digits) → must match
  `[6-9]\d{9}` ("Enter a valid 10-digit Indian mobile number").
- ABHA number: strip spaces/dashes → 14 digits ("ABHA number must have 14 digits (e.g. 91-1234-5678-9012)").
- ABHA address: lowercase, `[a-z0-9][a-z0-9._]{2,49}@[a-z]+` ("ABHA address must look like name@abdm").
- Pincode `[1-9]\d{5}`; email basic pattern; date of birth not in future; **either DOB or age (0–130)** required on
  create; `year_of_birth` = DOB year or `current year − age`.
- **Clinical constants** (used by UI, validation and FHIR):

```python
VITAL_SIGNS = {  # key: (label, LOINC, UCUM unit, min, max)
  "temperature": ("Body temperature", "8310-5", "Cel", 30, 45),
  "pulse": ("Heart rate", "8867-4", "/min", 20, 250),
  "respiratory_rate": ("Respiratory rate", "9279-1", "/min", 4, 80),
  "systolic_bp": ("Systolic blood pressure", "8480-6", "mm[Hg]", 50, 260),
  "diastolic_bp": ("Diastolic blood pressure", "8462-4", "mm[Hg]", 30, 160),
  "spo2": ("Oxygen saturation", "2708-6", "%", 50, 100),
  "weight": ("Body weight", "29463-7", "kg", 0.3, 400),
  "height": ("Body height", "8302-2", "cm", 20, 250)}
ROUTES = {  # key: (label, SNOMED code, SNOMED display)
  "oral": ("Oral","26643006","Oral route"), "iv": ("Intravenous","47625008","Intravenous route"),
  "im": ("Intramuscular","78421000","Intramuscular route"), "sc": ("Subcutaneous","34206005","Subcutaneous route"),
  "topical": ("Topical","6064005","Topical route"), "sublingual": ("Sublingual","37839007","Sublingual route"),
  "inhalation": ("Inhalation","447694001","Respiratory tract route"), "nasal": ("Nasal","46713006","Nasal route"),
  "ophthalmic": ("Eye","54485002","Ophthalmic route"), "otic": ("Ear","10547007","Otic route"),
  "rectal": ("Rectal","37161004","Rectal route")}
FREQUENCIES = {  # key: (label, FHIR Timing.repeat or None)
  "OD": ("Once daily", {"frequency":1,"period":1,"periodUnit":"d"}),
  "BD": ("Twice daily", {"frequency":2,"period":1,"periodUnit":"d"}),
  "TDS": ("Three times daily", {"frequency":3,"period":1,"periodUnit":"d"}),
  "QID": ("Four times daily", {"frequency":4,"period":1,"periodUnit":"d"}),
  "Q6H": ("Every 6 hours", {"frequency":1,"period":6,"periodUnit":"h"}),
  "Q8H": ("Every 8 hours", {"frequency":1,"period":8,"periodUnit":"h"}),
  "HS": ("At bedtime", {"frequency":1,"period":1,"periodUnit":"d","when":["HS"]}),
  "WEEKLY": ("Once a week", {"frequency":1,"period":1,"periodUnit":"wk"}),
  "SOS": ("When required", None), "STAT": ("Immediately, once", {"count":1})}
```

  A `Vitals` model is generated from `VITAL_SIGNS` (each optional float within its range).
- Diagnoses: `display` 1–300 chars, optional ICD-10 `code` matching `^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$`,
  `clinical_status` (`active|recurrence|inactive|resolved`, default `active`), `verification_status`
  (`provisional|confirmed|differential`, default `provisional`), `onset_date`, `note`. The ICD-10 code is
  upper-cased before it is checked.
- Prescription items: `medicine_name`, `dosage` (1–100), `route` ∈ ROUTES, `frequency` ∈ FREQUENCIES,
  `duration_days` 1–365, `quantity` 1–10000 optional, `instructions` optional; at least one item.

### 2.3 Duplicate detection (`services.find_duplicate_patients`)

Within the same hospital, candidates are patients matching **any** of: same mobile; same ABHA number; same ABHA
address; same gender and year of birth ±1. For each candidate compute reasons and a level:
- **exact**: same ABHA number or same ABHA address;
- **likely**: same mobile + similar name (similarity ≥ 0.85);
- **possible**: same gender, YOB ±1 + similar name.
Only candidates with a level are returned, sorted exact → likely → possible.

### 2.4 Endpoints

**Patients** (`/api/patients`):
- `GET ""` (patient:read) `q` matches name (ilike), patient code, mobile (when ≥ 4 digits), a 14-digit ABHA number
  or an ABHA address — **ABHA matches only verified ABHA**; filter `abha_verified`; newest first; paged.
- `POST /duplicate-check` (patient:create) → candidates.
- `POST ""` (patient:create): any **exact** duplicate → 409 `{message, duplicates}`; other duplicates without
  `confirm_not_duplicate: true` → 409 with the list; otherwise create, assign `patient_code`, audit
  `patient.create` (details: patient_code, overridden duplicate codes). (`abha_profile_request_id` is added in Phase 5.)
- `GET /{id}` (patient:read, audit `patient.view`); `PATCH /{id}` (patient:update) — changing ABHA number/address
  **clears verification** and must stay unique in the hospital (409); audit with changed field names only.
- `POST /{id}/abha/verify` (abha:verify) `{method, note (5–300)}` → marks verified with method, by, at;
  `DELETE /{id}/abha/verify` (abha:verify) → un-verify. Both audited.

**Consultations** (`/api`, doctors only via `current_doctor`):
- `GET /terminology` → routes, frequencies, vital signs (for UI dropdowns).
- `GET /consultations` (clinical:read) filters patient, doctor, status; paged.
- `POST /consultations` (consultation:write) `{patient_id, visit_at?}` → draft owned by the current doctor.
- `GET /consultations/{id}` (audit `consultation.view`).
- `PUT /consultations/{id}` — only the owning doctor, only in `draft`: set fields, vitals, and replace the
  diagnosis list; audit field names.
- `POST /consultations/{id}/finalize` — requires `chief_complaint` (422 otherwise) → **approved** and locked (no
  separate approval step for consultations).
- `POST /consultations/{id}/cancel` `{reason}`.
- `PATCH /conditions/{id}` `{clinical_status}` — doctor only, audit old/new.
- `GET /patients/{id}/history` (clinical:read) → `{patient, active_conditions (active|recurrence from approved
  consultations), consultations (approved), prescriptions (approved)}`, audit `patient.history_view`.

**Prescriptions** (`/api/prescriptions`, prescribing doctor only):
- `GET` (clinical:read, filters), `GET /{id}`.
- `POST` `{encounter_id, items[], notes?}` — not on a cancelled consultation; doctor = current doctor.
- `PUT /{id}` in `draft|rejected` (goes back to draft); `POST /{id}/submit` (draft|rejected → pending_approval);
  `POST /{id}/approve` (pending_approval → approved, by the **prescribing doctor**); `POST /{id}/reject` `{reason}`;
  `POST /{id}/cancel` `{reason}` from draft, pending, rejected or approved (audit previous status).

### 2.5 Frontend pages

- `patients.py`: search box + paged table (code, name, age/gender, mobile, ABHA badge), open patient.
- `patient_register.py` (+ `patient_form.py`): demographics, contact, emergency contact, optional ABHA; runs the
  duplicate check, shows candidates with level/reasons and links, then "Register anyway" sets
  `confirm_not_duplicate`.
- `patient.py`: banner (code, name, age, gender, mobile, ABHA status), edit demographics (patient:update), staff
  ABHA verify/unverify (abha:verify), buttons: Start consultation (doctors), Medical history.
- `patient_history.py`: active conditions, approved consultations and prescriptions.
- `consultations.py`, `consultation.py`: vitals inputs with ranges/units, complaint, history, findings, diagnoses
  editor (text + optional ICD-10 + statuses), plan, follow-up; Save draft, Finalize, Cancel (reason dialog);
  create prescription from the consultation.
- `prescriptions.py`, `prescription.py`: item editor (medicine, dosage, route dropdown, frequency dropdown,
  duration, quantity, instructions); Save, Submit, Approve, Return (reason), Cancel; status badges.

### 2.6 Seed

`--demo` seeds synthetic people registered at several hospitals, **same ABHA address everywhere**, different
patient codes per hospital:

| Person | Gender, DOB | ABHA address | ABHA number | Hospitals |
|---|---|---|---|---|
| Surya Prakash | M, 1990-05-14 | surya@abdm | 91100000000001 | CGH, GVH, RMC |
| Ramesh Kumar | M, 1978-04-12 | ramesh.kumar@abdm | 91100000000002 | CGH, GVH |
| Sita Devi | F, 1985-09-03 | sita.devi@abdm | 91100000000003 | CGH, RMC |
| Arjun Singh | M, 2012-01-25 | arjun.singh@abdm | 91100000000004 | CGH |
| Meera Nair | F, 1972-11-02 | meera.nair@abdm | 91100000000005 | GVH, RMC |
| Farhan Ali | M, 1965-07-19 | farhan.ali@abdm | 91100000000006 | GVH |
| Lakshmi Iyer | F, 1958-03-08 | lakshmi.iyer@abdm | 91100000000007 | RMC |

(Plus an optional generator of ~100 more synthetic patients for `python manage.py seed-more-patients`.) ABHA starts
**unverified** on registration.

### 2.7 Acceptance criteria

- [ ] Validation messages for mobile, ABHA number/address, pincode, DOB/age are exact and readable.
- [ ] Duplicate levels behave as specified; exact duplicates can never be overridden.
- [ ] Search by verified ABHA works; unverified ABHA does not match.
- [ ] Changing ABHA clears verification.
- [ ] Only a user with a linked active doctor profile can start/finalize consultations or prescribe; non-owner doctors get 409/403 on another doctor's draft.
- [ ] Finalized consultations and approved prescriptions cannot be edited; state transitions return 409 when invalid.
- [ ] History shows only approved records.
- [ ] Receptionist cannot read clinical data (403).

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

## Phase 2 completion and handoff

1. Run the previous phase tests (if any), the current phase acceptance tests and the appropriate regression checks. Report actual commands and results. Never claim tests or external integrations passed unless executed successfully.
2. Provide the updated directory tree, files added/modified, API and database changes, a concise workflow explanation and a short manual test walkthrough.
3. Count application Python files and lines separately for frontend and backend; exclude tests, migrations, sample data and third-party code. Explain any justified extra files or complexity.
4. Provide Windows PowerShell run/test commands and disclose limitations, missing credentials or external dependencies. Do not reset an existing database or replace an existing `.env` during setup.
5. Stop after Phase 2. Do not start Phase 3 until I provide the next prompt and the current mandatory checks pass.
