# SilentHours — Hackathon Presentation & Demo Script (Under 3 Minutes)

**Target length:** **2 minutes 45 seconds**  
**Tagline:** *Find Calm. Avoid Noise. Feel Safe.*  
**Note:** Present honestly as a local end-to-end demo: the browser calls a Python local API that invokes the same tested Lambda handlers with an in-memory store. AWS is not connected. DynamoDB cloud deployment was blocked by the account's Free Plan subscription requirement; `template.yaml` is the prepared deploy path and is not validated because SAM CLI is unavailable.

## Start the Demo (PowerShell)

Open two PowerShell windows in the project folder. Run one command in each:

```powershell
cd C:\Users\gouri\OneDrive\Documents\SILENT_MAP\SilentHours
python backend/local_api_server.py
```

```powershell
cd C:\Users\gouri\OneDrive\Documents\SILENT_MAP\SilentHours
python -m http.server 8000
```

Then open `http://localhost:8000/index.html`. Keep both servers running; the API's in-memory reports are lost when its process stops.

---

## 0:00 – 0:25 | The Problem & Hook (25s)
- **Visual:** `SilentHours` home screen showing the header, map, and persona buttons.
- **Say:**
  > "During festivals, fireworks and loudspeakers aren't just loud—for pets, sensory-sensitive people, seniors, and students, they can be overwhelming. I built **SilentHours**: a privacy-first noise-relief and safe-space network where communities share temporary noise updates and calm spaces without ever recording audio."

## 0:25 – 0:55 | Map, Honest Demo Labels & Persona Filters (30s)
- **Visual:** Click one dashed `DEMO DATA` pin popup, then click **Pet-Safe**, **Sensory-Safe**, **Senior/Study**, and back to **All**. Point to the legend.
- **Say:**
  > "On the Leaflet map, green, orange, and red mark calm, moderate, and high-noise zones. Everything hardcoded is dashed and labeled **DEMO DATA** so it's never confused with real measurements. One tap filters for **Pet-Safe**, **Sensory-Safe**, or **Senior/Study** spots."

## 0:55 – 1:25 | Privacy-First Noise Meter + Demo Fallback (30s)
- **Visual:** Click **🎤 Noise Meter ഓൺ** (or **🧪 Demo Meter** if presenting without a mic), show the moving level bar and **`uncalibrated`** label, then click **Use Meter Reading**.
- **Say:**
  > "The Noise Meter uses the browser's Web Audio API locally. Raw audio is **never recorded or uploaded**—we only calculate a relative, uncalibrated estimate in memory. If a device blocks microphone access, a clearly labeled **Demo Meter** fallback lets you still test the workflow."

## 1:25 – 2:00 | Ephemeral Reports & Quiet Ally Safe Spaces (35s)
- **Visual:** Click on the map to pick coordinates, submit a report, show it appear in the **Active Reports** list with `60m` countdown and blue-ring `LOCAL API REPORT` marker. Reload the page and show it remains from the running local API. Quiet Ally remains a separate prototype feature.
- **Say:**
  > "Submitted reports go through our local API to the same Lambda handler used for AWS, and expire after 60 minutes. The in-memory store serves them again after a browser reload while the server is running. Quiet Ally is a separate prototype feature, always labeled **Unverified**."

## 2:00 – 2:25 | Demo Forecast & Security/Honesty (25s)
- **Visual:** Scroll briefly to the **Calm-Hour Forecast** 24-hour strip, then show `backend/test_lambdas.py` output (`11/11 OK`) or `docs/AWS_ARCHITECTURE.md` diagram.
- **Say:**
  > "The **Calm-Hour Forecast** uses an illustrative 24-hour timeline clearly labeled **DEMO FORECAST**. Report input is validated by the Lambda handler, and zero API keys exist in the frontend."

## 2:25 – 2:45 | Future AWS Architecture & Close (20s)
- **Visual:** Show the Mermaid diagram in `docs/AWS_ARCHITECTURE.md`.
- **Say:**
  > "AWS isn't connected in this local demo. The browser calls a Python local API that invokes the existing report and zones Lambda handlers, backed by an in-memory table. DynamoDB cloud deployment was blocked by the account's Free Plan subscription requirement; `template.yaml` shows the deployment path. **SilentHours**: Find Calm. Avoid Noise. Feel Safe. Thank you!"

---

## Quick Judge Q&A
- **"Is this connected to AWS right now?"** — No. The local API invokes the same Lambda handler code using an in-memory table. All 11 handler tests pass; DynamoDB cloud deployment was blocked by the account's Free Plan subscription requirement. `template.yaml` is the deploy path, not SAM-validated.
- **"Are those real decibel numbers?"** — No, browser mics aren't calibrated instruments. Every reading is labeled **estimated & uncalibrated**.
- **"How do you prevent eavesdropping?"** — Audio stays strictly inside browser memory via Web Audio API; nothing is recorded or transmitted.
- **"How do you prevent stale noise alerts?"** — The browser and `get_zones.py` filter out reports older than 60 minutes. DynamoDB TTL (`expires_at`) is configured for the future cloud deployment, not active in this local demo.
