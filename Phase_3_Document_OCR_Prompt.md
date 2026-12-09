# Phase 3 coding prompt — Document OCR with human review and doctor approval

## Current assignment

Add secure document upload, OCR.space, rule-based extraction, review and doctor approval. Implement only Phase 3.

**Prerequisites:** Phases 1 and 2 must pass; patient and doctor ownership, permissions and lifecycle must already work.

**Expected application files to create or update (only as needed):** backend/app/documents.py and existing models.py, schemas.py, config.py and main.py as needed; frontend/records_pages.py and shared helpers/navigation; migration, Phase 3 tests and five synthetic demo documents.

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

## PHASE 3 — Document OCR with human review and doctor approval

**Goal:** staff upload a clinical document for a patient; the system reads its text (OCR.space for PDF/images,
direct reading for DOCX/TXT), rules split it into structured fields with confidence and evidence, staff review the
fields, link the patient and responsible doctor, submit, and a doctor approves or returns it.

### 3.1 Table

**clinical_documents** (ClinicalRecord): `id`, `hospital_id`, `patient_id`(nullable), `author_doctor_id`,
`approved_by_doctor_id`, `document_type`(default `other`), `file_name`, `content_type`, `file_size`,
`storage_name`(random), `text`(the read text), `extraction_status` (`pending|completed|failed`),
`extraction_error`(500), `ai_model` (e.g. `"OCR.space + rules"` or `"Rules"`), `ai_output`(JSON, original
extraction), `data`(JSON, reviewed record).

Document types: `prescription, lab_report, opd_consultation, discharge_summary, immunization, wellness,
clinical_note, other`.

### 3.2 Upload security

- Allow-list by extension with **magic-byte** check: `.pdf %PDF`, `.png \x89PNG`, `.jpg/.jpeg \xff\xd8`,
  `.gif GIF8`, `.webp RIFF`, `.docx PK` (and must parse as DOCX), `.txt` (any). Else 415 with a plain message.
- Size limit `MAX_UPLOAD_MB` → 413. Store under `UPLOAD_DIR` with a **random** name (`uuid4().hex + suffix`); keep
  the original name only as display text. Serve with the stored fixed content type, inline.
- Patient (if given) must belong to the user's hospital.

### 3.3 OCR engine (`ocr/engine.py`)

- No `OCR_SPACE_API_KEY` → error "OCR is not configured: set OCR_SPACE_API_KEY in backend/.env" (DOCX/TXT still
  work).
- POST multipart to `OCR_SPACE_URL` with header `apikey`, fields `language` (`auto` for engine ≥2 else `eng`),
  `OCREngine`, `filetype` (PDF/PNG/JPG/GIF), `detectOrientation=true`, `scale=true`, `isTable=true`; timeout 180 s.
- Images larger than `OCR_SPACE_MAX_KB` (or WEBP) are re-encoded with Pillow: apply EXIF orientation, flatten
  transparency on white, try longest side 2600/2000/1600/1300/1000 at JPEG quality 80 until it fits. PDFs over the
  limit → clear error.
- Join `ParsedResults[].ParsedText`; map 401/403 to "API key is invalid", non-JSON to the status text, errors with
  no text to "OCR.space could not read the document: …".
- Use the configured engine (default **3**, best for handwriting/checkboxes); on failure retry once with engine 2.

### 3.4 Review schema (`ocr/extraction.py`)

- `AIField {value, confidence 0–1, evidence (source line)}` — what the parser outputs.
- `ReviewField {value, confidence, evidence, source: "ai"|"manual", status: "extracted"|"uncertain"|"missing",
  review: "pending"|"accepted"|"rejected"|"edited"}`.
- Generic `Extraction[F]`: `document_type`, `document_date`, `patient {name, age, gender, date_of_birth, mobile,
  abha_number, hospital_patient_id}`, `doctor {name, registration_number, qualification, specialization,
  facility_name}`, `encounter {visit_date, admission_date, discharge_date, chief_complaint,
  history_of_present_illness, examination_findings, hospital_course, treatment_plan, follow_up, instructions}`,
  lists `diagnoses {text, icd10_code}`, `allergies {substance, reaction}`, `vitals {name, value, unit}`,
  `medications {name, dosage, route, frequency, duration, quantity, instructions}`, `lab_results {test_name,
  value, unit, reference_range, flag, panel_name}`, `immunizations {vaccine, date, dose_number, lot_number}`,
  `report_conclusion`, `notes`. `ReviewedRecord = Extraction[ReviewField]`.
- `iter_fields(record)` yields `(path, field)` like `medications[0].dosage`.
- `refresh_status`: no value or rejected → `missing`; AI value with confidence < **0.8** or no evidence →
  `uncertain`; else `extracted`, and a pending confident AI value is **auto-accepted**.
- `blank_record(type)` for manual entry when extraction fails. `value(field)` returns None for rejected fields.
- `read_text`: OCR for PDF/images, DOCX via `word/document.xml` paragraphs, TXT as UTF-8 (replace errors). Empty →
  "The document contains no readable text".

### 3.5 Rule parser (`ocr/parser.py`, `parse(text) -> dict`)

Reads the text **line by line, top to bottom**. Every value is `{"value", "confidence", "evidence"}` with
confidence levels **SURE 0.9** (after a clear label), **LIKELY 0.82** (from layout), **GUESS 0.6**.

- **Labels** (`Label: value`, longest first, case-insensitive, several per line): patient id/UHID/MRN, age/sex,
  patient name/name, age, sex/gender, DOB, mobile/contact no, ABHA no/number/address, admitted on/admission date,
  discharged on/discharge date, reported/collected on, visit date/date, (chief/presenting) complaints/C/O,
  history (of present illness)/H/O, (on) examination/O/E/findings, (final/provisional) diagnosis/Dx,
  (known drug) allergy, investigations/tests advised, advice/instructions, follow-up/review/next visit,
  hospital course, condition at discharge, impression/conclusion/remarks/interpretation,
  consultant/ref. by/doctor, and labels to skip (IP no, ward, bed, signature, HFR ID, phone, email, time, vitals).
- **Section headings**: diagnosis, complaint, history, findings, course, condition, advice, follow-up,
  conclusion, investigations can stand alone on a line; following lines belong to that section until the next
  heading.
- **Age/gender** like `45 Y / M`, `6 months, F`; **dates** `dd/mm/yyyy`, `dd-mm-yy` etc. → ISO `YYYY-MM-DD`.
- **Doctor**: lines with `Dr.` and/or qualifications (MBBS, MD, MS, DM, MCh, DNB, BAMS, BHMS, BDS, MDS, DCH, DGO,
  DA, DOMS, DLO, FRCS, MRCP, FCPS, PhD, MPH); registration number after `Reg. No.`.
- **Diagnoses**: split by commas/semicolons/numbering; ICD-10 codes printed in brackets `(E11.9)` (tolerate OCR
  confusions `1`/`l`/`|`).
- **Medicines**: after an `Rx`/`℞` sign or a "Medicines/Treatment" heading, lines starting with a form (tab, cap,
  syp, susp, inj, drops, oint, cream, gel, lotion, inhaler, sachet, ORS, spray) optionally numbered. Extract name +
  strength (`650 mg`, `5 ml`, `%`), dose (`1 tab`, `2 puffs`), **frequency** (first match wins: QID `1-1-1-1|qid`,
  TDS `1-1-1|tds|tid|thrice`, BD `1-0-1|1-1-0|0-1-1|bd|bid|twice`, WEEKLY, OD `1-0-0|0-1-0|od|once`, HS
  `0-0-1|hs|at night`, SOS `sos|prn|as needed`, Q6H, Q8H, STAT), **route** (nasal, inhalation/neb, ophthalmic/eye,
  otic/ear, topical/oint/cream, iv, im, oral for tab/cap/syrup), **duration** (`x 5 days`, `2 weeks`),
  instructions (`after food`, `before breakfast`, `each nostril`, `if fever …`); continuation lines add details.
- **Vitals**: temperature (°F/°C), pulse/PR/HR, BP `120/80`, SpO2, RR, weight (kg), height (cm).
- **Lab results**: table rows `Name  value  [H|L]  unit  range`, result words (negative, positive, non-reactive,
  nil, trace, normal…), inline `HB: 13.5 g/dL`; known units (%, g/dl, mg/dl, mmol/l, µmol/l, IU/ml, U/L, ng/ml,
  pg/ml, mEq/l, fl, pg, sec, cells/cumm, lakhs, …); panel names from upper-case titles containing words like test,
  profile, count, panel, function, haematology, biochemistry, serology, urine.
- Ignore noise lines (`sample document`, `fictional`, `page 1 of 2`, `end of report`).
- **Letterhead:** the first line, if it is not a doctor line or a label, is the facility name (LIKELY).
- **Document type:** a line containing "discharge summary" sets `discharge_summary`. Otherwise, after parsing:
  ≥ 2 lab results and no medicines → `lab_report`; any medicines → `prescription`; diagnoses or a chief complaint →
  `opd_consultation`; any other encounter text → `clinical_note`; else `other`. Staff can change the type during
  review (e.g. to `immunization` or `wellness`).

### 3.6 Workflow endpoints (`/api/documents`)

| Endpoint | Permission | Behaviour |
|---|---|---|
| `GET /documents` | document:read | filter `status` (comma list), `patient_id`; newest first; paged |
| `POST /documents` (multipart `file`, `patient_id?`) | document:write | checks (3.2), store, create draft, audit `document.upload` (type, size), start **background** extraction, return document |
| `GET /documents/{id}` | document:read | audit `document.view`; returns document + `requirements`, `review_counts` {with_value, ai, manual, uncertain_pending, rejected}, `fhir_record_id`, `warnings` |
| `GET /documents/{id}/file` | document:read | original file inline |
| `POST /documents/{id}/extract` | document:write | retry in draft/rejected; 409 if the record was already reviewed (data differs from ai_output) |
| `PUT /documents/{id}` `{document_type?, patient_id?, author_doctor_id?, data?}` | document:write | only draft/rejected (then status → draft). **Provenance:** an AI field whose value changed becomes `source=manual` (confidence/evidence cleared); a manual field with a value becomes `review=edited`; then `refresh_status`. Audit changed keys |
| `POST /documents/{id}/submit` | document:write | 422 `{message:"The document is not ready for approval", requirements:[…]}` unless all requirements met |
| `POST /documents/{id}/approve` | document:approve + linked doctor | pending_approval → approved, `approved_by_doctor` = current doctor; **in Phase 4 also generate the FHIR record** |
| `POST /documents/{id}/reject` `{reason}` | document:approve + linked doctor | → rejected ("returned for correction") |
| `POST /documents/{id}/cancel` `{reason}` | document:write | from draft/pending/rejected |

Background extraction (`run_extraction`): own DB session; read text, parse, `to_reviewed`, store `ai_output` and
`data`, set `document_type`, status `completed`; on any error status `failed` with the message (log unexpected
exceptions) and a blank record for manual entry; audit `document.extract`.

**Requirements before submit:** patient linked; responsible doctor selected; extraction finished; no pending
uncertain fields; per type — prescription: ≥1 medicine with dosage or frequency; lab_report: ≥1 result with value
**and** a report conclusion; opd_consultation: visit date `YYYY-MM-DD`; discharge_summary: admission date
`YYYY-MM-DD`; immunization: ≥1 vaccine with date `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; wellness: ≥1 measurement.

**Patient warnings:** name on paper differs from the registered patient (similarity < 0.85); mobile differs;
gender (M/F) differs.

Who can do what: health information staff, doctors and admins upload/review/submit; only a **doctor** approves or
returns; receptionists have no access. Any registered patient's documents can be added, including old papers from
other hospitals.

### 3.7 Frontend

- `documents.py`: upload (file + patient picker + document type), list with type, patient, OCR state, status.
- `document.py` (review page): header with file name, status badge, extraction badge ("Reading document…" /
  "Extracted" / "Manual entry"), FHIR preview link once generated, Cancel, and for doctors on pending documents
  **Approve** / **Return for correction**. Left column: the original (PDF/image viewer, scrollable). Right column:
  expander *Text read from the document (OCR)*; patient + responsible doctor pickers; warnings; requirements
  checklist; single-field groups (patient, doctor, encounter, summary) as an editable table with columns
  Field / Value / From (`OCR 92% ✓`, `OCR 60% ⚠ check`, `Manual`, `Missing`, `Rejected`) / Evidence / Review
  (pending/accepted/rejected/edited); list groups (diagnoses, allergies, vitals, medicines, lab results,
  immunizations) as dynamic-row tables with an "Accept OCR values" tick per row. Show the groups relevant to the
  document type first. Buttons: Save review, Submit for approval, Try reading again (on failure). Auto-refresh
  while extraction is pending.
- Add 5 synthetic demo files in `prescription/` to try it.

### 3.8 Acceptance criteria

- [ ] Wrong extension, mismatched magic bytes, oversize, broken DOCX are rejected with plain messages.
- [ ] Parser unit tests: label lines, sections, medicines with frequency/route/duration, vitals, lab table rows, ICD-10 in brackets, dates → ISO.
- [ ] Fields < 0.8 confidence are `uncertain` and block submission until accepted/edited/rejected; confident ones are auto-accepted.
- [ ] Editing an AI value marks it manual; re-extraction is refused after review.
- [ ] Only doctors approve/return; requirements per type enforced; warnings shown for mismatches.
- [ ] With OCR mocked, the full upload → extract → review → submit → approve flow passes.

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

## Phase 3 completion and handoff

1. Run the previous phase tests (if any), the current phase acceptance tests and the appropriate regression checks. Report actual commands and results. Never claim tests or external integrations passed unless executed successfully.
2. Provide the updated directory tree, files added/modified, API and database changes, a concise workflow explanation and a short manual test walkthrough.
3. Count application Python files and lines separately for frontend and backend; exclude tests, migrations, sample data and third-party code. Explain any justified extra files or complexity.
4. Provide Windows PowerShell run/test commands and disclose limitations, missing credentials or external dependencies. Do not reset an existing database or replace an existing `.env` during setup.
5. Stop after Phase 3. Do not start Phase 4 until I provide the next prompt and the current mandatory checks pass.
