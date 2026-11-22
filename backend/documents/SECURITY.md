# Security and deployment checklist

## Required environment configuration

Set these values in the deployment environment or `backend/.env` on the server. Never commit the real file, service-account JSON, AWS keys, or private keys.

```env
FIREBASE_PROJECT_ID=your-project-id
API_CORS_ORIGINS=https://your-approved-client.example
API_CORS_ALLOW_CREDENTIALS=false
ALLOWED_HOSTS=api.example.com
REQUIRE_EMAIL_VERIFIED=true
RATE_LIMIT_WINDOW_SECONDS=60
RATE_LIMIT_REQUESTS=120
RATE_LIMIT_UPLOADS=10
RATE_LIMIT_ADMIN_REQUESTS=60
MAX_UPLOAD_BYTES=2147483648
MAX_UPLOAD_FILES=16
S3_SERVER_SIDE_ENCRYPTION=AES256
```

`API_CORS_ORIGINS` and `ALLOWED_HOSTS` must contain the real consuming application and API host in production. Do not use `*` in production.

## Authentication and authorization

- Every protected endpoint requires a Firebase ID token in the `Authorization: Bearer <token>` header.
- The backend verifies the Firebase signature, audience, project ID, and email verification state.
- User profiles are loaded from Firestore after token verification.
- Transcript and job access is restricted to the authenticated user's court.
- Admin endpoints require the `System Administrator` Firestore role.
- Audio streaming accepts a query token only for compatibility with the existing browser audio player. External clients should send the bearer header instead.

## Storage controls

- Keep S3 and GCS buckets private; do not grant anonymous read or write access.
- Use IAM roles with the smallest required permissions.
- S3 uploads use server-side encryption (`AES256` by default).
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

1. Revoke the affected Google service-account key or AWS access key immediately.
2. Remove the credential from the working tree and Git history if it was committed.
3. Create a replacement credential with least-privilege permissions.
4. Update the deployment secret outside Git.
5. Review GitHub secret-scanning alerts and provider audit logs.
