# SilentHours — AWS Architecture & Step-by-Step Console Guide

This guide is written for a solo student builder setting up **SilentHours** on AWS for **WINTERHACKS 2026** using only the AWS Management Console (no Terraform/CDK/CLI required).

> **Honesty Note:** Creating the local files does **not** automatically deploy them to your AWS account. Follow Steps 1–7 below to deploy and verify live in your own AWS account.

---

## 1. Architecture Diagram

```mermaid
flowchart LR
  User["Browser (Mobile / Desktop)\nWeb Audio API (local only)"] -->|"Static HTML/JS"| S3["Amazon S3\nStatic Website Hosting\n(index.html, config.js)"]
  User -->|"HTTPS JSON (CORS)\nGET /zones\nPOST /report\nPOST /ally-toggle"| APIGW["Amazon API Gateway\nHTTP API"]

  APIGW --> LGet["Lambda: get_zones\n(Python 3.12)"]
  APIGW --> LRep["Lambda: post_report\n(Python 3.12)"]
  APIGW --> LAlly["Lambda: post_ally_toggle\n(Python 3.12)"]

  EB["Amazon EventBridge\nSchedule: rate(1 hour)"] --> LFore["Lambda: forecast_job\n(Python 3.12)"]

  LGet --> DDBR[("DynamoDB:\nSilentHoursReports\nTTL: expires_at")]
  LGet --> DDBA[("DynamoDB:\nSilentHoursAllies")]

  LRep --> DDBR
  LRep --> DDBA
  LRep --> DDBL[("DynamoDB:\nSilentHoursRateLimits\nTTL: expires_at")]
  LRep -.->|"ONLY if >= 85 AND\ninside active alert area"| SNS["Amazon SNS\nHigh-Noise Alerts"]

  LAlly --> DDBA
  LAlly --> DDBL

  LFore --> DDBR
  LFore --> DDBA
```

### Privacy & Security Highlights
- **No audio leaves the browser:** The Web Audio API reads RMS loudness locally in memory and discards audio frames immediately.
- **No AWS credentials in frontend:** `config.js` contains only the public API Gateway URL.
- **Double expiration enforcement:** Noise reports expire after 60 minutes via **both** DynamoDB TTL (`expires_at`) **and** application-level filtering in `get_zones.py` and `index.html`.
- **Rate limiting without raw IPs:** `post_report.py` and `post_ally_toggle.py` hash client IPs with `SHA-256` + `IP_HASH_SALT` into TTL-expiring buckets in `SilentHoursRateLimits`.
- **Scoped SNS alerts:** `post_report.py` checks Haversine distance against active Quiet Ally alert areas and **never publishes** unless the report falls inside at least one configured alert radius.
- **No fake verification:** Client-submitted noise levels are labeled `uncalibrated` and Quiet Allies are forced to `verified = False` on the backend.

---

## 2. Step-by-Step AWS Console Setup

Pick one AWS Region (recommended for India: **Asia Pacific (Mumbai) `ap-south-1`**) and create everything in that **same region**.

### Step 1: Create 3 DynamoDB Tables

Open **AWS Console → DynamoDB → Tables → Create table**.

Use **On-demand** capacity mode for all three tables (staying within low/free hackathon usage).

| Table Name | Partition Key | Type | TTL Attribute |
| --- | --- | --- | --- |
| `SilentHoursReports` | `report_id` | String | `expires_at` |
| `SilentHoursAllies` | `ally_id` | String | *(none)* |
| `SilentHoursRateLimits` | `client_key` | String | `expires_at` |

**How to enable TTL (for `SilentHoursReports` and `SilentHoursRateLimits`):**
1. Click the table name → **Additional settings** tab.
2. Under **Time to Live (TTL)** → click **Turn on**.
3. Enter `expires_at` as the TTL attribute name → click **Turn on TTL**.

---

### Step 2: Create Optional Amazon SNS Topic (High-Noise Alerts)

1. Open **AWS Console → Simple Notification Service (SNS) → Topics → Create topic**.
2. Type: **Standard**.
3. Name: `SilentHoursAlerts`.
4. Click **Create topic** and **copy the Topic ARN** (looks like `arn:aws:sns:ap-south-1:123456789012:SilentHoursAlerts`).
5. Click **Create subscription**:
   - Protocol: **Email**
   - Endpoint: your email address
   - Click **Create subscription**.
6. Open your email inbox and click **Confirm subscription**.

*(Remember: SNS only fires if an active Quiet Ally has `alerts_enabled = true`, a valid `alert_radius_km`, AND a submitted report has `estimated_noise >= 85` inside that radius.)*

---

### Step 3: Create the 4 Lambda Functions (Python 3.12)

Open **AWS Console → Lambda → Functions → Create function** for each function below:

- Choose **Author from scratch**
- Runtime: **Python 3.12**
- Architecture: **x86_64**

| Function Name | Local File to Paste into `lambda_function.py` | Timeout |
| --- | --- | --- |
| `silenthours-get-zones` | `backend/get_zones.py` | 10 sec |
| `silenthours-post-report` | `backend/post_report.py` | 10 sec |
| `silenthours-post-ally-toggle` | `backend/post_ally_toggle.py` | 10 sec |
| `silenthours-forecast-job` | `backend/forecast_job.py` | 30 sec |

For **each** function:
1. Open the **Code** tab → double-click `lambda_function.py` → replace all contents with the exact code from the matching file in `SilentHours/backend/`.
2. Click **Deploy**.
3. Open **Configuration → General configuration → Edit** → set the timeout shown above → **Save**.
4. Open **Configuration → Environment variables → Edit** and add the variables below:

#### Environment Variables

| Function | Key | Value |
| --- | --- | --- |
| `silenthours-get-zones` | `REPORTS_TABLE` | `SilentHoursReports` |
| | `ALLIES_TABLE` | `SilentHoursAllies` |
| | `ALLOWED_ORIGIN` | `*` *(later replace with your S3 website URL)* |
| | `REPORT_TTL_MINUTES` | `60` |
| `silenthours-post-report` | `REPORTS_TABLE` | `SilentHoursReports` |
| | `ALLIES_TABLE` | `SilentHoursAllies` |
| | `RATE_LIMIT_TABLE` | `SilentHoursRateLimits` |
| | `ALLOWED_ORIGIN` | `*` *(later replace with your S3 website URL)* |
| | `REPORT_TTL_MINUTES` | `60` |
| | `HIGH_NOISE_THRESHOLD` | `85` |
| | `RATE_LIMIT_MAX_REQUESTS` | `10` |
| | `RATE_LIMIT_WINDOW_SECONDS` | `300` |
| | `SNS_TOPIC_ARN` | *(paste Topic ARN from Step 2, or leave blank)* |
| | `IP_HASH_SALT` | *(any random secret string)* |
| `silenthours-post-ally-toggle` | `ALLIES_TABLE` | `SilentHoursAllies` |
| | `RATE_LIMIT_TABLE` | `SilentHoursRateLimits` |
| | `ALLOWED_ORIGIN` | `*` *(later replace with your S3 website URL)* |
| | `RATE_LIMIT_MAX_REQUESTS` | `10` |
| | `RATE_LIMIT_WINDOW_SECONDS` | `300` |
| | `IP_HASH_SALT` | *(same random secret string)* |
| `silenthours-forecast-job` | `REPORTS_TABLE` | `SilentHoursReports` |
| | `ALLIES_TABLE` | `SilentHoursAllies` |
| | `REPORT_TTL_MINUTES` | `60` |
| | `FORECAST_CITY` | `Thiruvananthapuram` |

5. **Attach Least-Privilege IAM Permissions** to each Lambda's Execution Role:
   - Go to **Configuration → Permissions** → click the **Role name**.
   - Click **Add permissions → Create inline policy → JSON** and paste:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dynamodb:Scan",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:YOUR_REGION:YOUR_ACCOUNT_ID:table/SilentHoursReports",
        "arn:aws:dynamodb:YOUR_REGION:YOUR_ACCOUNT_ID:table/SilentHoursAllies",
        "arn:aws:dynamodb:YOUR_REGION:YOUR_ACCOUNT_ID:table/SilentHoursRateLimits"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "sns:Publish",
      "Resource": "arn:aws:sns:YOUR_REGION:YOUR_ACCOUNT_ID:SilentHoursAlerts"
    }
  ]
}
```
*(Replace `YOUR_REGION` and `YOUR_ACCOUNT_ID`. Omit the `sns:Publish` block for functions other than `silenthours-post-report` if you want even stricter least privilege.)*

---

### Step 4: Connect Amazon EventBridge (Scheduled Forecast)

1. Open **AWS Console → Amazon EventBridge → Rules → Create rule** (or **EventBridge Scheduler → Schedules → Create schedule**).
2. Name: `silenthours-hourly-forecast`.
3. Schedule pattern: **Rate-based schedule** → `1 hour` (or `15 minutes` during hackathon demo).
4. Target: **AWS Lambda** → select `silenthours-forecast-job`.
5. Click **Create**.
6. *(Optional)* Run a quick test inside `silenthours-forecast-job` → **Test** tab with `{}` to generate your first `SYSTEM_FORECAST` item immediately!

---

### Step 5: Create API Gateway HTTP API & Connect Lambdas

1. Open **AWS Console → API Gateway → Create API**.
2. Choose **HTTP API** → click **Build**.
3. API name: `silenthours-api`.
4. Click **Add integration** → **Lambda** and add the 3 API functions (or add them under **Routes** right after creation).
5. In the left menu → **Routes → Create**:
   - `GET /zones` → attach integration `silenthours-get-zones`
   - `POST /report` → attach integration `silenthours-post-report`
   - `POST /ally-toggle` → attach integration `silenthours-post-ally-toggle`
6. In the left menu → **CORS → Configure**:
   - `Access-Control-Allow-Origin`: `*` *(or your S3 website URL after Step 6)*
   - `Access-Control-Allow-Headers`: `Content-Type`
   - `Access-Control-Allow-Methods`: `GET`, `POST`, `OPTIONS`
   - Click **Save**.
7. In the left menu → **Stages** → verify `$default` stage has **Auto-deploy** enabled.
8. Copy the **Invoke URL** (for example: `https://abc123def4.execute-api.ap-south-1.amazonaws.com`).

---

### Step 6: Connect Frontend & Host on Amazon S3

1. Open `SilentHours/config.js` on your computer and paste your API Gateway Invoke URL (no trailing slash):
   ```js
   window.SILENTHOURS_CONFIG = {
     API_BASE_URL: "https://abc123def4.execute-api.ap-south-1.amazonaws.com",
     REFRESH_INTERVAL_SECONDS: 60,
     REPORT_TTL_MINUTES: 60,
     DEFAULT_CENTER: [8.5241, 76.9366],
     DEFAULT_ZOOM: 14,
   };
   ```
2. Open **AWS Console → S3 → Create bucket**:
   - Bucket name: globally unique, e.g., `silenthours-winterhacks-2026-<yourname>`
   - Region: same region
   - Uncheck **Block all public access** and tick the acknowledgment (required for public static website hosting).
3. Upload **only** `index.html` and `config.js` to the bucket root.
4. Go to **Properties → Static website hosting → Edit → Enable**:
   - Hosting type: **Host a static website**
   - Index document: `index.html`
   - Click **Save changes**.
5. Go to **Permissions → Bucket policy → Edit** and paste (replace `YOUR-BUCKET-NAME`):
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Sid": "PublicReadGetObject",
         "Effect": "Allow",
         "Principal": "*",
         "Action": "s3:GetObject",
         "Resource": "arn:aws:s3:::YOUR-BUCKET-NAME/*"
       }
     ]
   }
   ```
6. **Important browser note for Microphone:** Plain `http://` S3 website endpoints block `getUserMedia()` (microphone) in Chrome/Edge!
   - Test locally on `http://localhost` (Live Server) for the microphone meter, **OR** put **Amazon CloudFront** in front of S3 to get `https://` for free-tier HTTPS mic access.
7. *(Recommended hardening)* Once you have your S3/CloudFront URL, update `ALLOWED_ORIGIN` in API Gateway CORS and the 3 Lambda environment variables to match that exact origin.

---

### Step 7: Test Every Live Endpoint

Replace `API_URL` with your API Gateway Invoke URL:

```bash
# 1. GET /zones
curl -i "$API_URL/zones"

# 2. POST /report (normal)
curl -i -X POST "$API_URL/report" \
  -H "Content-Type: application/json" \
  -d '{"lat":8.5241,"lng":76.9366,"estimated_noise":72,"note":"Speaker test","personas":["pet_safe"]}'

# 3. POST /report (validation check -> expect 400)
curl -i -X POST "$API_URL/report" \
  -H "Content-Type: application/json" \
  -d '{"lat":999,"lng":76.9366,"estimated_noise":72}'

# 4. POST /ally-toggle (register new Quiet Ally with alert area)
curl -i -X POST "$API_URL/ally-toggle" \
  -H "Content-Type: application/json" \
  -d '{"name":"Quiet Library Test","lat":8.5241,"lng":76.9366,"personas":["sensory_safe","senior"],"hours":"09:00-19:00","alerts_enabled":true,"alert_radius_km":1.0}'

# 5. POST /report (high noise inside alert area -> triggers SNS if email confirmed)
curl -i -X POST "$API_URL/report" \
  -H "Content-Type: application/json" \
  -d '{"lat":8.5245,"lng":76.9370,"estimated_noise":91,"note":"Loud fireworks"}'

# 6. POST /ally-toggle (hide existing ally using ally_id returned in step 4)
curl -i -X POST "$API_URL/ally-toggle" \
  -H "Content-Type: application/json" \
  -d '{"ally_id":"PASTE_ALLY_ID_HERE","is_active":false}'
```

---

## 3. Troubleshooting Checklist

| Symptom | Most Likely Cause | Fix |
| --- | --- | --- |
| Browser shows `CORS error` | API Gateway CORS not configured or Lambda returned error before headers | Check API Gateway **CORS** config and CloudWatch Logs for the Lambda |
| `500 Database error` | Table name mismatch or missing IAM role permission | Verify `REPORTS_TABLE`, `ALLIES_TABLE`, `RATE_LIMIT_TABLE` and inline policy ARNs |
| `Mic access കിട്ടിയില്ല` | Page opened over plain `http://` S3 URL or mic blocked | Use `http://localhost` (Live Server) or HTTPS via CloudFront |
| `429 Rate limit exceeded` | More than `RATE_LIMIT_MAX_REQUESTS` in 5 minutes | Wait 5 minutes or raise `RATE_LIMIT_MAX_REQUESTS` for testing |
| SNS email never arrives | Subscription not confirmed, report `< 85`, or report outside `alert_radius_km` | Confirm SNS email subscription and register an active Quiet Ally with `alerts_enabled: true` covering that coordinate |

