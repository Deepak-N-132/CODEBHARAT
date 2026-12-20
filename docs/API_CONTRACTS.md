# Consent Management API Contract

Project: The Consent Paradox  
Module: Member 1 - Consent Management  
Base path: `/api/consent`

## 1. Overview

The Consent Management module supports four operations:

1. Retrieve a user's consent states.
2. Grant consent for one purpose.
3. Withdraw consent for one purpose.
4. Check consent before processing personal data.

The backend must enforce consent before a protected operation.

## 2. Supported purposes

| Purpose ID | Description |
|---|---|
| `marketing_sms` | Marketing messages using phone data |
| `order_service` | Necessary order and contact processing |
| `support_response` | Support-related contact processing |
| `analytics` | Selected analytics processing |

Purpose-to-field mappings must be approved by the team. Necessary order processing must not automatically be treated as optional marketing consent.

## 3. Consent states

| Status | Meaning |
|---|---|
| GRANTED | User has granted consent |
| WITHDRAWN | User has withdrawn consent |
| NEVER_ASKED | No consent decision exists |

Granting one purpose must not grant other purposes.

## 4. Retrieve consent

**Method:** GET

**Endpoint:** `/api/consent/{user_id}`

Example:

`GET /api/consent/user_402`

Successful response:

```json
{
  "user_id": "user_402",
  "purposes": [
    {
      "purpose": "marketing_sms",
      "fields": ["phone"],
      "status": "GRANTED",
      "updated_at": "2026-12-20T10:00:00Z",
      "actor": "user"
    }
  ]
}
```

Unknown user response: HTTP 404.

## 5. Grant consent

**Method:** POST

**Endpoint:** `/api/consent/grant`

Request:

```json
{
  "user_id": "user_402",
  "purpose": "marketing_sms",
  "fields": ["phone"],
  "actor": "user",
  "source": "self_service_portal"
}
```

Successful response: HTTP 200.

The response includes an operation ID, purpose, fields, status, timestamp and message.

Every grant must append an audit event.

## 6. Withdraw consent

**Method:** POST

**Endpoint:** `/api/consent/withdraw`

Request:

```json
{
  "user_id": "user_402",
  "purpose": "marketing_sms",
  "actor": "user",
  "source": "self_service_portal"
}
```

Successful response: HTTP 200.

Withdrawal must block subsequent protected processing immediately. Repeated withdrawal must be safe, and every withdrawal event must be preserved.

## 7. Check consent

**Method:** POST

**Endpoint:** `/api/consent/check`

Request:

```json
{
  "user_id": "user_402",
  "purpose": "marketing_sms"
}
```

Example response when granted:

```json
{
  "user_id": "user_402",
  "purpose": "marketing_sms",
  "allowed": true,
  "status": "GRANTED",
  "reason_code": "CONSENT_GRANTED",
  "checked_at": "2026-12-20T10:00:00Z"
}
```

Example response when withdrawn:

```json
{
  "user_id": "user_402",
  "purpose": "marketing_sms",
  "allowed": false,
  "status": "WITHDRAWN",
  "reason_code": "CONSENT_WITHDRAWN",
  "checked_at": "2026-12-20T10:05:00Z"
}
```

Missing consent must return `allowed: false` with status `NEVER_ASKED`.

## 8. Error responses

| HTTP status | Meaning |
|---|---|
| 400 | Invalid consent fields |
| 404 | Unknown user |
| 422 | Invalid request body |
| 503 | Consent service or purpose configuration unavailable |

Error example:

```json
{
  "detail": "Fields are not allowed for this purpose: email",
  "code": "INVALID_CONSENT_FIELDS"
}
```

## 9. Audit requirements

Every grant and withdrawal creates a separate audit event.

Audit event information includes:

- Event ID
- User ID
- Purpose
- Action
- Covered fields
- Previous status
- New status
- Timestamp
- Actor and source
- Previous hash
- Current event hash

SHA-256 hash chaining helps detect modifications to the stored audit history. It does not independently prevent an attacker from rewriting the entire database and chain.

## 10. Marketing enforcement

**Protected seed operation:**

`POST /api/marketing/send/{user_id}`

Before forwarding a request to the original seed application:

1. Identify the user.
2. Check the latest `marketing_sms` consent state.
3. Return HTTP 403 if consent is missing or withdrawn.
4. Do not forward denied requests to the seed application.
5. Permit the operation only when consent is granted.

The backend must enforce this rule even when requests bypass the frontend.

## 11. Current implementation status

Implemented and tested:

- Consent request and response schemas.
- Consent service logic.
- Four consent API routes.
- SQLAlchemy consent repository.
- Consent record storage logic.
- Append-only audit event insertion.
- SHA-256 hash-chain verification.
- In-memory and disposable seed-database tests.

Verified test result: 21 tests passed.

Remaining integration tasks:

- Connect to the team's shared SQLAlchemy engine.
- Finalise approved purpose-to-field mappings.
- Register the consent service in the shared FastAPI application.
- Create consent tables in the original `shop.db`.
- Protect the real seed marketing operation.
- Complete an end-to-end marketing grant and withdrawal test.

This project is a technical privacy-governance prototype, not a legal compliance certification.
```

### 3. Save and verify

Press `Ctrl + S`, close Notepad, and run:

```cmd
type docs\API_CONTRACTS.md
```

Then:

```cmd
git status --short --branch
```

Expected status:

```text
## deepak...origin/deepak
?? docs/
```

**Don't commit yet.** Send me the verification output.

Next, we'll move towards the real FastAPI integration and ensure that your consent module actually blocks the seed marketing operation. All work stays on `deepak`.