# SILENT_MAP
Silent Map Project
# 🌙 SilentHours

### Wherever You Need Calm, We're Here.

**SilentHours** is a privacy-first platform designed to help pets, senior citizens, and sensory-sensitive children find peaceful and safe spaces during noisy celebrations, especially Christmas and New Year fireworks.

By combining community-powered noise reports, interactive maps, and personalized comfort-zone filters, SilentHours makes peaceful surroundings easier to discover.

---

## 💡 The Problem

Celebrations bring happiness, but excessive noise from fireworks and loud gatherings can create serious discomfort for vulnerable individuals.

- 🐾 Pets experience fear and anxiety due to sudden loud noises.
- 🧠 Sensory-sensitive children can become overwhelmed by excessive sound.
- 👴 Senior citizens may struggle to find peaceful surroundings.

People often have no reliable way to identify quieter locations around them in real time.

## 💚 Our Solution

**SilentHours provides a community-powered quiet map that helps people discover peaceful areas through noise reports.**

Users can report noise conditions in their surroundings, explore nearby quiet zones, and identify locations that better suit their individual needs.

Our mission is simple:

**Make peaceful spaces easier to find and safer to access.**

---

## ✨ Key Features

### 🗺️ Interactive Quiet Map
- Displays community-submitted noise reports.
- Helps users identify quieter and noisier locations.
- Includes clearly labelled demonstration locations.

### 🐾 Persona-Based Comfort Filters

Personalized filtering options:

- Pet-Safe
- Sensory-Safe
- Senior-Study

### 🎤 Privacy-First Noise Detection
- Uses Web Audio API to estimate environmental sound levels.
- Audio processing happens entirely on the user's device.
- No audio recording, storage, or uploading.
- Measurements are estimated and uncalibrated.

### ⏳ Automatic Report Expiration
- Noise reports automatically expire after 60 minutes.
- Prevents outdated reports from misleading users.
- Maintains relevant information on the map.

### 🏠 Quiet Ally
- Allows cafes and libraries to register as peaceful locations.
- Helps users discover supportive community spaces.
- Encourages businesses to become part of a quieter community.

### 🔒 Privacy & Transparency
- Privacy-conscious sound detection.
- Clear API connection status.
- Honest reporting of successful and unsuccessful operations.
- No fake success messages when data cannot be saved.

---

## 🏗️ System Architecture

SilentHours follows a serverless AWS architecture.

```text
             USER
               |
               v
       Web Application
               |
               v
       API Gateway (HTTP)
               |
               v
        AWS Lambda
          (Python)
               |
               v
          DynamoDB
               |
               v
       Noise Report Data
```

### AWS Components

| Component | Purpose |
|---|---|
| Amazon API Gateway | Handles API requests |
| AWS Lambda | Processes backend operations |
| Amazon DynamoDB | Stores noise reports |
| Amazon S3 | Static website hosting |
| AWS SAM | Infrastructure deployment |

### Database Design
- Hour-based partitioning.
- Report ID as the sort key.
- Automatic expiration using DynamoDB TTL.
- Efficient hourly queries without full table scans.

---

## 🛠️ Technology Stack

| Category | Technologies |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Interactive Maps | Leaflet.js |
| Audio Processing | Web Audio API |
| Backend | Python |
| Cloud Platform | Amazon Web Services |
| API | Amazon API Gateway |
| Serverless Computing | AWS Lambda |
| Database | Amazon DynamoDB |
| Cloud Hosting | Amazon S3 |
| Infrastructure | AWS SAM |
| Version Control | Git & GitHub |

---

## 📂 Project Structure

```text
SILENT_MAP/
│
├── SilentHours/
│   ├── backend/
│   │   ├── forecast_job.py
│   │   ├── get_zones.py
│   │   ├── local_api_server.py
│   │   ├── post_ally_toggle.py
│   │   ├── post_report.py
│   │   └── test_lambdas.py
│   │
│   ├── docs/
│   │   ├── AWS_ARCHITECTURE.md
│   │   └── DEMO_SCRIPT.md
│   │
│   ├── index.html
│   ├── app.html
│   ├── config.js
│   ├── template.yaml
│   └── README.md
│
├── hero.jpeg
├── snow.html
├── snow.jpeg
├── silent.mpeg
└── .gitignore
```

---

## 🧪 Backend Testing

The backend includes automated tests to verify important application functionality.

The test suite covers:

- Input validation.
- Server-side timestamps.
- Automatic report expiration.
- Geographic bounding-box filtering.
- Source validation and anti-spoofing.
- Database query behaviour.

**Backend Verification: 11/11 Automated Tests Passed.**

---

## 🌍 Our Vision

We believe everyone deserves access to peaceful surroundings.

SilentHours aims to build a more thoughtful and inclusive community where technology helps people care for animals, children, senior citizens, and anyone who needs a quieter environment.

By bringing people and peaceful spaces together, we hope to make celebrations more considerate and accessible to everyone.

---

## ❤️ Made with Purpose

### SilentHours
**Because Peace Should Be Accessible to Everyone.**

*A small step towards a quieter, kinder, and more inclusive world.*
