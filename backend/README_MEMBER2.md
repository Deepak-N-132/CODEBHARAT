# Member 2: Data erasure and retention

## Status and safety boundary

This module provides exact identity resolution, read-only lineage previews,
request tracking, explicit authorization recording, and a dry-run retention
review. It deliberately does **not** modify customer records yet.

No approved record-level retention/anonymization policy was present in the
repository. Every built-in record type is therefore `REVIEW_REQUIRED`, and
unknown storage types are also `REVIEW_REQUIRED`. Authorization does not
override that decision. The request remains blocked and no erasure certificate
is produced. This is intentional; do not enable deletion by changing rules
without an approved policy and a reviewed executor.

The repository has no shared FastAPI application entry point, frontend, or
authentication provider. The router is importable, but `requested_by` and
`authorized_by` are operator labels, not authenticated identities. Do not
expose these endpoints in production until real authorization and audit access
controls are provided.

## Architecture

| File | Responsibility |
| --- | --- |
| `config.py` | Resolve the configured data root and reject roots/paths that include or target the original `seed_app`. |
| `services/identity_service.py` | Exact ID/email/phone lookup, normalized email/phone comparisons, and ambiguity reporting. |
| `services/lineage_service.py` | Read-only discovery in SQLite, allow-listed JSON folders, and `.log` files; failures and safe source locators are returned without raw email/phone values. |
| `services/retention_service.py` | Conservative decisions, due-date review, and non-mutating retention dry runs. No legal periods are supplied. |
| `services/erasure_service.py` | Request tracking in `.erasure_requests.sqlite3`, previews, authorization records, status, and fail-closed verification/certificate gates. |
| `routes/erasure.py` | FastAPI router for request, preview, authorization, status, verification, and certificate operations. |
| `schemas/erasure.py` | Validated request/authorization/response models. |
| `tests/test_erasure.py` | Isolated SQLite and file-backed tests. |

`CODEBHARAT_DATA_ROOT` overrides the default `test_seed_app` location. Its
resolved path must not be equal to, inside, or contain the original `seed_app`.
Every discovered storage path is resolved again to reject traversal and
symlink escapes. Do not point the module at a production dataset until the
policy and executor are reviewed.

## API contract

Mount `backend.routes.erasure.router` into the team's FastAPI application:

```python
from backend.routes.erasure import router as erasure_router

app.include_router(erasure_router)
```

### Create a request

`POST /erasure/requests` (legacy alias: `POST /erasure/request`)

Optional header: `Idempotency-Key: <opaque-key>`.

```json
{
  "user_id": "user_402",
  "email": null,
  "phone": null,
  "requested_by": "operator_1",
  "reason": "User request",
  "idempotency_key": "client-generated-key"
}
```

Provide at least one of `user_id`, `email`, or `phone`. When multiple identity
fields are supplied, they must all resolve to the same user. A normalized
email/phone can resolve a match, but ambiguous or conflicting matches are
rejected. The response includes a request ID and status `REQUESTED`; it never
deletes or edits source data. The legacy singular path now has this same safe
behavior and no longer performs inline deletion.

### Preview

`POST /erasure/requests/{request_id}/preview`

Returns `PREVIEWED`, the matched storage locators and counts, identity-match
type/confidence, per-location retention decisions, and scan failures. It does
not return raw email/phone values or alter source storage.

### Authorize and execute

`POST /erasure/requests/{request_id}/authorize-execute`

```json
{
  "authorized_by": "operator_2",
  "confirm_request_id": "<exact-request-id>"
}
```

Both a prior preview and an exact request-ID confirmation are required.
Currently this endpoint records authorization and returns `REVIEW_REQUIRED`
(or `EXECUTION_BLOCKED`); the executor is intentionally unavailable until
approved policies and safe per-storage actions are supplied. It does not claim
that any record was erased.

### Status, verification, and certificate

* `GET /erasure/requests/{request_id}` — tracked state and preview.
* `POST /erasure/requests/{request_id}/verify` — only valid after a future
  execution-complete state; currently returns `409`.
* `GET /erasure/requests/{request_id}/certificate` — only returns a certificate
  when verification evidence is stored; currently returns `409`.

### Errors

* `400` — invalid request body.
* `404` — unknown user or request.
* `409` — ambiguous identity, idempotency conflict, invalid transition,
  retention review required, or verification/certificate unavailable.
* `503` — configured data database unavailable.
* `500` — unexpected storage or service error.

## Retention and verification

The checked-in rules for `users`, `orders`, `tickets`, and `marketing_list` are
unapproved. Other location types have no rule and also require review. The
dry-run only identifies records that contain an explicitly supplied
`review_at`/`expires_at`; it invents no retention durations. Non-dry-run
processing raises an error. APScheduler is listed in `requirements.txt`, but
there is no shared application startup lifecycle or approved schedule to wire
it into, so no background scheduler is started.

Verification and certificates must be based on actual per-location checks.
Since no executor is enabled, this implementation refuses to generate a
success certificate. Malformed/unavailable scans are reported as failures and
cannot be treated as successful erasure.

## Local use and tests

From the repository root, with the project environment installed:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests\test_erasure.py -q
```

Run the API from the team's application entry point after mounting the router.
This repository currently has no shared FastAPI `app` object, so there is no
standalone command that can be documented without introducing a competing app.

## Integration requirements before merge

1. Member 1/4 should agree on identity-field names, request statuses, and the
   request/preview/authorization response shapes above.
2. The application owner must provide authentication/authorization middleware;
   operator labels alone do not authenticate a caller.
3. Product/legal owners must approve action, retention reason, review/expiry
   date, and verification criteria for each record type and storage location.
4. A reviewed executor must preserve the `orders`/`tickets` foreign keys,
   atomically update files, report immutable/unavailable copies, and support
   idempotent retries.
5. Only after these prerequisites should a scheduler, execution verification,
   and certificate issuance be enabled.
