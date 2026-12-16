# T29 · Mounted Commerce router RBAC coverage v1

**Status:** Static source inventory complete; runtime authorization remains `NOT_VERIFIED`.

## Finding

The previous Commerce service audit scanned route decorators in the four service `main.py` files. FastAPI also mounts Catalog checkout/reservation and Order risk routers from separate modules, so eight active endpoints were missing from that inventory even though their source guards were present.

## Change

- Extend the AST inventory to scan the two mounted `APIRouter` modules.
- Include router prefixes and router-level dependencies when calculating each route's effective path and guard set.
- Add required contracts for five Catalog service-token routes and three Order risk routes guarded by `risk.read_full`.
- Update the V6 specification and README counts to describe the expanded route scope.

## Source audit result

- 63 mounted routes inventoried: 55 direct service routes and 8 routes from mounted routers.
- 54 guarded routes; 9 explicit public or handler-gated policies; 0 unclassified routes.
- 38 sensitive route guard contracts and 4 role-specific permission contracts passed.
- No route permission is missing from the shared role bundles.

## Limits

The audit reads source only. It does not verify a running FastAPI application, gateway routing, identity/token behavior, MongoDB grants, or browser access. T29/T40 runtime authorization remains `NOT_VERIFIED`.

