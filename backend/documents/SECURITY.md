# Security and deployment checklist

## Required environment configuration

Set these values in the deployment environment or `backend/.env` on the server. Never commit the real file, service-account JSON, AWS keys, or private keys.

```env
FIREBASE_PROJECT_ID=your-project-id
API_CORS_ORIGINS=https://your-approved-client.example
API_CORS_ALLOW_CREDENTIALS=false
ALLOWED_HOSTS=api.example.com
REQUIRE_EMAIL_VERIFIED=true
MAX_ADMIN_AUTH_AGE_SECONDS=900
SERVICE_AUTH_ENABLED=true
SERVICE_AUTH_KEYS_JSON={"client-a-2026-01":"use-a-secret-manager-value"}
SERVICE_AUTH_AUDIENCE=intelliscribe-api
RATE_LIMIT_WINDOW_SECONDS=60
RATE_LIMIT_REQUESTS=120
RATE_LIMIT_UPLOADS=10
RATE_LIMIT_ADMIN_REQUESTS=60
MAX_UPLOAD_BYTES=2147483648
MAX_UPLOAD_FILES=16
S3_SERVER_SIDE_ENCRYPTION=AES256
S3_KMS_KEY_ID=
```

`API_CORS_ORIGINS` and `ALLOWED_HOSTS` must contain the real consuming application and API host in production. Do not use `*` in production.

## Authentication and authorization

- Every protected endpoint requires a Firebase ID token in the `Authorization: Bearer <token>` header.
- The backend verifies the Firebase signature, audience, project ID, and email verification state.
- User profiles are loaded from Firestore after token verification.
- Transcript and job access is restricted to the authenticated user's court.
- Admin endpoints require the `System Administrator` Firestore role.
- Admin endpoints also require a recent interactive Firebase authentication event
  (`auth_time`). The default maximum age is 15 minutes and can be changed with
  `MAX_ADMIN_AUTH_AGE_SECONDS`.
- External client systems can use short-lived `ist1` service tokens with
  explicit scopes and a court id. The service-token keyring is configured by
  `SERVICE_AUTH_KEYS_JSON` and must be stored outside Git in staging/production.
- Service scopes are checked per endpoint: read transcripts, write
  transcriptions, read jobs, review outputs, approve outputs, generate outputs,
  and download outputs.
- Firestore access is defined in the repository root `firestore.rules`: users
  can read their own profile, administrators can manage the directory, and
  only administrators can write user/court records. Unknown collections are
  denied by default.
- Audio streaming accepts a query token only for compatibility with the existing browser audio player. External clients should send the bearer header instead.

Deploy the rules from a trusted workstation after reviewing the Firebase
project selected by the CLI:

```bash
firebase use <project-id>
firebase deploy --only firestore:rules
```

The current username-login flow requires a single-document `get` on
`usernames/{username}` before Firebase Authentication starts. Collection
enumeration remains denied. A future migration to email login can remove this
compatibility read completely.

## Storage controls

- S3 supports AES256 and AWS KMS server-side encryption.
- Use AES256 by default. Enable aws:kms only after the KMS key,
  IAM permissions, and deployment configuration have been verified.
- Set S3_KMS_KEY_ID to the approved KMS key ID when using aws:kms.
- Never store AWS credentials or KMS secrets in Git.
- Presigned upload clients must send any encryption headers included
  in the signed request.

- Keep S3 and GCS buckets private; do not grant anonymous read or write access.
- Use IAM roles with the smallest required permissions.
- S3 uploads support server-side encryption using AES256 by default or AWS KMS when explicitly configured.
- The API validates storage keys against the authenticated court prefix before reading files.
- Do not return direct public bucket URLs to clients. Files are served through authenticated API endpoints.
- Store Google service-account credentials outside the repository and mount them read-only in production.

## Runtime protections

- Trusted hosts reject unexpected `Host` headers.
- CORS is allowlisted through `API_CORS_ORIGINS`.
- The API applies per-client request, upload, and admin rate limits.
- Uploads enforce file count, total size, filename, extension, and content-type checks.
- Request IDs and structured audit events are emitted for tracing.
- Security response headers are applied by FastAPI and Nginx.
- The production Docker container runs as a non-root user with dropped Linux capabilities and `no-new-privileges`.

## Key rotation response

If a credential is ever committed or exposed:

1. Identify the exposed credential and assess its usage.
2. Create and configure a replacement credential or least-privilege IAM role.
3. Test the replacement against the required storage operations.
4. Update deployment configuration to use the replacement.
5. Verify the application works without the old credential.
6. Revoke the old credential.
7. Review provider audit logs and GitHub secret-scanning alerts.
