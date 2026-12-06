# Atlas CMMS endpoints used by PoochLo

Verified on 6 Dec 2026 against the running instance (Atlas `main` at commit `e9a44ac`, pinned in `vm_startup.sh`),
from its OpenAPI document and by calling each endpoint. Client: `backend/app/cmms/atlas.py`.

- Base URL: `https://cmms.34-93-127-110.sslip.io`. The REST API is under `/api`.
- OpenAPI: `/api/v3/api-docs/atlas-cmms`; browsable at `/api/api-docs.html`.
- Web UI link to a work order: `/app/work-orders/{id}`.
- IDs are numeric. Related objects are sent as `{"id": N}`.

## Authentication

| Call | Body | Notes |
|---|---|---|
| `POST /auth/signin` | `{email, password}` | Returns `{accessToken, refreshToken, tokenType, expiresAt}`. Access token lasts 30 minutes |
| `POST /auth/refresh` | `{refreshToken}` | Returns a new pair; the refresh token rotates on every use |
| `POST /auth/signup` | `{email, password, firstName, lastName, phone, companyName?, role?}` | Without `role` it creates a new organisation. Restricted on this instance by `ALLOWED_ORGANIZATION_ADMINS` |

The client sends `Authorization: Bearer <accessToken>`, renews two minutes before expiry, and signs in again on a 401 or 403.

## Rate limits

Each signed-in user is limited (HTTP 429, `{"error":"Rate limit exceeded"}`). Defaults are 100 requests a minute and
1,000 an hour; this instance is set to 600 and 20,000 through `RATE_LIMIT_AUTHENTICATED_SHORT` / `_LONG`. The client
waits and retries on 429 (2, 5, 15, 30 seconds).

## Operations

| PoochLo operation | Atlas call | Notes |
|---|---|---|
| List / find asset | `POST /assets/search` `{filterFields: [], pageNum, pageSize, sortField, direction}` | Response is a page: rows in `content`. The tag ("C2") is the asset's `name`; matching is done client-side on the small list, cached 30 s |
| Create asset (seed) | `POST /assets` `{name, description, barCode, model, location: {id}}` | |
| Asset history | `GET /work-orders/asset/{assetId}` | Returns every work order for the asset; filtered by date client-side |
| Get work order | `GET /work-orders/{id}` | |
| Create work order | `POST /work-orders` `{title, description, priority, asset: {id}, category: {id}}` | Status starts `OPEN`. `createdAt` cannot be set |
| Update work order | `PATCH /work-orders/{id}` `{title, priority, description, asset, category, location}` | Replaces the listed fields, so unchanged ones are sent back |
| Comment | `POST /comments` `{workOrder: {id}, content}` | Count: `GET /comments/count/{workOrderId}` |
| Close work order | `PATCH /work-orders/{id}/change-status` `{status: "COMPLETE", feedback}` | `feedback` is the resolution text. Atlas sets `completedOn` to now |
| List / find part | `POST /parts/search` (same body as assets) | The code ("BRG-6205") is the part's `name` and `barcode`; stock is `quantity` |
| Create part (seed) | `POST /parts` `{name, barcode, description, quantity, minQuantity, unit}` | |
| Parts on a work order | `GET /part-quantities/work-order/{workOrderId}` | Rows `{id, quantity, part: {...}}` |
| Attach a part | `PATCH /part-quantities/work-order/{workOrderId}` with a JSON array of part IDs | **Replaces the whole list**: send existing IDs plus the new one. A new part is attached with quantity 1 |
| Set reserved quantity | `PATCH /part-quantities/{partQuantityId}` `{quantity}` | |
| Return stock (tests) | `POST /parts/{id}/restock` `{quantity, description}` | |
| Cohort tag | `GET` / `POST /work-order-categories` `{name}` | One category per cohort |
| Location (seed) | `POST /locations/search`, `POST /locations` `{name, address}` | |
| Users (seed) | `POST /users/invite` `{role: {id}, emails, disableSendingEmail: true}`, then `POST /auth/signup` with that `role` | Roles from `GET /roles` |

Enum values: status `OPEN | IN_PROGRESS | ON_HOLD | COMPLETE`; priority `NONE | LOW | MEDIUM | HIGH`.

## Behaviour confirmed by testing

- **Reserving deducts stock at once.** Attaching BRG-6205 with quantity 2 takes 2 off the part's `quantity`; lowering the
  reserved quantity gives the difference back. There is no separate "reserved" state, so `reserve_part` checks stock first
  and refuses a quantity that is not there.
- **Work orders cannot be back-dated.** `createdAt` is ignored on input and `completedOn` is set by the server. Seeded
  history therefore carries its simulated dates in a footer on the description:
  `— poochlo: fault=E-47; sim_opened=…; sim_closed=…; SIMULATED dates`. Real work orders carry only `fault=…`.
- **There are no free-form tags.** The cohort is the work-order category; the fault code is in the title prefix and the footer.
- **Free-tier limits** (no licence): 30 incomplete work orders, 50 assets, 100 parts, 5 users, 10 locations. Seed and trial
  work orders are closed as they are created.
- **The web UI hides completed work orders by default.** Add "Complete" to the status filter to see the seeded history.

## Not used

Custom fields, labour and time tracking, additional costs (licence-gated), purchase orders, requests, and API keys
(`x-api-key`, licence-gated; JWT login is not).
