# T42 smoke evidence · source contract audit

**Status:** `PASS_SOURCE_AUDIT`

- Contracts passed: 13/13
- Contracts failed: 0
- T42 runtime acceptance: `NOT_VERIFIED`

The source audit checks the dedicated one-unit fixture contract, seed output identifiers, required request correlation capture, event/audit reconciliation for the final order, structured report fields, atomic report writing on success or failure, clean-commit preflight, ignored default report output, and README instructions. Python AST parsing is applied to the harness and catalog seed source; no module is imported or executed.

The README command now passes `smoke_sku` and `smoke_product_id` emitted by the isolated Compose seed. The harness consumes that one unit and changes payment, order, inventory, fulfillment, and review state, so runtime acceptance still requires a dedicated isolated stack and a reconciled run report.

The harness records the HEAD commit and refuses to send a request when Git status is dirty or unverifiable. Its default report directory is ignored by Git so a completed run does not block the next clean-tree preflight.

This is source-level evidence only. No test harness, service, Docker stack, MongoDB, or browser was run; T42 remains `NOT_VERIFIED`.

See [machine-readable checks](t42_harness_contract_audit.json).
