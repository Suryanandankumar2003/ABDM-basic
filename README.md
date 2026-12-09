# ABDM Hospital Interoperability Platform

## Project overview

This local educational demo covers hospital records, document review, FHIR R4 generation, and simulated ABDM HIP/HIU exchange with patient consent. Demo hospitals, accounts and records are synthetic. The gateway, consent manager, ABHA registry and patient ABHA app are simulated; the app does not connect to NHA or claim regulatory certification.

```mermaid
flowchart LR
    Browser[Streamlit] -->|Bearer token| API[FastAPI]
    API --> Auth[Session and permission checks]
    API --> ORM[SQLAlchemy]
    ORM --> DB[(SQLite or PostgreSQL)]
    API --> Audit[Metadata-only audit log]
```

Streamlit sends requests through a shared HTTP client. FastAPI validates the session, named permission, hospital scope and, for clinical actions, the active doctor profile. SQLAlchemy stores the change and audit metadata. Audit entries keep ids, field names and counts rather than patient values.

## Project structure

Each backend module is one feature with its routes and helpers together, so a reader can follow a feature in one file.

| File | What it contains |
|---|---|
| `backend/app/main.py` | FastAPI app, CORS, security headers, error handler, router registration |
| `backend/app/config.py` | Settings read from `.env` / `.env.local` and environment variables |
| `backend/app/database.py` | SQLAlchemy engine, session factory and the `get_db` dependency |
| `backend/app/models.py` | All database tables |
| `backend/app/schemas.py` | Request bodies (Pydantic) and shared constants such as vital-sign ranges |
| `backend/app/security.py` | Passwords (scrypt), sessions and JWTs, cookies and CSRF, permissions, record sealing |
| `backend/app/services.py` | Small shared helpers: audit log, pagination, hospital scoping |
| `backend/app/hospital.py` | Hospital profile, staff, doctors, dashboard, audit log, network administration |
| `backend/app/clinical.py` | Patients, duplicate checks, ABHA verification, consultations, prescriptions |
| `backend/app/ocr.py` | File checks, text extraction (TXT, DOCX, OCR.space) and rule-based field extraction |
| `backend/app/documents.py` | Document upload, background extraction, staff review, doctor approval |
| `backend/app/fhir.py` | Turning approved data into FHIR R4 document Bundles |
| `backend/app/fhir_records.py` | Stored FHIR records: versions, local checks, HL7 validation, routes |
| `backend/app/abdm.py` | ABDM simulation helpers, transfer encryption and the HIP routes |
| `backend/app/hiu.py` | HIU consent requests, receiving encrypted records, retention |
| `backend/app/portal.py` | Patient portal: own records, consent decisions, ABHA profile sharing |
| `backend/app/demo.py` | Synthetic demo hospitals, staff and patients |
| `backend/init_db.py`, `backend/manage.py` | Database setup and command-line maintenance |
| `frontend/streamlit_app.py` | Sign-in, menu and page registration |
| `frontend/api.py`, `frontend/ui.py` | Backend calls and shared page helpers (`run`, `load`, `go`, tables) |
| `frontend/*_pages.py` | Hospital, clinical, records (documents/FHIR) and ABDM pages |

## Setup on Windows

Open two PowerShell terminals in the project root.

Backend terminal:

```powershell
cd backend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env) -and -not (Test-Path .env.local)) { Copy-Item .env.example .env }
```

Edit `backend/.env` or `backend/.env.local` before initializing. When both exist, `.env.local` overrides `.env`. Set a random `JWT_SECRET` of at least 32 characters, a separate random `RECORD_SEALING_KEY`, a strong `ADMIN_PASSWORD`, and a `PORTAL_PASSWORD`. Generate each random key separately with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. The example has `COOKIE_SECURE=false` for local HTTP; use `true` behind HTTPS. Then run:

```powershell
python init_db.py --demo
python -m uvicorn app.main:app --reload --port 8000
```

To install the pinned Java 21 runtime, official HL7 FHIR Validator CLI 7.0.1, and ABDM NRCES package, run this
once from the project root in PowerShell:

```powershell
.\backend\setup_validator.ps1
```

The validator uses FHIR R4 4.0.1 and `ndhm.in#6.5.0`. `FHIR_TX_SERVER=https://tx.fhir.org` enables online
terminology checks. Set `FHIR_TX_SERVER=n/a` for offline structure/profile validation; terminology codes cannot
be checked in that mode. Both modes use synthetic demonstration records only.

Frontend terminal:

```powershell
cd frontend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

Open `http://localhost:8501`. The API and Swagger docs are at `http://localhost:8000` and `http://localhost:8000/docs`.

For HTTPS, terminate TLS at a trusted reverse proxy, set `COOKIE_SECURE=true`, restrict CORS origins, and configure Uvicorn proxy headers for that proxy. Keep `.env` private and do not expose the local demo directly to the public internet.

## Demo accounts

| Hospital | City | Administrator | Other staff |
|---|---|---|---|
| City General Hospital (CGH) | Mumbai | `admin` | `dr.mehta`, `dr.rao`, `reception`, `hims` |
| Green Valley Multispeciality Hospital (GVH) | Bengaluru | `gvh.admin` | `gvh.shetty`, `gvh.kulkarni`, `gvh.reception`, `gvh.hims` |
| Riverside Medical Centre (RMC) | New Delhi | `rmc.admin` | `rmc.malhotra`, `rmc.sheikh`, `rmc.reception`, `rmc.hims` |

The initial `admin` uses `ADMIN_PASSWORD`. Other seeded staff use `Demo@1234`. The seven demo patients sign in with their ABHA addresses (`surya@abdm`, `ramesh.kumar@abdm`, `sita.devi@abdm`, `arjun.singh@abdm`, `meera.nair@abdm`, `farhan.ali@abdm`, `lakshmi.iyer@abdm`) and the configured `PORTAL_PASSWORD`. Change all demo passwords before use beyond local synthetic-data testing.

Create a network administrator or reset an account password from `backend/`:

```powershell
python manage.py create-network-admin
python manage.py reset-password dr.mehta
python manage.py reseal-records
```

`reseal-records` rotates encrypted received-record copies to the current `RECORD_SEALING_KEY`.

## Tables and API

Phase 1 creates `hospitals`, `roles`, `users`, `user_sessions`, `login_failures`, `doctors`, and `audit_logs`. Alembic manages the schema, and `init_db.py` only adds missing seed rows when rerun.

The API includes `/api/auth/*`, `/api/hospital`, `/api/roles`, `/api/staff*`, `/api/doctors*`, `/api/network*`, `/api/dashboard`, `/api/audit-logs`, `/api/health`, `/api/patients*`, `/api/consultations*`, `/api/conditions/{id}`, `/api/prescriptions*`, and `/api/terminology`. Patient, consultation, condition and prescription records are scoped to the signed-in user's hospital; a cross-hospital ID lookup returns 404. Receptionists can register and update patient demographics but cannot read consultations, prescriptions or medical history.

## Phase 2: patients and clinical workflow

The additive Alembic migration creates `patients`, `encounters`, `conditions`, `prescriptions` and `prescription_items` without removing Phase 1 data. Running `python init_db.py --demo` is safe to repeat and adds the synthetic patients at the hospitals listed above. ABHA identifiers start unverified and are searchable only after local verification.

Doctors with an active linked doctor profile can start a consultation from a patient profile, save its complaint, history, findings, vitals, diagnoses and treatment plan, then finalize it. Finalized consultations are locked. Doctors can create a multi-item prescription, save it, submit it for approval, then approve, return or cancel it. Approved records appear in patient medical history; drafts and cancelled records do not.

For a local walkthrough, sign in as `dr.mehta` with the synthetic staff password `Demo@1234`, or sign in as `admin` using the configured `ADMIN_PASSWORD`. Register a synthetic patient, review any duplicate candidates, start a consultation, add a diagnosis and vitals, finalize it, then create and approve a prescription. The synthetic seed includes ABHA identifiers that you can verify using the staff-check simulation.

## Phase 3: clinical documents

Phase 3 adds private document upload and OCR extraction for supported image and PDF documents. TXT and DOCX are read locally. Set `OCR_SPACE_API_KEY` in `backend/.env` or `backend/.env.local` to enable OCR.space; without a key, OCR extraction is marked failed and staff can still enter information manually. Configure `OCR_SPACE_URL`, `OCR_SPACE_ENGINE`, `OCR_SPACE_MAX_KB`, `MAX_UPLOAD_MB` and `UPLOAD_DIR` in the same environment file if needed. Do not submit real patient records to the external OCR service; use synthetic examples only.

Run the additive migration after installing backend requirements:

```powershell
cd backend
python -m alembic upgrade head
```

Users with document permissions can upload and review files from **Documents**. Staff link a patient and doctor, review OCR fields, then submit. Only an authorized account with an active doctor profile can approve or return a pending document. Files are stored in the private `backend/uploads/` directory and are served only through an authenticated, hospital-scoped endpoint. Five synthetic examples are in `prescription/`.

The API endpoints are `GET/POST /api/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/file`, `POST /api/documents/{id}/extract`, `PUT /api/documents/{id}`, and `POST /api/documents/{id}/{submit|approve|reject|cancel}`. OCR classification and field confidence are simple rule-based estimates that require human review where uncertain; this is not a clinical decision system.

## Manual Phase 1 walkthrough

1. Sign in as `admin` and open the dashboard and audit log.
2. Create a staff account, then change its role or reset its password.
3. Add a doctor profile and link it to a doctor login.
4. Update the hospital profile and confirm the change appears in the audit log.
5. Create a network administrator with `manage.py create-network-admin`. Sign in as that account to add a hospital, edit its profile, and manage its staff.
6. In My account, change the password and use **Sign out everywhere** to revoke other sessions.

## Tests

From `backend/` with its virtual environment active:

```powershell
python -m pytest
python -m pytest -k "not hl7 and not e2e"
```

Tests use temporary SQLite databases and FastAPI `TestClient`. They cover Phase 1 authentication, initialization, permissions, hospital isolation and audits, plus Phase 2 validation, duplicate detection, ABHA verification, consultation and prescription lifecycles, history access, and forward migration of an unversioned Phase 1 database.

## Phase 4: FHIR document generation and validation

Approved consultations, prescriptions and reviewed clinical documents can be generated as versioned FHIR R4
document Bundles. Bundles use the pinned NRCES profiles, deterministic resource identifiers, and local structural
pre-checks. Reviewed document fields are included only when accepted or edited; unverified ABHA identifiers and
unverified ICD-10 codings are excluded. The original document is attached to its generated record. Each record
can be previewed, downloaded, or checked with the official HL7 validator. Regeneration increments the record
version and clears previous validation results. A record is eligible for Phase 5 sharing only while its source
remains approved and its current generated version has passed official validation.

Configure `FHIR_VALIDATOR_JAR`, `JAVA_PATH` and `FHIR_TX_SERVER` in `backend/.env` if the defaults do not fit
the local setup. The setup script checks the Temurin download against its published SHA-256 checksum and uses
the official HL7 release asset. It places third-party tools in ignored `backend/tools/`; do not commit them.
Run `python manage.py fhir-conformance` from `backend/` to generate and validate synthetic examples for all
seven ABDM record types. The command reports each status and exits unsuccessfully if official validation cannot
run or finds errors. Ordinary tests do not need Java and can be run with `python -m pytest -k "not hl7"`.

From **FHIR records**, filter generated records by patient, source or validation status. Detail pages show
pre-checks, validator messages, resource references and the complete Bundle. Approved consultation, prescription
and document detail pages have a **Generate FHIR record** action. Document approval also creates its FHIR record
in the same database transaction, so a generation error prevents the approval from being reported as successful.

Only synthetic clinical data belongs in this demo. `FHIR_TX_SERVER=n/a` performs offline structural/profile
validation and cannot verify terminology. The platform is not a live ABDM connection or a production certification.

## Phase 5: simulated ABDM exchange

The exchange code is in `backend/app/abdm.py` (shared helpers, encryption, HIP), `backend/app/hiu.py` and
`backend/app/portal.py`; see [Project structure](#project-structure).

| Component | Function | Status |
|---|---|---|
| Gateway, consent manager, ABHA registry and ABHA app | Route requests and patient decisions | Simulated locally |
| HIP | Link eligible records, check consent, encrypt for the HIU | Implemented locally |
| HIU | Validate consent scope, decrypt, check checksum, seal and retain copies | Implemented locally |
| Patient portal | View verified local records, grant, deny or revoke requests | Implemented locally |
| NHA sandbox/live gateway | Remote identity, signed artefacts and callbacks | Not connected |

```mermaid
sequenceDiagram
    participant Staff as Requesting doctor
    participant Portal as Patient portal
    participant HIP as Providing hospital HIP
    participant HIU as Requesting hospital HIU
    Staff->>HIU: Request types, purpose, dates
    Portal->>HIU: Grant selected types
    HIU->>HIP: Consent artefact and public key
    HIP->>HIP: Check linked, valid FHIR and consent scope
    HIP-->>HIU: ECDH/AES-GCM ciphertext and MD5 checksum
    HIU->>HIU: Decrypt, verify and seal copy
    Portal->>HIU: Revoke
    HIU->>HIU: Erase received copies
```

The additive Phase 5 migration adds `hip_patient_links`, `care_contexts`, `hip_consents`, `hiu_consent_requests`, `hiu_consent_artefacts`, `hiu_data_requests`, `retrieved_records` and `abha_profile_requests`. Patient accounts have no hospital ID. Staff and doctor permissions remain hospital scoped; `hiu:records` controls viewing received clinical content. External record views are audited without storing clinical values in the audit details.

```mermaid
flowchart LR
    Patient[Patient portal] -->|approve basic profile or consent| API[FastAPI simulation]
    Doctor[Doctor or HIMS] -->|request, link or view| API
    API --> Registry[Simulated ABHA registry]
    API --> HIP[Providing HIP]
    HIP -->|encrypted Bundle| HIU[Requesting HIU]
    HIP --> FHIR[Validated FHIR record]
    HIU --> Storage[(Sealed received copy)]
```

```mermaid
erDiagram
    PATIENT ||--o{ CARE_CONTEXT : has
    FHIR_RECORD ||--|| CARE_CONTEXT : identifies
    PATIENT ||--o{ HIP_PATIENT_LINK : verifies
    PATIENT ||--o{ HIU_CONSENT_REQUEST : requests
    HIU_CONSENT_REQUEST ||--o{ HIU_CONSENT_ARTEFACT : grants
    HIU_CONSENT_ARTEFACT ||--o{ HIU_DATA_REQUEST : transfers
    HIU_DATA_REQUEST ||--o{ RETRIEVED_RECORD : stores
    PATIENT ||--o{ ABHA_PROFILE_REQUEST : shares
```

```mermaid
sequenceDiagram
    participant User
    participant API
    participant DB
    User->>API: Sign in with password
    API->>DB: Check throttle, scrypt, role and session
    API-->>User: HttpOnly session cookie and CSRF token
    User->>API: Clinical request with session and CSRF
    API->>DB: Check permission and hospital ownership
```

```mermaid
flowchart LR
    Upload[Private document upload] --> OCR[OCR suggestion]
    OCR --> Review[Human review and approval]
    Review --> FHIR[FHIR document Bundle]
    FHIR --> HL7[Official HL7 validation]
    HL7 --> Context[HIP care context]
    Context --> Consent[Patient consent]
    Consent --> Exchange[Encrypted exchange]
```

```mermaid
flowchart TD
    Reception[Receptionist: register patient] --> Doctor[Doctor: approve consultation and prescription]
    Doctor --> HIMS[HIMS: verify ABHA and link valid FHIR]
    HIMS --> Patient[Patient: grant or deny consent]
    Patient --> Requester[Requesting doctor: review received copies]
```

```mermaid
stateDiagram-v2
    [*] --> ApprovedSource
    ApprovedSource --> GeneratedFHIR
    GeneratedFHIR --> OfficiallyValid: HL7 validation passes
    OfficiallyValid --> LinkedContext: ABHA verified and linked
    LinkedContext --> Shared: Patient grants scoped consent
    Shared --> Erased: Consent revoked or retention expires
    GeneratedFHIR --> GeneratedFHIR: Regenerate and reset validation
```

| Setting | Purpose | Default |
|---|---|---|
| `ABDM_HIP_ID`, `ABDM_HIU_ID` | Fallback simulated facility identifiers; hospital profile IDs take priority | Local simulation IDs |
| `ALLOW_STAFF_CONSENT_SIMULATION` | Enable staff grant/deny/revoke demo helpers | `false` |
| `RECORD_SEALING_KEY` | Dedicated secret for sealed received records | Required before receiving |
| `RECORD_SEALING_OLD_KEYS` | Comma-separated previous keys for reading older copies | Empty |
| `PORTAL_PASSWORD` | Password assigned to synthetic patient portal accounts at seed time | No portal accounts seeded |
| `FHIR_TX_SERVER` | Official validator terminology endpoint | `https://tx.fhir.org` |
| `JAVA_PATH`, `FHIR_VALIDATOR_JAR` | Official validator runtime and JAR | Java discovery; `backend/tools/validator_cli.jar` |

The HIP exposes `/api/hip/status`, `/network`, `/patients/{id}`, `/patients/{id}/link-token`, `/patients/{id}/care-contexts/link`, `/care-contexts` and `/consents`. The HIU exposes `/api/hiu/dashboard`, `/requests`, `/requests/{id}`, `/patients/{id}/records`, `/records/{id}` and `/records/{id}/validate`. The patient endpoints are `/api/portal/me`, `/consents`, `/consents/{id}/decide`, `/consents/{id}/revoke`, `/profile-requests` and `/profile-requests/{id}/decide`. Staff request basic ABHA details using `/api/abha-profile/requests`; a patient approval can be used once, within 30 minutes, with exact ABHA identifiers. The `/api/hip/simulate/*` and `/api/hiu/simulate/*` staff decision helpers require `ALLOW_STAFF_CONSENT_SIMULATION=true`; keep it false for normal patient decisions.

After the official validator is installed, from `backend/` run:

```powershell
python manage.py fhir-conformance
python manage.py seed-shared-records
python manage.py seed-more-patients
python -m pytest
python -m pytest -k "not hl7 and not e2e"
```

`seed-shared-records` uses authenticated API calls to create and validate synthetic consultations and prescriptions at the demo hospitals, then verifies ABHA links and links their care contexts. It is safe to rerun. `seed-more-patients` creates 100 synthetic portal accounts and patients with 75 single visits and 25 frequent visitors with eight visits across two hospitals; it validates their FHIR records and links them. Both commands stop before writing if Java 21 or the validator JAR is missing. Validation of hundreds of bundles can take hours.

For the manual exchange: sign in as `gvh.hims` and `rmc.hims` to verify Surya's ABHA and link validated care contexts. Sign in as `dr.mehta` at CGH and request Surya's records. Sign in as `surya@abdm` to grant the request. Return as `dr.mehta` to see received, sealed records from both hospitals and any lab trends. Revoke in the portal and confirm the received copies disappear. In a one hospital installation, a simulated Sunrise Clinic supplies five synthetic encrypted records for a matching consent request. These records are labeled **SIMULATED**.

### Security and operational limits

Session cookies are HttpOnly, Secure under HTTPS and SameSite Strict with double-submit CSRF; API clients can use Bearer tokens. Sessions have idle and absolute expiry; passwords use scrypt and login attempts are throttled. All clinical endpoints enforce named permissions and hospital ownership. The HIP shares only currently approved, officially valid FHIR records within linked care contexts and granted date/type scope. Each transfer uses X25519, HKDF-SHA256 and AES-GCM; the HIU checks the plaintext MD5 checksum required by this simulation and seals its retained copy with the dedicated rotatable record key. Expired copies are removed on HIU list/read and revocation erases them immediately. The API sends `nosniff`, frame-denial, no-referrer, no-store and CSP headers, plus HSTS under HTTPS. Uploads stay private; OCR may send synthetic files to the configured third-party OCR service.

| Control | Enforced in |
|---|---|
| Session, CSRF, scrypt and throttling | `backend/app/security.py` |
| Named permissions and hospital isolation | FastAPI dependencies and scoped queries |
| Consent, record approval and validation status | HIP and HIU exchange functions |
| X25519/AES-GCM, checksums and one-time push tokens | `backend/app/abdm.py` and `backend/app/hiu.py` |
| Sealed storage, key rotation and retention | `backend/app/security.py` and HIU reads |
| Metadata-only audit, private uploads and response headers | API endpoints and middleware |

The exchange has not been verified against published Fidelius test vectors or real ABDM peers. Consent artefact signatures and live gateway JWTs are not verified because there is no live gateway. The one-hospital external HIP and registry are synthetic. SQLite is suitable for this local demo, not a multi-instance production deployment. `seed-more-patients` and the seven-record official conformance check require the Java validator and NRCES package. Offline validation (`FHIR_TX_SERVER=n/a`) checks structure and profiles without online terminology checks. Medicine names are free text without drug codes. OCR's free-plan size and page limits apply; WEBP and large images are converted to JPEG before OCR. Sign-in uses a password without two-factor authentication, and there are no automated Streamlit UI tests. Never enter real patient data into this demonstration system.
