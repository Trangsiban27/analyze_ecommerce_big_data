# T30 · Catalog, stock, price, and cart audit

**Result:** `PARTIAL_V6` — implementation guards and boundary smoke scenarios are present; runtime acceptance was not run.

The source review passed 5/5 checks. Product detail returns 404 when the product has no visible listing. Public availability is calculated as `max(on_hand - reserved, 0)`, with absent stock treated as zero. Cart quantities must be integers from 1 through 99; the endpoint resolves the SKU through the catalog service and rejects unknown offers or quantities above availability. Checkout quotes recheck stock and snapshot server-side `price_minor`/`price_version` in BRL.

The checkout smoke script now covers a valid one-unit SKU and positive price, missing product, zero and negative quantities, a syntactically valid but unknown SKU, and a request exceeding available stock. It also asserts the cart returns the SKU, current availability, and positive server-provided price. These cases were not executed. The local gateway health probe returned `NOT_AVAILABLE`; fixture size is 0.

T30 remains `NOT_VERIFIED` at runtime until the smoke script passes against a seeded Commerce stack. Source presence alone is not a runtime PASS.

See [machine-readable audit](t30_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
