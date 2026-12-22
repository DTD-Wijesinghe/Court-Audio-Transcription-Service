# IntelliScribe API authentication

The web UI continues to use Firebase ID tokens. External client systems must
use a service token and must not share a human user's email address, password,
or browser token.

## Service token format

The API accepts a short-lived HMAC-SHA256 bearer token with this format:

```text
ist1.<base64url header>.<base64url claims>.<base64url signature>
```

The header contains:

```json
{"alg":"HS256","kid":"client-a-2026-01"}
```

The claims contain:

```json
{
  "typ": "service",
  "client_id": "client-a",
  "sub": "client-a-worker",
  "aud": "intelliscribe-api",
  "court_id": "colombo-magistrates-court",
  "scopes": ["write:transcriptions", "read:jobs", "read:transcripts", "download:outputs"],
  "iat": 1766400000,
  "exp": 1766400900,
  "jti": "unique-token-id"
}
```

The API rejects unknown key ids, invalid signatures, wrong audiences, missing
claims, lifetimes longer than one hour, expired tokens, and invalid court ids.
The signing key must be at least 32 characters and must be stored in a secret
manager in staging and production.

## Configuration

```env
SERVICE_AUTH_ENABLED=true
SERVICE_AUTH_KEYS_JSON={"client-a-2026-01":"replace-with-secret-manager-value"}
SERVICE_AUTH_AUDIENCE=intelliscribe-api
SERVICE_AUTH_CLOCK_SKEW_SECONDS=60
```

Rotate by adding a new key id, issuing new tokens, then removing the old key
after all clients have moved. Do not commit real key material.

## Scope matrix

| Operation | Required scope |
| --- | --- |
| List dates, list transcripts, read transcript | `read:transcripts` |
| Upload audio | `write:transcriptions` |
| Read job status | `read:jobs` |
| Edit staged transcript | `review:outputs` |
| Finalize/approve transcript | `approve:outputs` |
| Generate proceedings/translations | `generate:outputs` |
| Audio/file/download endpoints | `download:outputs` |

The token court is converted to the same safe court slug used by the existing
Firebase path. Every transcript, job, local folder, and S3 key is still checked
against that court scope.

## Example request

```http
POST /api/v1/uploads HTTP/1.1
Authorization: Bearer ist1.<header>.<claims>.<signature>
Idempotency-Key: 0e9dbb0b-40bb-48c2-bf2e-6a55b5e8b37b
X-Correlation-ID: client-request-123
Content-Type: multipart/form-data
```

Human Firebase users remain supported for the current UI. Service tokens are
only enabled after the deployment has configured the keyring and completed
staging tests.
