# Health OpenAPI contract sync v1

Aligned the checked-in Analytics OpenAPI health schema with the runtime response: added the Mongo authentication/read-only-principal booleans and changed the `read_only` default to `false`. The source-approval readiness flag remains absent.

`git diff --check` passed. No OpenAPI generator, API test, build, or runtime request was run.
