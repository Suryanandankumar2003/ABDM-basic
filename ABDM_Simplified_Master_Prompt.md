# Master Build Prompt: ABDM Hospital Interoperability Platform
## Beginner-to-intermediate Python | Compact architecture | Five phases

> **For the AI agent reading this:** you are going to build a complete, working hospital system from scratch.
> It is described here in full detail and split into **5 phases**. Build the phases **in order**. Do not start a
> phase until the previous phase's **acceptance criteria** all pass. Each phase ends with a runnable, tested
> system. Where this document gives an exact name (table, column, endpoint, permission, status value, constant),
> use that exact name: later phases depend on it.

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


## Required local run commands (Windows PowerShell)

Document these in README and verify them in the actual environment where possible. From the project root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Configure a strong JWT secret, admin password and other required settings in .env.
python init_db.py --demo
python -m uvicorn app.main:app --reload --port 8000
```

In another terminal from the project root:

```powershell
cd frontend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

From `backend/` with its virtual environment active, run `python -m pytest` and the quick subset `python -m pytest -k "not hl7 and not e2e"`. Run the validator setup and management subcommands only when the relevant phase is reached. Document local HTTP versus production HTTPS cookie settings; do not turn off production security to make the demo run.

## Start instruction

Start with Phase 1. Explain the plan briefly, then create the actual code in the current workspace. Keep the code simple enough for a beginner-to-intermediate Python developer to explain. Preserve the five-phase requirements, test actual behaviour, and stop at the first phase boundary.
