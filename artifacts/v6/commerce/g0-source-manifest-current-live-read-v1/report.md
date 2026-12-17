# Current Olist source-manifest status · read-only runtime check

**Result:** `NO_CURRENT_MANIFEST` — the live Admin source-review endpoint is reachable, but the Olist registry contains no current candidate.

- Environment: isolated Compose project `olist-mvp-ui-acceptance-20261217`, gateway `http://127.0.0.1:8099`.
- Method: authenticated Admin GET `/api/admin/source-manifests/current`; response was HTTP 200 with `available=false`, `candidate=null`, and message `Chưa có registry nguồn Olist.`
- The check read only the current manifest status. It did not read raw Olist rows, create or approve a manifest, or modify either Commerce or Olist data.

This confirms that the Research source gate is blocked by a missing registry pointer/candidate in the configured source-approval database. The local CSVs are not themselves an approved manifest. Creating a candidate requires the data owner/operator to identify and authorize the exact snapshot; the controlled ingest path may replace raw Olist collections. Research remains fail-closed until a candidate is valid and explicitly reviewed by Admin.
