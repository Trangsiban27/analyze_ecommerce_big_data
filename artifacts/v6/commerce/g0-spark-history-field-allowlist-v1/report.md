# G0 · Spark History field allowlist v1

**Status:** `PARTIAL_V6`. Spark History now returns a reduced event-log view with value checks for free-text metadata. The endpoint remains operational telemetry from a shared event-log directory and is not bound to an approved source namespace. Source review and static syntax checks only; tests, builds, event-log runtime, History Server, and browser acceptance were not run.

## Implemented

- Removed the local event-log directory, event-log filename/size, OS user, internal History Server API URL, and local path from response schemas and payloads, including the not-found response.
- Spark properties are limited to validated operational settings. Mongo connector URIs, driver host, event-log path, jar packages, and arbitrary `spark.*` values are never returned.
- SQL text/details and raw physical plan strings are omitted. The response retains execution IDs/timing and maps known Spark operators to fixed labels.
- Stage names and app names are bounded and scrub secret assignments, common URI/email patterns, local paths, and control characters. Raw stage failure reasons are used only to set status and are not serialized.
- Updated API/Pydantic/TypeScript contracts and Spark History UI. The UI now explains that detailed SQL and physical plans are hidden.

## Remaining limits

- Spark event logs are read from one shared directory; events are not matched to an approved source manifest or tenant/research namespace. Research readers may still see sanitized operational counts for every discovered application.
- Label scrubbing is defense in depth, not a guarantee that arbitrary app names contain no sensitive text. The event-log directory and History Server runtime configuration still need operational review.
- No tests, builds, live event-log reads, History Server calls, or browser runtime were run.

## Changed areas

`api/app/services/spark_history_service.py`, `api/app/routers/spark_history.py`, Spark History API schemas/types/page, and V6 §5.9.
