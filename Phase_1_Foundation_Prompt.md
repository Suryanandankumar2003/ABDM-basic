# Phase 1 coding prompt — Foundation: configuration, database, authentication, roles, hospitals, staff, doctors, audit

## Current assignment

Create the project foundation from scratch if the workspace is empty. Implement only Phase 1. Create the database, authentication, permissions, hospital and staff management, dashboard, seed data and tests.

**Prerequisites:** None; this is the first phase.

**Expected application files to create or update (only as needed):** backend/app/main.py, config.py, database.py, models.py, schemas.py, security.py, services.py, hospital.py, demo.py; backend/init_db.py and manage.py; frontend/streamlit_app.py, api.py, ui.py, hospital_pages.py; required settings, migration and test files.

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

## PHASE 1 — Foundation: configuration, database, authentication, roles, hospitals, staff, doctors, audit

**Goal:** a running backend + Streamlit app where hospital staff and a network administrator can sign in securely,
manage hospitals, staff and doctors, and see a dashboard and audit log. Three demo hospitals are seeded.

### 1.1 Configuration (`app/config.py`, `backend/.env.example`)

`Settings(BaseSettings)` reading `backend/.env`, `extra="ignore"`:

| Setting | Default | Rule |
|---|---|---|
| `DATABASE_URL` | `sqlite:///<project>/database/hospital.db` | |
| `JWT_SECRET` | required | ≥ 32 chars; **refuse to start** if it starts with `change-me` (the example value) |
| `JWT_EXPIRE_MINUTES` | 480 | longest a session lasts |
| `SESSION_IDLE_MINUTES` | 30 | unused session ends |
| `COOKIE_SECURE` | true | |
| `PASSWORD_SCRYPT_N` | 32768 | power of two, ≥ 16384 |
| `MFA_REQUIRED_ROLES` | "" | comma list of role codes, e.g. `hospital_admin,doctor` |
| `MFA_ISSUER` | `ABDM Hospital` | |
| `CORS_ORIGINS` | `http://localhost:8501,http://127.0.0.1:8501` | comma list |
| `HOSPITAL_NAME`, `HOSPITAL_CODE` | `City General Hospital`, `CGH` | first hospital |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | `admin`, none | `init_db.py` refuses to run while the password is the example value |
| `OCR_SPACE_API_KEY`, `OCR_SPACE_URL`, `OCR_SPACE_ENGINE`, `OCR_SPACE_MAX_KB` | none, `https://api.ocr.space/parse/image`, 3, 1000 | Phase 3 |
| `UPLOAD_DIR`, `MAX_UPLOAD_MB` | `backend/uploads`, 20 | Phase 3 |
| `FHIR_VALIDATOR_JAR`, `JAVA_PATH`, `FHIR_TX_SERVER` | `backend/tools/validator_cli.jar`, none, `https://tx.fhir.org` | Phase 4 |
| `ABDM_HIP_ID`, `ABDM_HIU_ID` | none | Phase 5 default IDs |
| `ALLOW_STAFF_CONSENT_SIMULATION` | false | Phase 5 |
| `RECORD_SEALING_KEY`, `RECORD_SEALING_OLD_KEYS` | none, "" | ≥ 32 chars if set; blank = none |

Properties: `mfa_required_role_list`, `record_sealing_old_key_list`, `cors_origin_list`.

### 1.2 Database and migrations

- `database.py`: engine from `DATABASE_URL` (SQLite: `check_same_thread=False`), `SessionLocal`, declarative
  `Base`, `get_db()` dependency (yield session, close).
- Alembic in `backend/migrations`, `env.py` uses `Base.metadata`. Every schema change is a migration.
- `init_db.py`: runs `alembic upgrade head` (if an old DB has `users` but no `alembic_version`, stamp the baseline
  first), creates roles, the first hospital + admin, and is **safe to re-run** (only adds what is missing).
  `--demo` also seeds demo data (see 1.10).

### 1.3 Phase 1 tables (`app/models.py`)

`utcnow()` helper returns naive UTC.

- **hospitals**: `id`, `name`(200), `code`(20, unique), `hfr_id`(50, unique, nullable), `abdm_hip_id`(50, unique
  index), `abdm_hiu_id`(50, unique index), `facility_type`, `address`(300), `city`, `state`, `pincode`(6),
  `phone`, `email`, `is_active`(default true), `created_at`.
- **roles**: `id`, `code`(unique), `name`, `description`.
- **users**: `id`, `hospital_id`(FK, **nullable** — null for network admin and patients), `role_id`,
  `username`(50, unique, stored lowercase), `password_hash`, `full_name`, `email`, `phone`, `is_active`,
  `token_version`(int, default 0), `mfa_secret`(text, sealed), `mfa_enabled`(default false),
  `mfa_last_step`(int), `last_login_at`, `created_at`. Relationships `hospital`, `role` (joined). Properties
  `role_code`, `role_name`.
- **user_sessions**: `id`(string 64, PK = random token), `user_id`, `created_at`, `last_seen_at`, `expires_at`,
  `revoked_at`.
- **login_failures**: `id`, `username`, `ip_address`, `created_at` (all indexed).
- **doctors**: `id`, `hospital_id`, `user_id`(FK users, **unique**, nullable), `full_name`,
  `registration_number`(unique per hospital), `hpr_id`, `specialization`, `qualification`, `department`, `phone`,
  `email`, `is_active`, `created_at`. Property `username`.
- **audit_logs**: `id`, `hospital_id`, `user_id`, `action`(50, indexed, e.g. `patient.create`), `entity_type`,
  `entity_id`(string), `details`(JSON), `ip_address`, `created_at`(indexed). Property `user_name`.

### 1.4 Roles and permissions (`app/security.py`)

All permissions:

```
dashboard:view  hospital:read  hospital:update  staff:read  staff:manage  doctor:read  doctor:manage
patient:read  patient:create  patient:update  abha:verify  audit:read
clinical:read  consultation:write  prescription:write
document:read  document:write  document:approve  fhir:read  fhir:generate
hip:read  hip:manage  hip:configure  hiu:read  hiu:request  hiu:records
network:manage  portal:view
```

`HOSPITAL_PERMISSIONS = ALL - {network:manage, portal:view}`.

| Role code | Name | Permissions |
|---|---|---|
| `hospital_admin` | Hospital Administrator | all `HOSPITAL_PERMISSIONS` |
| `doctor` | Doctor | dashboard:view, hospital:read, doctor:read, patient:read, patient:create, clinical:read, consultation:write, prescription:write, document:read, document:write, document:approve, fhir:read, fhir:generate, hiu:read, hiu:request, hiu:records |
| `receptionist` | Receptionist | dashboard:view, hospital:read, doctor:read, patient:read, patient:create, patient:update |
| `health_info_staff` | Authorized Health Information Staff | dashboard:view, hospital:read, doctor:read, patient:read, patient:update, abha:verify, audit:read, clinical:read, document:read, document:write, fhir:read, fhir:generate, hip:read, hip:manage, hiu:read, hiu:request |
| `network_admin` | Network Administrator | network:manage only (belongs to no hospital, never sees patient/clinical data) |
| `patient` | Patient | portal:view only (Phase 5) |

Note: health information staff can request HIU records but **cannot view** received record content
(`hiu:records`); receptionists have **no** document access. Finalizing or approving clinical records also requires
a **linked, active doctor profile** (`current_doctor`).

`can_sign_in(user)`: user active; if no hospital, role must be `network_admin` or `patient`; otherwise hospital
must be active.

### 1.5 Passwords

- Hash: **scrypt** (`hashlib.scrypt`, n = `PASSWORD_SCRYPT_N`, r = 8, p = 1, 16-byte random salt, maxmem 256 MB),
  stored as `scrypt$<n>$<r>$<p>$<salthex>$<digesthex>`. Also accept the legacy 3-part format
  `scrypt$<salt>$<digest>` (n = 16384). Compare with `hmac.compare_digest`.
- `needs_rehash()` → true if n lower than configured or r/p differ; upgrade at next successful sign-in.
- Password policy: ≥ 8 chars, at least one letter and one digit.

### 1.6 Sessions, CSRF and authentication

- `create_session(db, user)`: insert `user_sessions` row (`id = secrets.token_urlsafe(32)`, expires after
  `JWT_EXPIRE_MINUTES`); return a JWT HS256 with `sub` (user id), `hid` (hospital id), `ver` (token_version),
  `sid` (session id), `exp`.
- Cookies on sign-in: `abdm_session` = JWT (path `/api`, HttpOnly, Secure per `COOKIE_SECURE`, SameSite=Strict,
  max-age = expire minutes); `abdm_csrf` = random token (path `/`, **not** HttpOnly, same flags).
- `get_session_user` dependency: token from `Authorization: Bearer` or the `abdm_session` cookie. If the cookie is
  used and the method is not GET/HEAD/OPTIONS, header `X-CSRF-Token` must equal cookie `abdm_csrf`
  (`compare_digest`) else 403 `"Request blocked (missing security token). Reload the page."`. Decode JWT requiring
  `exp, sub, ver, sid`; user must exist, `can_sign_in`, `ver == token_version`; session row must exist, belong to
  the user, not be revoked, not expired, and `last_seen_at + SESSION_IDLE_MINUTES > now`. Touch `last_seen_at` at
  most once per 60 s. Any failure → 401 `"Not authenticated or session expired"`.
- `get_current_user`: as above, plus 403 `"Set up two-step sign-in before using the system"` when the user's role
  is in `MFA_REQUIRED_ROLES` and MFA is not enabled.
- `require(permission)` dependency factory: asserts the permission name exists; 403
  `"You do not have permission to perform this action"`.
- `revoke_tokens(user)`: increment `token_version` and set `revoked_at` on all the user's open sessions.
  Called on password change/reset, role change, deactivation, enabling MFA, MFA reset, hospital deactivation.

### 1.7 Sealing at rest (`app/sealing.py`)

Used for MFA secrets now and retrieved records in Phase 5.

- Key = HKDF-SHA256(`RECORD_SEALING_KEY`, salt `b"abdm-hospital-record-sealing"`, info `b"v2"`, 32 bytes); key id =
  first 12 hex chars of SHA-256(key).
- `seal(text)` → `"v2.<keyid>.<base64(nonce12 + AESGCM ciphertext)>"`. If no sealing key is configured, use a legacy
  key = HKDF(`JWT_SECRET`, salt `b"abdm-hospital-hiu-storage"`, info `b"v1"`) and output just the base64 body.
- `unseal(sealed)`: look up the key id among the active and `RECORD_SEALING_OLD_KEYS`; raise `SealingKeyMissing`
  if unknown. `needs_reseal(sealed)` for rotation. `python manage.py reseal-records` re-seals all sealed values with the
  active key.

### 1.8 Two-step sign-in (`app/mfa.py`)

RFC 6238 TOTP: base32 secret from 20 random bytes, HMAC-SHA1, 6 digits, 30 s step, accept ±1 step. Reject a code
whose step ≤ `mfa_last_step` (codes work once). `provisioning_uri` → `otpauth://totp/<issuer>:<username>?secret=…&issuer=…&digits=6&period=30`.
Secret stored **sealed**. No QR code and no recovery codes (an administrator resets MFA).

### 1.9 Phase 1 endpoints

**Auth** (`/api/auth`):

| Method & path | Who | Behaviour |
|---|---|---|
| `POST /login` `{username, password, otp?}` | public | Lowercase username. **Throttle** (failures in last 15 min): ≥5 for same username+IP, ≥20 for the IP, ≥50 for the username → 429 `"Too many failed sign-in attempts. Try again in 15 minutes."`. Unknown user: verify against a dummy hash (equal cost). Wrong password → record failure, audit `auth.login_failed`, 401 `"Invalid username or password"`. Cannot sign in → 403 `"This account is disabled. Contact your hospital administrator."`. MFA enabled and no otp → 401 `{code:"mfa_required", message}`; bad otp → record failure, audit `auth.mfa_failed`, 401 `{code:"mfa_invalid"}`. Success: delete user's failures, rehash if needed, set `last_login_at`, audit `auth.login`, create session, set cookies, return `{access_token, token_type:"bearer", user: CurrentUser}` |
| `GET /me` | signed-in (session user) | `CurrentUser` = user fields + `hospital_name`, sorted `permissions`, `doctor_id` (active linked doctor), `mfa_setup_required`, `session_idle_minutes` |
| `POST /change-password` `{current_password, new_password}` | session user | verify current; set new; `revoke_tokens`; start a new session; return token |
| `POST /logout` | session user | revoke this session, clear cookies, 204 |
| `POST /logout-all` | session user | `revoke_tokens`, clear cookies, 204 |
| `POST /mfa/setup` | session user | new secret (sealed, not yet enabled) → `{secret, uri}` |
| `POST /mfa/enable` `{code}` | session user | verify code → enable, revoke other sessions, new session token |
| `POST /mfa/disable` `{password, code}` | session user | verify both → clear MFA, 204 |

**Hospital** (`/api/hospital`): `GET` (hospital:read) own hospital; `PUT` (hospital:update) name, facility_type,
hfr_id, abdm_hip_id, abdm_hiu_id, address, city, state, pincode, phone, email — HIP/HIU/HFR IDs must be unique
across hospitals (409); audit `hospital.update` with changed field names.

**Staff** (`/api`): `GET /roles` (staff:read) the four hospital roles with their permissions; `GET /staff`
(staff:read, filters `q`, `role`, `is_active`, paged; never lists patient accounts); `GET /staff/{id}`;
`POST /staff` (staff:manage) `{username (^[a-zA-Z0-9._-]{3,50}$), password (policy), full_name, role, email?, phone?}`
→ 409 if username taken; `PATCH /staff/{id}` full_name, email, phone, role, is_active, password (reset) — you
cannot change your own role or deactivate yourself (400); password/role/deactivation → `revoke_tokens`; audit
`staff.update` with `{changes}` (password shown as `"reset"`); `DELETE /staff/{id}/mfa` (staff:manage) reset
two-step sign-in (400 if not set up), revoke sessions, audit `staff.mfa_reset`.

**Doctors** (`/api/doctors`): `GET` (doctor:read, paged, filters), `GET /{id}`, `POST` (doctor:manage)
`{full_name, registration_number(≥3), hpr_id?, specialization?, qualification?, department?, phone?, email?, user_id?}`
— registration number unique per hospital (409); linked user must be a doctor-role user of this hospital and not
linked to another doctor; `PATCH /{id}` same fields + `is_active`.

**Network administration** (`/api/network`, all `network:manage`): `GET /hospitals` (each with `stats`: staff,
active_staff, doctors, patients, shared_records, plus `admins`), `GET /hospitals/{id}`, `POST /hospitals`
`{code (^[A-Za-z0-9]{2,10}$, stored upper), name, …, admin?: {username, password, full_name}}` — default IDs
`SIM_HIP_<CODE>` / `SIM_HIU_<CODE>`; `PATCH /hospitals/{id}` profile fields + `is_active` (deactivating revokes
every staff session, blocks sign-in and, in Phase 5, stops ABDM routing to it; data is kept); `GET /roles`;
`GET|POST /hospitals/{id}/staff`; `PATCH /staff/{user_id}`; `DELETE /staff/{user_id}/mfa`. Every change is audited
**into the audit log of the hospital concerned**. The network admin can **never** reach patient or clinical
endpoints.

**Dashboard** (`/api`): `GET /dashboard` (dashboard:view) → `stats` {total_patients, patients_today,
abha_verified_patients, active_doctors, active_staff (excluding patients), consultations_today (not cancelled)},
`recent_patients` (5, only with patient:read), `recent_activity` (10 audit rows, only with audit:read).
`GET /audit-logs` (audit:read) filters `action` (prefix), `entity_type`, `entity_id`, `user_id`; page_size up to 200.

**App middleware** (`main.py`): CORS from settings with credentials; headers on every response
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; HSTS
(`max-age=31536000; includeSubDomains`) on https; on `/api/*` also `Cache-Control: no-store` and
`Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; sandbox`. A logging filter strips query
strings from uvicorn access logs.

### 1.10 Seed data (`app/demo.py`, `init_db.py`, scripts)

- Default demo password `Demo@1234` for every demo staff user; the first admin uses `ADMIN_PASSWORD`.
- Three synthetic hospitals:

| Code | Name | City | HIP ID / HIU ID | Staff (username → role) |
|---|---|---|---|---|
| CGH | City General Hospital | Mumbai | SIM_HIP_CGH / SIM_HIU_CGH | `admin`, `dr.mehta`, `dr.rao` (doctors), `reception`, `hims` |
| GVH | Green Valley Multispeciality Hospital | Bengaluru | SIM_HIP_GVH / SIM_HIU_GVH | `gvh.admin`, `gvh.shetty` (Cardiology), `gvh.kulkarni` (Endocrinology), `gvh.reception`, `gvh.hims` |
| RMC | Riverside Medical Centre | New Delhi | SIM_HIP_RMC / SIM_HIU_RMC | `rmc.admin`, `rmc.malhotra` (General Medicine), `rmc.sheikh` (Pulmonology), `rmc.reception`, `rmc.hims` |

  Each doctor user has a linked doctor profile with registration number, specialization, qualification,
  department.
- `python manage.py create-network-admin` (default username `superadmin`, asks for name and password; never stored in
  `.env`); `python manage.py reset-password <username>` (any account).

### 1.11 Phase 1 frontend pages

- `login.py`: username + password; on `mfa_required` show a 6-digit code field; on 429/401 show the message; show
  "signed out" reason if any. Hint: staff use their username, patients use their ABHA address.
- `dashboard.py`: metric row of the stats, recent patients (clickable), recent activity.
- `account.py`: change password; two-step sign-in set up (show key + `otpauth://` link, confirm a code) / turn off
  (password + code); **Sign out everywhere**.
- `staff.py` (+ `staff_admin.py` shared widget): list with filters; add user; per user edit role/active/details,
  reset password, reset two-step sign-in.
- `doctors.py`: list, add, edit, link to a login.
- `hospital_profile.py`: view (and edit with hospital:update) profile and ABDM HIP/HIU IDs.
- `audit_logs.py`: filterable table (time, user, action, entity, details).
- `network.py` + `network_hospital.py` (network admin): all hospitals with status, IDs, admins and counts;
  **Add hospital** (with first admin); per hospital: profile/ABDM identity, staff accounts, Deactivate/Activate.

### 1.12 Phase 1 acceptance criteria (write pytest tests in `backend/tests/`)

Use a temporary database per test session and FastAPI `TestClient`.

- [ ] App refuses to start with the example `JWT_SECRET`; `init_db.py` refuses the example admin password; re-running `init_db.py` changes nothing.
- [ ] Sign-in works with cookie (CSRF enforced on unsafe methods) and with Bearer (no CSRF needed).
- [ ] Throttling thresholds 5 / 20 / 50 return 429; wrong passwords from one IP don't lock the user out from another IP below the per-account limit.
- [ ] Sessions end on idle timeout, on logout, on logout-all, on password change, role change, deactivation, hospital deactivation.
- [ ] Legacy/weak hashes are upgraded at sign-in.
- [ ] TOTP: setup → enable → login requires code; a code can't be reused; required roles are blocked (403) until set up; admin reset works.
- [ ] Every endpoint enforces its permission; a user of hospital A gets 404 for hospital B's objects.
- [ ] Network admin can manage hospitals/staff but gets 403 on patient/clinical endpoints; hospital admins can't reach `/network`.
- [ ] Security headers present; audit rows created for each change and contain no patient details.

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

## Phase 1 completion and handoff

1. Run the previous phase tests (if any), the current phase acceptance tests and the appropriate regression checks. Report actual commands and results. Never claim tests or external integrations passed unless executed successfully.
2. Provide the updated directory tree, files added/modified, API and database changes, a concise workflow explanation and a short manual test walkthrough.
3. Count application Python files and lines separately for frontend and backend; exclude tests, migrations, sample data and third-party code. Explain any justified extra files or complexity.
4. Provide Windows PowerShell run/test commands and disclose limitations, missing credentials or external dependencies. Do not reset an existing database or replace an existing `.env` during setup.
5. Stop after Phase 1. Do not start Phase 2 until I provide the next prompt and the current mandatory checks pass.
