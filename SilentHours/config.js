/**
 * SilentHours Frontend Configuration
 *
 * SECURITY: NEVER put AWS access keys, secret keys, or tokens in this file.
 * Only paste your public Amazon API Gateway HTTP API Invoke URL below.
 *
 * Example:
 *   API_BASE_URL: "https://abc123def4.execute-api.ap-south-1.amazonaws.com"
 *
 * Local demo API: http://127.0.0.1:3000 (Lambda handlers + in-memory store).
 */
window.SILENTHOURS_CONFIG = {
  API_BASE_URL: "http://127.0.0.1:3000",
  REFRESH_INTERVAL_SECONDS: 60,
  REPORT_TTL_MINUTES: 60,
  DEFAULT_CENTER: [8.5241, 76.9366],
  DEFAULT_ZOOM: 14,
};

