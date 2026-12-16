# E19 Olist source-calendar compatibility · static audit

**Status:** `BLOCKED_SOURCE_COMPATIBILITY`

## Finding

Commerce v3 cohort and serving months are internally aligned to America/Sao_Paulo, but the G0/G1 Olist reference purchase_month preserves a naive source calendar whose timezone is explicitly unverified. Matching feature names do not establish matching calendar semantics. The reference builder also does not currently require verified timezone metadata.

The user's approved `America/Sao_Paulo` choice remains the Commerce cohort rule. It does not prove that the Olist timestamps used to train the reference model were recorded in that timezone. G0 currently derives `purchase_month` from the source-naive calendar; G1/E1 record `preserve_source_calendar_naive` and `source_timezone_verified=false`.

The reference builder validates source lineage and the feature list, but it does not require a verified timezone policy. A future source approval alone would therefore not resolve this calendar-compatibility gap.

## Checks

- `CONFIRMED` — Olist training derives purchase_month from the source calendar without timezone conversion
- `CONFIRMED` — Current G0/G1/E1 evidence marks the source timezone unverified
- `CONFIRMED` — Commerce batch and online scoring derive months in America/Sao_Paulo
- `CONFIRMED` — Reference builder does not gate on verified source timezone

## Recommendation

Keep the approved Commerce cohort timezone. Before approving or publishing E19 comparison against G0, establish the Olist timestamp calendar from authoritative source provenance. If it differs, regenerate source-derived G0 features and affected research artifacts under a separately approved protocol; do not rewrite historical artifacts in place.

## Limits

This was a static code/manifest inspection. No dataset CSV was opened; the actual Olist timestamp timezone remains unknown. No training, batch, R, API, database, or browser process was run. E19 remains `NOT_EVALUABLE_YET`.

See [machine-readable checks](source_calendar_compatibility_audit.json).
