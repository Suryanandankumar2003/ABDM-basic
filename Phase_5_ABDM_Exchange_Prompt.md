# Phase 5 coding prompt — ABDM exchange (HIP + HIU), patient portal, ABHA profile sharing, hardening and docs

## Current assignment

Implement the simulated ABDM gateway, HIP/HIU, consent management, secure exchange, patient portal, profile sharing, retention and final documentation. Implement only Phase 5.

**Prerequisites:** Phases 1–4 must pass, including the seven record-type conformance checks. Only current validated approved records can be shared.

**Expected application files to create or update (only as needed):** backend/app/abdm.py and existing models.py, schemas.py, security.py, clinical.py, fhir.py, config.py, demo.py, main.py and manage.py as needed; frontend/abdm_pages.py and existing UI/navigation; migrations, Phase 5 tests and README.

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

## PHASE 5 — ABDM exchange (HIP + HIU), patient portal, ABHA profile sharing, hardening and docs

**Goal:** hospitals exchange validated records through a **simulated ABDM gateway / consent manager** under the
patient's consent, with real cryptography and real consent checks on both sides; patients use a portal to see
their records and decide on consent; staff can register a patient from their ABHA after the patient approves.

> **Simulation scope:** the ABDM gateway, consent manager, ABHA registry and the patient's ABHA app are simulated
> (`MODE = "simulation"`, shown as **SIMULATION** in the UI). Each hospital's own HIP and HIU code (consent checks,
> encryption, push, decryption, storage) is real. Design the gateway calls behind small functions so a real ABDM
> sandbox client (NHA Milestone 3 APIs, gateway JWT verification against ABDM JWKS, `X-HIP-ID`/`X-HIU-ID` routing,
> callbacks at `<bridge>/api/v3/...`) can be added later. The simulator's pending state may live in memory.

### 5.1 Tables

- **hip_patient_links**: `id`, `hospital_id`, `patient_id`(unique), `abha_address`, `status`
  (`pending|verified|failed`), `message`, `request_id`, `link_token`(never returned), `mode`, `updated_at`.
- **care_contexts**: `id`, `hospital_id`, `patient_id`, `fhir_record_id`(unique), `reference`(unique, e.g.
  `GVH-CONSULTATION-12`), `display` (e.g. `OP consultation · 10 Jun 2025`), `hi_type`, `record_date`,
  `link_status` (`not_linked|linked`), `linked_abha_address`, `link_method`, `linked_at`, `request_id`, `message`,
  `created_at`.
- **hip_consents**: `id`, `hospital_id`, `consent_id`(unique), `patient_id`, `abha_address`, `hiu_id`, `purpose`,
  `status` (`GRANTED|REJECTED|REVOKED|EXPIRED|DENIED`), `status_reason`, `hi_types`, `care_contexts`, `date_from`,
  `date_to`, `data_erase_at`, `artefact`(JSON), `mode`, timestamps.
- **hiu_consent_requests**: `id`, `hospital_id`, `patient_id`, `requested_by_id`, `requester_doctor_id`,
  `abha_address`, `purpose_code`, `hi_types`, `date_from`, `date_to`, `data_erase_at`, `reason`(500),
  `request_id`, `consent_request_id`, `status`, `status_message`, `mode`, timestamps; `artefacts` relationship.
- **hiu_consent_artefacts**: `id`, `consent_request_id`, `artefact_id`(unique), `status`
  (`notified|valid|invalid|revoked`), `status_message`, `fetch_request_id`, `hip_id`, `hi_types`, `care_contexts`,
  `date_from`, `date_to`, `data_erase_at`, `detail`(JSON), `fetched_at`.
- **hiu_data_requests**: `id`, `artefact_id`, `request_id`, `transaction_id`, `push_token`(unique, one-time),
  `key_material`, `status`, `status_message`, `pages_expected`, `pages_received`, `expires_at`(24 h), timestamps.
- **retrieved_records**: `id`, `hospital_id`, `patient_id`, `data_request_id`, `consent_artefact_id`,
  `source_hip_id`, `source_name`, `care_context_reference`, `record_type`, `category`, `record_date`,
  `received_at`, `content` (**sealed** bundle JSON), `checksum_ok`, `validation_status`, `validation_issues`,
  `erase_at`, `mode`.
- **abha_profile_requests**: `id`, `hospital_id`, `requested_by_id`, `abha_address`, `method` (`app`), `status`
  (`pending|approved|denied|expired|used`), `profile`(JSON, only after approval), `message`, `created_at`,
  `expires_at`, `decided_at`, `used_by_patient_id`.
- Add the `patient` role; patient users have `hospital_id = NULL` and `username` = their ABHA address.

### 5.2 Constants

```python
HI_TYPES = {"OPConsultRecord": "OPConsultation", "PrescriptionRecord": "Prescription",
            "DiagnosticReportRecord": "DiagnosticReport", "DischargeSummaryRecord": "DischargeSummary",
            "ImmunizationRecord": "ImmunizationRecord", "WellnessRecord": "WellnessRecord",
            "HealthDocumentRecord": "HealthDocumentRecord"}
HI_LABELS = {"OPConsultation": "OP consultation", "Prescription": "Prescription", "DiagnosticReport": "Lab report",
             "DischargeSummary": "Discharge summary", "ImmunizationRecord": "Immunization",
             "WellnessRecord": "Wellness record", "HealthDocumentRecord": "Health document"}
PURPOSES = {"CAREMGT": "Care Management", "BTG": "Break the Glass", "PUBHLTH": "Public Health",
            "HPAYMT": "Healthcare Payment", "DSRCH": "Disease Specific Healthcare Research", "PATRQT": "Self Requested"}
```

`hip_id(h) = h.abdm_hip_id or ABDM_HIP_ID or "SIM_HIP_001"`; `hiu_id(h) = h.abdm_hiu_id or ABDM_HIU_ID or "SIM_HIU_LOCAL"`.
Simulated ABHA registry = demo people `{abha_address: {name, gender, yearOfBirth, dateOfBirth, mobile, city,
state, abhaNumber}}`.

### 5.3 Encryption (Fidelius-compatible)

- `new_keys()` → X25519 private key, base64 raw public key, base64 32-byte random nonce.
- Session key: shared = X25519(own private, peer public); `xor = own_nonce XOR peer_nonce`; AES key =
  HKDF-SHA256(shared, salt = `xor[:20]`, info None, 32 bytes); IV = `xor[-12:]`; AES-GCM, base64 output.
- Verify against Fidelius test vectors in tests.

### 5.4 HIP (sharing this hospital's records)

1. **Verify ABHA** (`POST /api/hip/patients/{id}/link-token`, hip:manage): needs an ABHA address and gender M/F/O.
   Simulated ABDM checks the registry: not found → `failed`; name/gender/year mismatch → `failed` "demographic
   details do not match"; else `verified` + random link token; set `abha_number` if empty; if the number on file
   differs, don't mark verified (say so); else mark patient verified with method `abdm_link_token`. Audit
   `hip.link_token_request`.
2. **Care contexts** (`GET /api/hip/patients/{id}` syncs them): one per **HIP-eligible (valid) FHIR record**, with
   `hi_type`, record date from the Composition, reference `<CODE>-<SOURCE>-<sourceid>`.
3. **Link** (`POST /api/hip/patients/{id}/care-contexts/link {care_context_ids}`): requires a verified link with a
   token; only unlinked contexts of this patient → `linked`, `linked_abha_address`, method `hip_initiated`; audit.
4. **Consent notification** (`consent_notify`): for GRANTED, check: HIP id is ours; every listed care context
   exists here, is linked to **this** ABHA address and belongs to one patient whose `patientReference` matches;
   date range valid and `dataEraseAt` in the future; hiTypes supported. Store as `GRANTED` or `REJECTED` with the
   reason. Non-GRANTED statuses (REVOKED, EXPIRED …) update the stored consent.
5. **Health information request** (`share`): refuse unless consent GRANTED, not past `dataEraseAt`, requested
   range inside the consented range, valid HIU key (32-byte X25519 public key, 32-byte nonce). For each consented
   care context: deliver only if the HI type is covered, record date inside the range, and the FHIR record is still
   valid — encrypt the compact bundle JSON with fresh keys, `checksum` = MD5 of the plaintext; per-context status
   `DELIVERED` or `ERRORED` with reason. Return `{transactionId, sessionStatus TRANSFERRED|FAILED, hipId, message
   "n of m record(s) encrypted and sent to <HIU>", entries, statusResponses, keyMaterial {cryptoAlg ECDH, curve
   Curve25519, dhPublicKey.keyValue, nonce}}`. Audit `hip.data_transfer` (counts only).
6. Discovery answers (if simulated) must match **exactly one** patient and never include record content.

HIP endpoints (`/api/hip`): `GET /status` (mode, hip_id, hiu_id, validator available, counts),
`GET /network` (active hospitals with their IDs, marking this one), `GET /patients/{id}`, `POST
/patients/{id}/link-token`, `POST /patients/{id}/care-contexts/link`, `GET /care-contexts` (paged),
`GET /consents` (paged, with HIU name), and simulation helpers `POST /simulate/abha`, `/simulate/consent`,
`/simulate/health-information` (hip:manage; consent ones guarded by `ALLOW_STAFF_CONSENT_SIMULATION`).

### 5.5 HIU (requesting records from other hospitals)

1. **Create request** (`POST /api/hiu/requests`, hiu:request) `{patient_id, requester_doctor_id?, purpose_code,
   hi_types[], date_from, date_to, erase_at? (default today+30 days), reason?}`: patient ABHA must be **verified**;
   purpose and types valid; `date_from ≤ date_to ≤ today+1`; erase date in future; requester = given doctor of this
   hospital or the current doctor (active). Status `pending_consent`, message "Waiting for the patient to grant or
   deny consent in their ABHA app". Audit `hiu.consent_request`.
2. **Patient decides** (portal, 5.6). On **deny** → `denied`. On **grant** (optionally fewer types = intersection):
   the simulated consent manager finds **every other hospital** with care contexts `linked` to this ABHA address,
   of the granted types, inside the date range. If none → 409 "No other hospital has records linked to … Link them
   first on that hospital's ABDM HIP page." For each such hospital build a consent artefact (`consentId`, hip, hiu,
   patient, hiTypes, purpose, careContexts, permission {accessMode VIEW, dateRange, dataEraseAt}) → notify that
   HIP (`consent_notify`) → HIU **validates the artefact** (`accept_artefact`): for our HIU id, same patient,
   types ⊆ requested, same purpose, date range not wider than requested (±1 s), not expired, has care contexts;
   else `invalid` with reason. For valid artefacts → **request data** with fresh keys and a one-time push token →
   HIP `share` → HIU decrypts each entry: reject entries for care contexts not in the artefact or that are not a FHIR
   Bundle; verify MD5 checksum (`checksum_ok`); store **sealed**; run pre-checks; record source name/type/category/
   date via `describe`. Request ends `received` ("n record(s) received from k provider(s)") or `failed`.
   Audit `hiu.data_received`.
   **Single-hospital fallback:** if only one hospital exists, a simulated external HIP "Sunrise Clinic (SIMULATED)"
   answers with 5 synthetic encrypted records (OP consult for type 2 diabetes, metformin prescription, two HbA1c lab
   reports 8.1 % and 7.2 % with LOINC 4548-4, a pneumonia discharge summary) filtered by type and date.
3. **Revoke** (patient): only granted/retrieving/received; notify each provider HIP (REVOKED → stops sharing),
   mark artefacts revoked, **erase received records**; status `revoked`.
4. **Retention:** `enforce_retention` deletes retrieved records past `erase_at`; run it on every HIU list/read.
5. **Reading records** (hiu:records = doctors/admins only, **every view audited**):
   `GET /api/hiu/patients/{id}/records` → `{patient, timeline, records, lab_trends}`; `GET /api/hiu/records/{id}`
   → `{record, facts, validation_issues, original}`; `POST /api/hiu/records/{id}/validate` (background-able HL7
   validation).
   - `describe(bundle)` extracts: record type from the Composition profile, category label, date, title, source
     organization, authors, conditions (text, ICD-10, status), medications (name, status, dosage), observations
     (name, LOINC, value, unit, category, reference range, interpretation, components), reports, immunizations,
     allergies, narrative sections.
   - `timeline` = records newest first with highlights (≤3 conditions, ≤3 medicines, ≤2 reports).
   - `lab_trends` = laboratory observations grouped by LOINC or lowercase name with ≥2 points, sorted by date;
     `comparable` only if one unit and all numeric, then `change = last − first`, else a note.
6. Other HIU endpoints: `GET /api/hiu/dashboard` (counts by status, records, purposes, types), `GET /requests`
   (paged, filters), `GET /requests/{id}` (artefacts with HIP names, data requests, ordered event timeline), staff
   simulation `POST /simulate/requests/{id}/decide` and `/revoke` (guarded by `ALLOW_STAFF_CONSENT_SIMULATION`).

### 5.6 Patient portal (`/api/portal`, permission `portal:view`)

- Patient accounts: one per ABHA address (username), no hospital, created by a seed script with a configurable
  `PORTAL_PASSWORD`. `abha_of(user)` → 404 if not an ABHA account.
- `GET /me` → for every **active** hospital where a patient with this ABHA address exists **and has it verified**:
  hospital name, profile, approved visits (doctor, complaint, findings, vitals, plan, follow-up, conditions),
  approved prescriptions with items.
- `GET /consents` (requests for this ABHA from any hospital: hospital, requester doctor, purpose label, types,
  dates, erase date, reason, status), `POST /consents/{id}/decide {grant, hi_types?}`, `POST /consents/{id}/revoke`
  — only for the patient's own ABHA (404 otherwise); audited into the requesting hospital's log
  (`portal.consent_granted|denied|revoked`).
- `GET /profile-requests`, `POST /profile-requests/{id}/decide {approve}` (5.7).

### 5.7 Register a patient from their ABHA (no OTP, patient approves in the ABHA app)

- `POST /api/abha-profile/requests {identifier}` (patient:create): identifier is an ABHA address or a 14-digit
  number; the hospital must have an ABDM HIP ID; the ABHA must exist (simulated registry, or an ABHA verified at any
  hospital on the network) else "No ABHA account found". Creates a `pending` request that **expires in 10 minutes**;
  nothing is stored yet. `GET /api/abha-profile/requests/{id}` returns status (+ profile once approved, + link to an
  existing patient of this hospital with the same ABHA).
- Patient approves in the portal → profile (name, gender, DOB/YOB, mobile, address, city, state, pincode, ABHA
  number and address) stored; usable **once within 30 minutes**. Decline → `denied`.
- Registration with `abha_profile_request_id`: the ABHA address/number must be **exactly as shared** (else 422);
  the new patient's ABHA is marked verified with method `abdm_profile_app`; request becomes `used`. Only basic
  details — health records still need the HIU consent flow. Every request/approval/decline is audited.

### 5.8 Frontend

- `hip.py` (ABDM HIP): overview (mode badge **SIMULATION**, HIP/HIU IDs, validator status, counts, network
  hospitals); per patient: verify ABHA with ABDM, care contexts table with link selection, consents received;
  transaction/consent lists.
- `hiu_new.py`: patient with verified ABHA, purpose, record categories, date range, erase date, reason →
  confirmation → *Send consent request to the patient*.
- `hiu_requests.py`: requests with status, artefacts per provider, data transfers, event timeline; (simulation
  buttons only if enabled).
- `hiu_records.py`: retrieved records per patient with source hospital, category, date, checksum and validation
  badges, timeline, **lab trend charts**, record detail (facts + original JSON).
- `my_record.py` (patient): details and approved visits/prescriptions grouped by hospital.
- `my_consents.py` (patient): "Share your basic details?" cards (Approve/Decline) and health-record consent requests
  (Grant — optionally fewer types —, Deny, Revoke with a confirmation dialog saying the hospital's copy will be erased).
- `abha_fetch.py` widget on *Register patient* and *Patients*: "Get details from ABHA" → *Ask patient to share* →
  live status → fill the form when approved; searching an unregistered ABHA offers *Ask patient to share details*.

### 5.9 Seed and demo scripts

- `python manage.py seed-shared-records` (simulation, needs the validator, idempotent): each hospital's own staff record
  visits **through the API** (consultation + approved prescription) for Surya at GVH and RMC, Ramesh at GVH and CGH,
  Sita at RMC; generate and validate the FHIR documents; verify every demo patient's ABHA; link the validated
  records.
- `python manage.py seed-more-patients`: ~100 generated patients (75 one-visit, 25 frequent with 7–9 visits across two
  hospitals over two years), batch validation, portal sign-ins for every patient.
- **Demo story to verify by hand:** sign in as `dr.mehta` (CGH) → New HIU request for Surya (`surya@abdm`), all
  categories from 2024 → sign in as `surya@abdm` → grant → back as `dr.mehta`: one artefact per hospital (GVH,
  RMC) and the retrieved records with their source hospital → as `gvh.hims`: the consent from CGH's HIU and the
  transfer "3 of 3 record(s) encrypted and sent to SIM_HIU_CGH" → revoke as the patient: sharing stops and CGH's
  copies are erased. It must work in every direction.

### 5.10 Hardening checklist (verify all)

| Area | Requirement |
|---|---|
| Authentication | Session JWT naming a server-side session in HttpOnly/Secure/SameSite=Strict cookie + double-submit CSRF; Bearer for API clients; idle + absolute expiry; scrypt; equal-cost failures; DB-stored throttling; TOTP with replay protection and sealed secrets |
| Authorization | Permission on every endpoint; hospital scoping on every lookup; separate `hiu:records` for viewing external records; network admin has no patient access; patients see only their own ABHA |
| Secrets | `.env` only; example JWT secret refused; link tokens/keys/OTPs never returned or logged |
| Logs | Audit: ids, field names, counts only; access logs without query strings or push tokens |
| Uploads | Allow-list, magic bytes, size limit, random names, fixed content types |
| Consent | HIP shares only inside granted, unexpired scope; HIU continues only with a validated artefact; data erased on expiry/revocation; one-time push tokens |
| Encryption | Fidelius-compatible ECDH/HKDF/AES-GCM; received records sealed with a dedicated rotatable key (`v2.<kid>.…`) |
| HTTP | nosniff, DENY framing, no-referrer, HSTS on https, `no-store` + strict CSP on the API |
| Errors | Plain-language messages; generic 500 |

### 5.11 Documentation (`README.md`)

Write a complete README: overview table, architecture diagram, Mermaid diagrams (system overview, roles, sign-in
sequence, patient journey, record lifecycles, OCR→FHIR flow, HIP sequence, HIU sequence, ER diagram), Windows
PowerShell installation (venvs, `.env`, `setup_validator.ps1`, `init_db.py --demo`, seed scripts, network admin),
running (`uvicorn app.main:app --port 8000`; `streamlit run streamlit_app.py`; reverse proxy with
`--proxy-headers`), configuration table, demo logins per hospital, workflows, testing commands, security review
table, table list, simulated vs real integration status, and **known limitations** (simulated ABDM only; no ABHA
OTP enrolment; consent artefact signatures not verified; MD5 checksum semantics assumed; SQLite + in-memory
simulator; HL7 validation ~1 min per bundle and not durable across restarts; medicines have no drug codes; OCR
sends files to a third-party service, free plan 1 MB / 3 PDF pages, no WEBP; MFA has no QR/recovery codes; no
automated UI tests).

### 5.12 Phase 5 acceptance criteria

- [ ] Crypto round-trip and Fidelius test vectors pass; tampered ciphertext fails.
- [ ] HIP refuses: wrong HIP id, unknown/unlinked care contexts, mixed patients, expired consent, range outside consent, bad keys, invalid (no longer valid) FHIR records.
- [ ] HIU refuses artefacts that are wider than requested, for another patient/HIU/purpose, expired or empty; refuses pushed entries outside the artefact.
- [ ] End-to-end with 3 hospitals: request → patient grant (portal) → records received from every linked hospital, sealed at rest, checksums OK, timeline and lab trends correct; revoke erases them; past `erase_at` they disappear.
- [ ] Staff cannot decide or revoke consent unless `ALLOW_STAFF_CONSENT_SIMULATION=true`.
- [ ] Patient portal shows only verified-ABHA records from active hospitals; another ABHA's consent → 404.
- [ ] ABHA profile request: expiry (10 min), single use (30 min), exact-ABHA rule, verified registration.
- [ ] Every view of external records is audited; no audit row contains patient details.
- [ ] Full test suite: `pytest` (all), `pytest -k "not hl7 and not e2e"` (quick); README instructions work on a clean Windows machine.

---

## Final deliverable checklist

- [ ] All 5 phases implemented in order, each with passing tests.
- [ ] `python init_db.py --demo` then `uvicorn` + `streamlit` gives a working 3-hospital demo with the logins above.
- [ ] Swagger docs at `http://localhost:8000/docs`; app at `http://localhost:8501`.
- [ ] No real patient data, no secrets committed, `.gitignore` covers `.env`, databases, uploads and `backend/tools/`.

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

## Phase 5 completion and handoff

1. Run the previous phase tests (if any), the current phase acceptance tests and the appropriate regression checks. Report actual commands and results. Never claim tests or external integrations passed unless executed successfully.
2. Provide the updated directory tree, files added/modified, API and database changes, a concise workflow explanation and a short manual test walkthrough.
3. Count application Python files and lines separately for frontend and backend; exclude tests, migrations, sample data and third-party code. Explain any justified extra files or complexity.
4. Provide Windows PowerShell run/test commands and disclose limitations, missing credentials or external dependencies. Do not reset an existing database or replace an existing `.env` during setup.
5. Stop after Phase 5. Do not claim production readiness or live ABDM certification. Summarize remaining blockers and final demo status.
