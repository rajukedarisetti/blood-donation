# LifeLink — AI Blood Donation Finder

**LifeLink** is a full-stack, AI-assisted blood donation and emergency dispatch platform that connects patients and hospitals with compatible nearby blood donors in real time. It combines geospatial matching, machine learning models (with pure-Python heuristic fallbacks), role-based dashboards, and interactive mapping to accelerate critical blood connectivity.

---

## Key Features

### Role-Based Portals & Workflows
- **Donors (`donor.html`)**:
  - Toggle real-time availability (`Available` / `Busy`) and manage profile & coordinates.
  - Track 90-day whole-blood donation cooldown eligibility and AI Donor Score.
  - Accept nearby emergency blood requests or log voluntary donations.
  - Earn gamification badges (`newbie`, `lifesaver`, `champion`) and generate/print verified donation certificates (`LL-CERT-*` / `LL-VOL-*`).
- **Patients & Hospitals (`patient.html`)**:
  - Raise emergency blood requests with clinical severity indicators (hemoglobin level, active bleeding, trauma/accident, scheduled surgery, patient age).
  - Automatic **AI Priority Classification** (`Critical`, `Urgent`, `Normal`) and automated emergency alerts broadcast to compatible available donors within a **15 km** radius.
  - View AI-ranked compatible donor matches and discover nearby hospitals & blood banks on an interactive **Leaflet.js** map powered by the **OpenStreetMap Overpass API** + internal directory.
- **Administrators (`admin.html`)**:
  - Monitor platform metrics, active/critical requests, and user/request grids.
  - Visualize blood supply vs. demand and 8-blood-group **AI Demand Forecasts** with **Chart.js**.
  - Review spam/fraud detection alerts (flagging accounts submitting more than 2 requests within a short window) and record completed donations.

### AI & Machine Learning Engine (`backend/ai_models.py`)
1. **Smart Donor Recommendation Scoring (`calculate_donor_recommendation_score`)**: Ranks compatible donors on a `0–100` scale using weighted factors:
   - Blood compatibility (`40%`) — ABO/Rh compatibility matrix (`100` exact, `70` compatible)
   - Geodetic proximity (`30%`) — Haversine distance with exponential decay
   - Donation cooldown (`10%`) — 90-day post-donation safety window check
   - Historic response speed (`20%`) — exponential decay over average response seconds
2. **Donor Availability Predictor (`donor_availability_model.pkl`)**: `LogisticRegression` + `StandardScaler` predicting the probability of a donor accepting a request based on distance, hour of day, day of week, response speed, availability toggle, and historic response rate.
3. **Blood Demand Forecaster (`blood_demand_model.pkl`)**: `Ridge` regression + `ColumnTransformer` (`OneHotEncoder` + `StandardScaler`) forecasting unit demand across all 8 blood groups (`A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`) from rolling historical averages, seasonality, epidemic alerts, and hospital occupancy.
4. **Emergency Priority Classifier (`emergency_priority_model.pkl`)**: `DecisionTreeClassifier` + `StandardScaler` classifying requests into `Normal`, `Urgent`, or `Critical`.
5. **Deterministic Heuristic Fallback Mode**: If `numpy`, `pandas`, or `scikit-learn` (or `.pkl` files) are absent in lightweight serverless deployments, `ai_models.py` automatically falls back to equivalent pure-Python deterministic heuristics without downtime.

### Additional Platform Capabilities
- **JWT Authentication & Password Reset**: Stateless HS256 JWT tokens (`24h` expiration), `werkzeug.security` password hashing, and 6-digit OTP password reset flow (`/api/auth/forgot-password`, `/api/auth/reset-password`).
- **Interactive AI Chatbot & Voice Search**: Built-in assistant (`/api/chatbot`, `/api/chat`) answering questions on eligibility, 90-day cooldowns, blood compatibility, and nearby facilities, paired with browser Web Speech API voice input.
- **Dark / Light Theme Toggle**: Persistent `localStorage` theme switching across all pages.

---

## Tech Stack

- **Backend**: Python, Flask `3.0.3`, Flask-Cors `4.0.1`, PyJWT `2.8.0`, Werkzeug `3.0.3`, Jinja2 `3.1.4`
- **Database**: SQLite (local development) / PostgreSQL via `psycopg2-binary` (Supabase / Vercel production)
- **ML / Data Science** *(optional at runtime; required for training)*: `numpy`, `pandas`, `scikit-learn`
- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Bootstrap 5, FontAwesome 6, Leaflet.js, Chart.js
- **Deployment**: Vercel Serverless Python (`@vercel/python` + `@vercel/static`)

---

## Project Structure

```text
blood/
├── api/
│   └── index.py                     # Vercel serverless WSGI entry point
├── backend/
│   ├── app.py                       # Flask REST API server & static page routes
│   ├── database.py                  # Unified SQLite / PostgreSQL connection & seeding
│   ├── schema.sql                   # Relational database schema (9 tables)
│   ├── ai_models.py                 # ML inference engine & heuristic fallbacks
│   ├── train_models.py              # Script to train & export .pkl ML models
│   ├── verify.py                    # Unittest verification suite
│   ├── requirements.txt             # Minimal Flask runtime dependencies
│   ├── donor_availability_model.pkl # Pre-trained Logistic Regression model
│   ├── blood_demand_model.pkl       # Pre-trained Ridge Regression model
│   └── emergency_priority_model.pkl # Pre-trained Decision Tree model
├── frontend/
│   ├── index.html                   # Landing page & live stats / quick search
│   ├── login.html                   # Role-based login & OTP password reset
│   ├── register.html                # Donor / Patient / Admin registration
│   ├── donor.html                   # Donor dashboard, badges & certificates
│   ├── patient.html                 # Patient dashboard, requests, matches & map
│   ├── admin.html                   # Admin analytics, forecasts & fraud alerts
│   ├── about.html                   # About & contact page
│   ├── assets/                      # CSS, core JS engine (app.js), images & icons
│   ├── static/css/                  # Additional stylesheet assets
│   └── templates/                   # Legacy/template HTML views
├── requirements.txt                 # Root deployment dependencies (includes psycopg2-binary)
└── vercel.json                      # Vercel builds, routes, rewrites & CORS headers
```

---

## Database Schema

Defined in `backend/schema.sql` (and `PG_SCHEMA` in `backend/database.py` for PostgreSQL):
- `users` — Authentication credentials and role (`donor`, `patient`, `admin`)
- `donors` — Donor profiles, blood group, coordinates, cooldown tracking, AI score, and badges
- `patients` — Patient profiles, medical condition, hospital, and coordinates
- `blood_requests` — Emergency requests, units needed, priority, status, and timestamps
- `donation_history` — Completed/voluntary donations with unique `certificate_code`
- `notifications` — In-app alerts (`emergency`, `success`, `info`, `badge`)
- `ai_predictions_log` — Audit log of AI priority prediction inputs and outputs
- `hospitals_and_banks` — Seeded directory of hospitals and blood banks
- `password_resets` — Short-lived 6-digit OTP verification records

---

## Getting Started (Local Development)

### 1. Clone & Create a Virtual Environment
```bash
git clone <repository-url>
cd blood
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell)**:
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **macOS / Linux**:
  ```bash
  source .venv/bin/activate
  ```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

*(Optional)* If you want to run scikit-learn `.pkl` inference locally instead of heuristic mode or retrain the ML models, also install:
```bash
pip install numpy pandas scikit-learn
```

### 3. Train ML Models *(Optional)*
Pre-trained `.pkl` files are already in `backend/`. To regenerate them from synthetic data:
```bash
python backend/train_models.py
```

### 4. Initialize Database & Run Server
Run the Flask server directly (it automatically creates and seeds `backend/lifelink.db` if SQLite is missing and no Postgres URL is set):
```bash
python backend/app.py
```
The server starts on `http://localhost:5000` (serving both the `/api/*` endpoints and the `frontend/` pages).

---

## Demo Seed Accounts

When initialized on an empty database, `backend/database.py` seeds sample accounts for testing:

| Role | Email | Password | Notes |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin@lifelink.com` | `admin123` | Full analytics & donation completion access |
| **Donor** | `john.doe@gmail.com` | `password123` | `A+`, 5 donations, badges unlocked |
| **Donor** | `jane.smith@yahoo.com` | `password123` | `O-` (Universal Donor), 8 donations |
| **Donor** | `alice.johnson@outlook.com` | `password123` | `B+`, available |
| **Patient** | `sarah.connor@gmail.com` | `password123` | City General Hospital |
| **Patient** | `bruce.wayne@waynecorp.com` | `password123` | St. Marys Hospital |
| **Patient** | `clark.kent@dailyplanet.com` | `password123` | Metro Health Center |

---

## Running Tests

Execute the backend verification suite (`backend/verify.py`) to validate environment mode, database seeding, JWT auth, AI emergency priority classification, and donor matching:

```bash
python backend/verify.py
```

---

## API Overview

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/status` | Public | Health check, DB mode, and AI model status |
| `GET` | `/api/setup-db` | Public | Create tables and seed initial data |
| `GET` | `/api/public/stats` | Public | Public donor, hospital, request, and lives-saved counts |
| `POST` | `/api/auth/register` | Public | Register a `donor`, `patient`, or `admin` account |
| `POST` | `/api/auth/login` | Public | Authenticate and receive a 24h JWT token |
| `POST` | `/api/auth/forgot-password` | Public | Request a 6-digit password reset OTP |
| `POST` | `/api/auth/reset-password` | Public | Verify OTP and update password |
| `GET` / `PUT` | `/api/user/profile` | JWT | Fetch or update logged-in user profile |
| `POST` | `/api/donors/toggle-availability` | JWT (Donor) | Toggle donor `Available` / `Busy` status |
| `POST` | `/api/donors/search` | JWT | Search & AI-rank compatible donors by coordinates |
| `GET` | `/api/donors/available` | JWT | List available donors with recent voluntary donations |
| `GET` | `/api/donors/dashboard` | JWT (Donor) | Donor score, cooldown eligibility, badges, and history |
| `POST` | `/api/donor/voluntary-donate` | JWT (Donor) | Log a voluntary donation and alert matching patients |
| `GET` | `/api/donor/history` | JWT (Donor) | Retrieve donor donation records |
| `GET` | `/api/donor/certificate/<code>` | Public | Verify and fetch certificate metadata |
| `GET` / `POST` | `/api/requests` | Public (`GET`) / JWT (`POST`) | List requests or create AI-prioritized emergency request |
| `GET` | `/api/requests/my-requests` | JWT (Patient) | List requests created by current patient |
| `GET` | `/api/requests/<id>/matches` | JWT | Get AI-ranked compatible donors for a specific request |
| `POST` | `/api/requests/<id>/donate` | JWT (Donor) | Fulfill a request, issue certificate, and update score |
| `GET` | `/api/hospitals` | Public | Query nearby hospitals/blood banks (OSM Overpass + DB) |
| `GET` | `/api/notifications` | JWT | Fetch latest 20 notifications for current user |
| `POST` | `/api/notifications/read` | JWT | Mark all notifications as read |
| `GET` | `/api/admin/analytics` | JWT (Admin) | Platform statistics, AI demand forecasts, fraud alerts, grids |
| `GET` | `/api/admin/dashboard` | JWT (Admin) | Summary stats, demand forecast, fraud alerts, active list |
| `POST` | `/api/donations/complete` | JWT (Admin) | Record completed donation and unlock donor badges |
| `POST` | `/api/chatbot` / `/api/chat` | Public | Query LifeLink AI assistant with quick tips |

---

## Deployment (Vercel + Supabase PostgreSQL)

The repository is pre-configured for **Vercel** via `vercel.json` and `api/index.py`:

1. **Database Environment Variables**: Configure one of the following in your Vercel project settings (checked in priority order by `backend/database.py`):
   - `POSTGRES_URL` *(recommended — Vercel/Supabase IPv4 transaction pooler)*
   - `POSTGRES_PRISMA_URL`
   - `DATABASE_URL`
   *(If unset, Vercel falls back to an ephemeral `/tmp/lifelink.db` SQLite file.)*
2. **Deploy**:
   ```bash
   vercel --prod
   ```
3. **First-Time Database Initialization**: `api/index.py` attempts `init_db()` on cold start; you can also invoke `GET /api/setup-db` once after deployment to ensure tables are created and seeded.

> **Security Note**: Before deploying to a live production environment, update `app.config['SECRET_KEY']` in `backend/app.py` to load from an environment variable rather than the default development value, and remove or restrict `otp_mock` in `/api/auth/forgot-password`.
