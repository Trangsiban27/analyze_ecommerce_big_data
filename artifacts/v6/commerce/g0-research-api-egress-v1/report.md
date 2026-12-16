# Research API outbound HTTP · source audit

**Status:** `PASS_SOURCE_AUDIT`

- Direct HTTPX client constructors: 2
- Source contracts passed: 8/8
- Source contracts failed: 0

The AST inventory found two direct HTTPX clients in `api/app`: the Analytics-to-Customer session bridge and the Spark History probe. Both set `trust_env=False`. Their destinations are configured service base URLs; the bridge appends a fixed internal session path and the History probe appends a fixed application-list path. The browser-facing History URL is sanitized separately.

This review does not enforce a host/network allowlist. Environment configuration remains operator-controlled, and runtime DNS, TLS, service networking, and actual destinations were not checked. No outbound request was made.

See [machine-readable checks](research_api_egress_audit.json).
