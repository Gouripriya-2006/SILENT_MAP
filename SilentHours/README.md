# SilentHours — Festive Noise-Relief & Safe-Space Network

> **Find Calm. Avoid Noise. Feel Safe.**  
> A privacy-first civic-tech prototype built for **WINTERHACKS 2026** that helps communities navigate festive noise without ever recording or uploading raw audio.

> **Demo Status:** The browser uses a local API that invokes the same tested Python Lambda handlers with an in-memory table. AWS is not connected. DynamoDB cloud deployment was blocked by the account's Free Plan subscription requirement; `template.yaml` is the prepared deployment path and has not been validated because SAM CLI is unavailable.

---

## Project Overview

During festivals, celebrations, and peak evenings, sudden fireworks and loudspeakers can overwhelm **pets**, **neurodivergent / sensory-sensitive individuals**, **seniors**, and **students**. **SilentHours** combines an interactive community map, a privacy-first browser noise meter, 60-minute auto-expiring noise reports, persona-tagged Quiet Ally spaces, and an illustrative Calm-Hour Forecast.

---

## Features (Working Local Prototype)

- **Interactive Map (Leaflet.js + OpenStreetMap):** Color-coded zones (`green < 60`, `orange 60–84`, `red 85+`), legend, helpful popups, click-to-pick coordinates, and GPS helper.
- **Persona Filters:** Filter map markers across **All**, **🐾 Pet-Safe**, **🧠 Sensory-Safe**, and **👴 Senior/Study**.
- **Privacy-First Noise Meter (Web Audio API):**
  - Processes microphone audio strictly in browser memory — **never recorded or uploaded**.
  - Explicitly labels every reading as **estimated and uncalibrated** (not certified dB SPL).
  - Includes visual loudness bar, permission error handling, and a **🧪 Demo Meter** fallback for devices without a microphone.
- **Noise Reporting (Local API + 60-Minute Auto-Expiry):**
  - Submit `lat`, `lng`, `estimated_noise` (`0–130`), optional short note (`<= 200` chars), and persona tags.
  - Full client-side validation with inline and banner feedback.
  - Saves through `post_report.lambda_handler` to the local in-memory table and reloads through `get_zones.lambda_handler`; reports expire after 60 minutes.
  - Recent Active Reports list with remaining-time countdown (`~58m left`), click-to-pan, and delete controls.
- **Quiet Ally Safe Spaces (`localStorage`):**
  - Register community calm spaces with persona tags, hours, optional details, and future alert-radius preference.
  - **Hide** and **Show** toggle persisted in `localStorage`, plus delete for local entries.
  - **Never automatically verified** — every listing explicitly shows an **`Unverified`** badge.
- **Calm-Hour Forecast (Demo Data):**
  - Clean 24-hour visual timeline + calm window chips.
  - Clearly labeled **`DEMO FORECAST`** — illustrative guidance only, **not** based on real-world measurements.
- **Demo vs Local API Separation:**
  - Demo spots use dashed rings and **`DEMO DATA`** badges (and can be toggled off).
  - Local API reports use a blue outer ring and **`LOCAL API REPORT`** badges.
- **Responsive Festive UI:** Works smoothly on desktop and mobile with warm festive header accents, accessible `aria-pressed`/`role="status"` attributes, and a **Reset Local Data** button.

---

## Technology Stack

**Local Demo (Active Now):**
- HTML5, CSS3 (responsive CSS Grid/Flexbox), Vanilla JavaScript (ES2021+)
- [Leaflet.js 1.9.4](https://leafletjs.com/) + OpenStreetMap tiles
- Browser **Web Audio API** (local RMS estimate only)
- Python standard-library local API on `127.0.0.1:3000` (in-memory persistence while the server runs)

**Backend & Future AWS Stack (Not Connected Yet):**
- Python 3.12 Lambda handlers (`backend/*.py`) + stdlib `unittest` (`backend/test_lambdas.py`)
- `backend/local_api_server.py` invokes the same `post_report` and `get_zones` handlers locally with the test suite's in-memory table pattern.
- Planned AWS services: **Amazon S3**, **API Gateway HTTP API**, **AWS Lambda**, **DynamoDB** (with TTL), **Amazon SNS** (area-checked alerts), and **Amazon EventBridge** (scheduled forecast)

---

## Project Structure

```text
SilentHours/
├── index.html                  # Complete responsive frontend (local prototype + future API client)
├── config.js                   # Local API URL; zero AWS keys
├── template.yaml               # Prepared SAM deploy path (not SAM-validated)
├── backend/
│   ├── get_zones.py            # AWS Lambda and local API handler: GET /zones
│   ├── post_report.py          # AWS Lambda and local API handler: POST /report
│   ├── local_api_server.py     # Python stdlib API using in-memory tables
│   ├── post_ally_toggle.py     # Future AWS Lambda: POST /ally-toggle
│   ├── forecast_job.py         # Future AWS Lambda: EventBridge hourly forecast job
│   └── test_lambdas.py         # Local Python stdlib unit tests (mocked DynamoDB/SNS)
├── docs/
│   ├── AWS_ARCHITECTURE.md     # Future AWS architecture diagram & Console deployment guide
│   └── DEMO_SCRIPT.md          # Under-3-minute hackathon pitch & demo script
└── README.md
```

---

## Installation Instructions

No build tools, `npm install`, or AWS credentials are required!

- **Required:** A modern browser (Chrome, Edge, Firefox) and internet access to load Leaflet CDN and OpenStreetMap tiles.
- **Required for the end-to-end demo:** Python 3.12 (already available in this environment) for the local API, static frontend server, and handler tests. No packages need to be installed.

---

## How to Run Locally on Windows

### Start the Local Demo

Open two PowerShell windows. In the first, start the API:

```powershell
cd C:\Users\gouri\OneDrive\Documents\SILENT_MAP\SilentHours
python backend/local_api_server.py
```

In the second, start the frontend:

```powershell
cd C:\Users\gouri\OneDrive\Documents\SILENT_MAP\SilentHours
python -m http.server 8000
```

Visit `http://localhost:8000/index.html`. Reports are held in the API's in-memory table and can be reloaded from the server while that process is running. Stop either server with `Ctrl+C`.

### Running Backend Unit Tests (No AWS Required)

```powershell
cd C:\Users\gouri\OneDrive\Documents\SILENT_MAP\SilentHours
python backend/test_lambdas.py
```

---

## Demo Data Explanation

To keep the prototype transparent and honest:

| Data Type | Visual Style | Storage | Real-World Measurement? |
| --- | --- | --- | --- |
| **Demo Noise Zones (4 spots)** | Dashed circle + `DEMO DATA` badge | Hardcoded in `index.html` | **No** — illustrative placeholders |
| **Calm-Hour Forecast** | 24-hour colored strip + `DEMO FORECAST` badge | Hardcoded illustrative pattern | **No** — general festive guidance only |
| **Demo Meter Mode** | Amber pill + `simulated, uncalibrated` | In browser memory | **No** — synthetic pattern for testing without mic |
| **Submitted Noise Reports** | Solid circle + blue ring + `LOCAL API REPORT` | In-memory API table (available while server runs; 60-minute expiry) | **No** — uncalibrated community estimate |
| **Quiet Ally Locations** | Indigo house pin + `UNVERIFIED` badge | Browser `localStorage` | **No** — unverified community listing |

---

## Security & Privacy

- All user-generated text is HTML-escaped via `escapeHtml()` before rendering in popups or lists.
- Strict input validation on both frontend forms and Python backend handlers (rejects booleans, `NaN`/`Infinity`, invalid coordinate/noise ranges, malformed base64 bodies, and non-string text fields).
- Zero AWS keys, secrets, or tokens in frontend code (`config.js` accepts only a public API Gateway URL later).
- Zero raw audio recording or uploading — Web Audio API math runs strictly inside the browser.
- Future backend rate-limiting stores salted SHA-256 IP hashes (never raw IPs) with DynamoDB TTL cleanup.

---

## Future AWS Architecture

When ready to move beyond the local prototype to a live serverless backend, see **[docs/AWS_ARCHITECTURE.md](docs/AWS_ARCHITECTURE.md)** for the full Mermaid diagram and step-by-step AWS Console guide covering:

- **Amazon S3** (static website hosting; add CloudFront for HTTPS mic access)
- **Amazon API Gateway (HTTP API)** (`GET /zones`, `POST /report`, `POST /ally-toggle`, CORS)
- **AWS Lambda (Python 3.12)** (using the prepared files in `backend/`)
- **Amazon DynamoDB** (`SilentHoursReports`, `SilentHoursAllies`, `SilentHoursRateLimits` with TTL on `expires_at`)
- **Amazon SNS** (optional high-noise alerts only inside configured alert areas)
- **Amazon EventBridge** (hourly scheduled `forecast_job.py`)

---

## Current Status & Honest Limitations

- ✅ Local API calls the same AWS Lambda handlers with an in-memory table; all 11 standard-library handler tests pass.
- ✅ Reports are server-backed during the local session and expire after 60 minutes; browser reloads fetch them from the API.
- ⏳ AWS resources are **not** deployed or connected; DynamoDB cloud deployment was blocked by the account's Free Plan subscription requirement.
- ⏳ The in-memory store is lost when the API process stops. `template.yaml` is the deploy path but has not been validated because SAM CLI is unavailable.
- ⏳ Browser microphones are **uncalibrated** — readings cannot be treated as certified dB SPL.
