# KIS read-only diagnostic (experimental)
This is a connectivity probe, not a production synchronization implementation.
It uses the live KIS endpoint and a candidate overseas execution-history API.
Current endpoint, parameters, account eligibility (particularly ministock/fractional shares)
and result schema must be verified against official documentation and a real account.
No orders are placed. No raw responses, tokens or account numbers are printed. CLI default emits aggregate diagnostics only. The password-protected web diagnostic opts into an allowlisted preview of up to ten candidate records, captured in-process and returned only to the authenticated POST response with no-store headers. Never share private previews.
Set KIS_APP_KEY, KIS_APP_SECRET, KIS_CANO (8 digits) and KIS_ACNT_PRDT_CD (2 digits) in a private environment.
Run python3 kis_probe.py. Existing MARKET SCAN credentials remain untouched.
Do not commit credentials or account data. Avoid frequent token issuance; follow KIS limits.
A successful API response is not evidence that ministock executions are included. v0.1.2 reports first-page count, recognized candidate fields, positive quantity count and a private preview if available. Compare with real ministock trades; continuation and field semantics remain unverified.
Compare actual known trades privately before implementing import, pagination and deduplication.
This diagnostic does not change the existing public Pages app.
