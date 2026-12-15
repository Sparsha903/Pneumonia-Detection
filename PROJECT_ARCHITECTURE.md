# PneumoVision AI — Detailed Project & System Architecture

> **AI-Powered Pneumonia Detection & Clinical Decision Support System**

PneumoVision AI is a full-stack clinical decision support web application built for hospital radiologists, physicians, and administrators. It combines a **FastAPI** backend, a **React + Tailwind CSS** frontend, a fine-tuned **VGG16 Deep Learning** model for Chest X-Ray classification, **Grad-CAM** explainable AI heatmaps, automated **ReportLab PDF** generation, and **MongoDB** persistence with role-based access control (RBAC) and production security hardening.

---

## Table of Contents

1. [System Overview & Clinical Workflow](#1-system-overview--clinical-workflow)
2. [High-Level System Architecture](#2-high-level-system-architecture)
3. [AI Inference & Grad-CAM Pipeline](#3-ai-inference--grad-cam-pipeline)
4. [End-to-End Request & Diagnostic Sequence](#4-end-to-end-request--diagnostic-sequence)
5. [Security & Middleware Architecture](#5-security--middleware-architecture)
6. [Database Schema & Entity-Relationship Diagram](#6-database-schema--entity-relationship-diagram)
7. [API Endpoints Reference](#7-api-endpoints-reference)
8. [Codebase Structure](#8-codebase-structure)
9. [Deployment & Infrastructure Architecture](#9-deployment--infrastructure-architecture)
10. [Model Evaluation Benchmark](#10-model-evaluation-benchmark)
11. [Legal Disclaimer](#11-legal-disclaimer)

---

## 1. System Overview & Clinical Workflow

PneumoVision AI assists clinicians in screening Chest X-Ray (CXR) radiographs for pneumonia while keeping the diagnostic reasoning transparent:

- **Physician Portal (`doctor` role)**: Register and manage assigned patients (`PAT0001`, `PAT0002`, ...), upload Chest X-Rays for instant AI screening, inspect side-by-side Grad-CAM heatmaps highlighting lung opacities, review severity tiers (`Low`, `Medium`, `High`), and export hospital-grade PDF diagnostic reports.
- **Administrator Portal (`admin` role)**: Provision and manage physician accounts, monitor hospital-wide analytics, and review system audit logs.
- **Explainable AI (XAI)**: Uses TensorFlow `GradientTape` on the `block5_conv3` convolutional layer of VGG16 to produce visual class activation overlays, ensuring clinicians can verify *where* the model focused.

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    subgraph Client["Client Tier (Browser)"]
        UI["React 18 + Vite SPA<br/>Tailwind CSS, Chart.js, Axios"]
        Guards["Route Guards<br/>ProtectedRoute / DoctorRoute / AdminRoute"]
        UI --- Guards
    end

    subgraph Security["API Gateway & Security Middleware (FastAPI)"]
        SH["SecurityHeadersMiddleware<br/>CSP, X-Frame-Options: DENY, nosniff, no-store"]
        RL["RateLimitMiddleware<br/>/auth: 5/min | /predict: 30/min | general: 100/min"]
        CORS["CORSMiddleware<br/>Strict Origins, Methods & Headers"]
        SH --> RL --> CORS
    end

    subgraph Routers["FastAPI Application Layer (backend/app/api/)"]
        R_Auth["/auth<br/>Login, Register, Profile (JWT + bcrypt)"]
        R_Admin["/admin<br/>Doctor Management & Audit"]
        R_Pat["/patient<br/>CRUD + Doctor Data Isolation"]
        R_Pred["/predict<br/>X-Ray Upload & AI Inference"]
        R_Rep["/report<br/>PDF Generation & Download"]
        R_Dash["/dashboard<br/>KPIs & Volume Analytics"]
    end

    subgraph CoreServices["AI & Document Services"]
        ML["ModelLoader Singleton<br/>pneumovision_vgg16_final.keras (VGG16)"]
        GC["Grad-CAM Engine<br/>TensorFlow GradientTape (block5_conv3) + OpenCV JET"]
        PDF["ReportLab PDF Service<br/>Demographics, Banner, Heatmaps, Disclaimer"]
        ML --> GC
    end

    subgraph Storage["Persistence & File Storage"]
        DBMgr["DatabaseManager<br/>Async Motor Client + Local Resilient Fallback"]
        Atlas[("MongoDB Atlas / Local Mock DB<br/>users, patients, predictions, reports, audit_logs")]
        FS[("Static File Storage<br/>uploads/ | heatmaps/ | reports/")]
        DBMgr --> Atlas
    end

    Client -->|"HTTPS / REST JSON + Bearer JWT"| Security
    Security --> Routers
    R_Pred --> ML
    R_Pred --> FS
    R_Rep --> PDF
    R_Rep --> FS
    Routers --> DBMgr
```

---

## 3. AI Inference & Grad-CAM Pipeline

### 3.1 Singleton Model Loading
To avoid cold-start latency on every X-Ray upload, `ModelLoader` (`backend/app/ai/model_loader.py`) loads `pneumovision_vgg16_final.keras` **once** during FastAPI `lifespan` startup using legacy Keras compatibility (`TF_USE_LEGACY_KERAS=1`).
- **Input Shape**: `(None, 224, 224, 3)`
- **Output Shape**: `(None, 1)` (binary sigmoid probability)

### 3.2 Grad-CAM Localization (`backend/app/ai/gradcam.py`)
Grad-CAM (Selvaraju et al., 2017) explains *why* the VGG16 classifier predicted `PNEUMONIA` or `NORMAL`:

```mermaid
flowchart LR
    Img["Input Chest X-Ray<br/>(224 x 224 x 3 Tensor)"] --> VGG["VGG16 Backbone<br/>up to block5_conv3"]
    VGG -->|"Feature Maps A^k<br/>(14 x 14 x 512)"| Tape["tf.GradientTape"]
    VGG --> Head["Classification Head<br/>Sigmoid Output y"]
    Head -->|"Score y"| Tape
    Tape -->|"Gradients dy / dA^k"| GAP["Global Average Pooling<br/>Importance Weights alpha_k"]
    GAP --> Weight["Weighted Sum<br/>sum(alpha_k * A^k)"]
    Weight --> ReLU["ReLU + Normalize [0, 1]"]
    ReLU --> Resize["Resize to Original Image<br/>+ OpenCV JET Colormap"]
    Resize --> Overlay["Alpha Blend (0.45)<br/>Saved to heatmaps/"]
```

---

## 4. End-to-End Request & Diagnostic Sequence

```mermaid
sequenceDiagram
    actor Doctor as Physician
    participant FE as React Frontend
    participant MW as FastAPI Security Middleware
    participant API as /predict & /report Routers
    participant AI as VGG16 + Grad-CAM Engine
    participant DB as MongoDB (DatabaseManager)
    participant FS as Disk Storage

    Doctor->>FE: Select Patient & Upload Chest X-Ray
    FE->>MW: POST /predict (Multipart Image + Bearer JWT)
    MW->>MW: Verify Rate Limit (30/min) & Apply Security Headers
    MW->>API: Forward Authenticated Request
    API->>API: Decode JWT, Verify Doctor Role & Patient Ownership
    API->>FS: Save Original X-Ray to uploads/
    API->>AI: Run VGG16 Inference on (224, 224, 3) Tensor
    AI->>AI: Compute GradientTape on block5_conv3 & JET Overlay
    AI-->>API: Prediction, Confidence, Severity & Heatmap Array
    API->>FS: Save Grad-CAM Overlay to heatmaps/
    API->>DB: Insert PredictionDocument & AuditLogDocument
    API-->>FE: Return Prediction JSON + Image/Heatmap URLs
    FE-->>Doctor: Display Diagnosis, Confidence & Grad-CAM Visual

    Doctor->>FE: Click "Generate PDF Report"
    FE->>API: POST /report/generate/{pred_id}
    API->>DB: Fetch Patient & Prediction Records
    API->>FS: Build PDF with ReportLab & Save to reports/
    API->>DB: Insert ReportDocument
    API-->>FE: Return Report ID & Download Link
```

---

## 5. Security & Middleware Architecture

PneumoVision AI enforces defense-in-depth across the network, application, and data layers:

```mermaid
flowchart LR
    Req["Incoming HTTP Request"] --> H["1. SecurityHeadersMiddleware"]
    H --> R["2. RateLimitMiddleware"]
    R --> C["3. CORSMiddleware"]
    C --> A["4. JWT & Input Sanitization"]
    A --> RBAC["5. Role & Ownership Guard"]

    H -.->|"Adds"| H1["CSP, X-Frame-Options: DENY,<br/>X-Content-Type-Options: nosniff,<br/>Cache-Control: no-store"]
    R -.->|"Sliding Window"| R1["/auth: 5 req/min<br/>/predict: 30 req/min<br/>General: 100 req/min"]
    A -.->|"Protects"| A1["PyJWT HS256 + Passlib bcrypt<br/>sanitize_input() anti-XSS"]
    RBAC -.->|"Isolates"| RB1["Doctor: Own Patients Only<br/>Admin: Global & User Mgmt"]
```

### Key Security Controls
- **No Hardcoded Secrets**: `backend/app/core/config.py` loads `MONGODB_URI` and `JWT_SECRET_KEY` from `.env`.
- **Production Error Handling**: When `DEBUG=false`, Swagger (`/docs`), ReDoc (`/redoc`), and stack traces are disabled; `global_exception_handler` returns a sanitized 500 response.
- **Data Isolation**: Physicians can only view, update, predict on, or download reports for patients assigned to their `doctor_id`.
- **Frontend Route Guards (`frontend/src/App.jsx`)**: `ProtectedRoute`, `DoctorRoute`, and `AdminRoute` enforce role separation in the UI, while `frontend/src/api/axios.js` attaches Bearer tokens and handles 401 session expiration cleanly.

---

## 6. Database Schema & Entity-Relationship Diagram

`DatabaseManager` (`backend/app/database/connection.py`) connects asynchronously to **MongoDB Atlas** via `motor.motor_asyncio`. If Atlas is unreachable (e.g., IP not whitelisted or offline), it seamlessly falls back to an in-memory `mongomock-motor` database so local clinical demos and testing continue without interruption.

```mermaid
erDiagram
    USERS ||--o{ PATIENTS : "assigned to (doctor_id)"
    USERS ||--o{ PREDICTIONS : "performs (doctor_id)"
    USERS ||--o{ AUDIT_LOGS : "triggers (user_id)"
    PATIENTS ||--o{ PREDICTIONS : "has scans (patient_id)"
    PREDICTIONS ||--o| REPORTS : "generates (prediction_id)"
    PATIENTS ||--o{ REPORTS : "belongs to (patient_id)"

    USERS {
        ObjectId _id PK
        string username
        string email
        string hashed_password
        string full_name
        string role "doctor | admin"
        string department
        boolean is_active
        datetime created_at
    }

    PATIENTS {
        ObjectId _id PK
        string patient_id "e.g. PAT0001"
        string full_name
        int age
        string gender "Male | Female | Other"
        string phone
        string email
        list symptoms
        string doctor_id FK
        string doctor_name
        datetime created_at
    }

    PREDICTIONS {
        ObjectId _id PK
        string patient_id FK
        string prediction "NORMAL | PNEUMONIA"
        float confidence
        string severity "Low | Medium | High | N/A"
        list recommendations
        string heatmap_path
        string image_path
        string inference_time
        string model_version
        string doctor_id FK
        boolean report_generated
        datetime created_at
    }

    REPORTS {
        ObjectId _id PK
        string prediction_id FK
        string patient_id FK
        string doctor_id FK
        string pdf_path
        datetime created_at
    }

    AUDIT_LOGS {
        ObjectId _id PK
        string user_id FK
        string action "CREATE | UPDATE | DELETE | VIEW | PREDICT | LOGIN"
        string resource "patient | prediction | report | auth | users"
        string resource_id
        string ip_address
        dict details
        datetime timestamp
    }
```

---

## 7. API Endpoints Reference

| Module | Method | Endpoint | Description | Access |
|---|---|---|---|---|
| **Auth** | `POST` | `/auth/register` | Register a new physician/admin account | Public |
| | `POST` | `/auth/login` | Authenticate (username or email) & issue JWT | Public |
| | `GET` | `/auth/me` | Get current authenticated user profile | Authenticated |
| **Admin** | `GET/POST/PUT/DELETE` | `/admin/*` | Manage physician accounts & system oversight | Admin Only |
| **Patients** | `POST` | `/patient/create` | Register new patient with sequential ID (`PAT0001`) | Doctor / Admin |
| | `GET` | `/patient/list` | Paginated patient directory (isolated per doctor) | Doctor / Admin |
| | `GET` | `/patient/{id}` | Retrieve patient profile and scan timeline | Doctor / Admin |
| | `PUT` | `/patient/update/{id}` | Update patient demographics & symptoms | Doctor / Admin |
| | `DELETE` | `/patient/delete/{id}` | Delete patient record | Doctor / Admin |
| **AI Predict** | `POST` | `/predict` | Upload Chest X-Ray, run VGG16 + Grad-CAM | Doctor / Admin |
| | `GET` | `/predict/history` | List recent AI predictions | Doctor / Admin |
| **Reports** | `POST` | `/report/generate/{pred_id}` | Generate hospital PDF report via ReportLab | Doctor / Admin |
| | `GET` | `/report/download/{rpt_id}` | Download generated PDF file | Doctor / Admin |
| **Dashboard** | `GET` | `/dashboard` | Aggregated KPIs & Chart.js volume metrics | Doctor / Admin |
| **System** | `GET` | `/health` | App health & loaded VGG16 model metadata | Public |

---

## 8. Codebase Structure

```text
PneumoVision-AI-main/
├── pneumovision_vgg16_final.keras   # Fine-tuned VGG16 model weights
├── evaluation_metrics.csv           # Clinical validation benchmark scores
├── docker-compose.yml               # Multi-container orchestration
├── Dockerfile.backend               # FastAPI + TensorFlow container
├── Dockerfile.frontend              # React + Nginx container
├── .env.example                     # Environment variable template
├── backend/
│   ├── main.py                      # FastAPI app, lifespan, middleware, static mounts
│   ├── requirements.txt             # Python dependencies
│   └── app/
│       ├── ai/
│       │   ├── model_loader.py      # Singleton VGG16 loader & preprocessor
│       │   └── gradcam.py           # TensorFlow GradientTape + OpenCV JET overlay
│       ├── api/
│       │   ├── auth.py              # Login, registration, profile
│       │   ├── admin.py             # Admin-only doctor management
│       │   ├── patients.py          # Patient CRUD & ownership checks
│       │   ├── predict.py           # X-Ray upload & inference endpoint
│       │   ├── reports.py           # PDF generation & download endpoints
│       │   └── dashboard.py         # Analytics & KPIs
│       ├── core/
│       │   ├── config.py            # Pydantic settings (.env loader)
│       │   ├── security.py          # JWT, bcrypt, RBAC, XSS sanitization
│       │   └── middleware.py        # SecurityHeaders & RateLimit middlewares
│       ├── database/
│       │   ├── connection.py        # Async Motor + Resilient Local Fallback
│       │   └── models.py            # MongoDB document schemas
│       └── services/
│           └── pdf_report.py        # ReportLab PDF builder
├── frontend/
│   └── src/
│       ├── App.jsx                  # Router & Protected/Doctor/Admin guards
│       ├── api/axios.js             # Axios instance & JWT interceptors
│       ├── context/                 # AuthContext & ThemeContext (Dark/Light)
│       ├── components/              # Layout, AdminLayout, Sidebar, Navbar
│       └── pages/                   # Login, Dashboard, Prediction, PatientRegistration,
│                                    # PatientHistory, ReportViewer, AdminDoctors, Settings
└── presentation/
    ├── index.html                   # 10-slide animated seminar presentation
    ├── SPEECH_SCRIPT.md             # Verbatim seminar presentation script
    └── assets/                      # Institution logos & Grad-CAM sample visuals
```

---

## 9. Deployment & Infrastructure Architecture

PneumoVision AI supports both containerized production deployment via Docker Compose and local development execution.

```mermaid
flowchart LR
    User["Clinician / Admin Browser"] -->|"Port 3000 (Docker)<br/>or 5173 (Vite Dev)"| FE["Frontend Container<br/>pneumovision_frontend<br/>React SPA + Nginx"]
    FE -->|"REST API Calls<br/>Port 8000"| BE["Backend Container<br/>pneumovision_backend<br/>Uvicorn + FastAPI + TF 2.17"]
    BE <-->|"Persistent Volumes"| Vol["./backend/uploads<br/>./backend/heatmaps<br/>./backend/reports"]
    BE <-->|"TLS / Async Motor"| Atlas[("MongoDB Atlas Cluster")]
```

### Running with Docker Compose
```bash
docker-compose up --build -d
```
- **Frontend**: `http://localhost:3000`
- **Backend API**: `http://localhost:8000`

### Running Locally
- **Backend**: `uvicorn main:app --host 0.0.0.0 --port 8000` (from `backend/`)
- **Frontend**: `npm run dev` (from `frontend/`, served at `http://localhost:5173`)

---

## 10. Model Evaluation Benchmark

Validated on the clinical evaluation test set (`evaluation_metrics.csv`):

| Metric | Score | Clinical Significance |
|---|---|---|
| **Accuracy** | **90.38%** | Overall classification correctness across test scans |
| **Precision** | **91.25%** | Low false-positive rate among predicted pneumonia cases |
| **Recall (Sensitivity)** | **93.59%** | High detection rate minimizing missed pneumonia cases |
| **F1 Score** | **92.41%** | Harmonic balance between precision and recall |
| **Specificity** | **85.04%** | True-negative rate for normal chest radiographs |
| **ROC-AUC** | **95.95%** | Strong class separability across confidence thresholds |

---

## 11. Legal Disclaimer

> **AI-assisted clinical decision support. Final diagnosis should always be made by a qualified physician.**
> PneumoVision AI is designed as a supplementary diagnostic tool and does not replace professional medical judgment or radiological evaluation.
