# IntelliScribe Court Audio Transcription API (`/api/v1`) Examples

All `/api/v1` endpoints (except `/api/v1/health` and `/api/v1/openapi.json`) require a Firebase ID token in the `Authorization: Bearer <token>` header.

Mutating endpoints (`POST /uploads`, `PUT /transcripts/{item_id}/edited`, `POST /transcripts/{item_id}/finalize`, `POST /transcripts/{item_id}/post-process`) support the optional `Idempotency-Key` header (`1-128` characters matching `[A-Za-z0-9._:-]+`). Replaying a request with the same key and payload returns the cached response with `X-Idempotent-Replay: true`; reusing a key with a different payload returns `409 Conflict`.

---

## 1. Health Check & OpenAPI Schema

```bash
curl -s http://localhost:8000/api/v1/health | jq .
curl -s http://localhost:8000/api/v1/openapi.json > openapi.json
```

---

## 2. Upload Audio (with Idempotency-Key)

```bash
curl -X POST "http://localhost:8000/api/v1/uploads" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" \
  -H "Idempotency-Key: upload-case-2026-001-part1" \
  -H "X-Request-ID: req-001" \
  -F "case_number=CASE-2026-001" \
  -F "hearing_date=2026-12-22" \
  -F "files=@hearing.wav"
```

---

## 3. Poll Job Status

```bash
curl -s "http://localhost:8000/api/v1/jobs/$JOB_ID" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" | jq .
```

---

## 4. List Dates, List Transcripts, & Retrieve Transcript

```bash
curl -s "http://localhost:8000/api/v1/transcript-dates" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" | jq .

curl -s "http://localhost:8000/api/v1/transcripts?date=2026-12-22" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" | jq .

curl -s "http://localhost:8000/api/v1/transcripts/$ITEM_ID" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" | jq .
```

---

## 5. Edit & Finalize Transcript

```bash
curl -X PUT "http://localhost:8000/api/v1/transcripts/$ITEM_ID/edited" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: edit-$ITEM_ID-v1" \
  -d '{"content": "[00:00 - 00:08] [Judge]: Court is now in session."}'

curl -X POST "http://localhost:8000/api/v1/transcripts/$ITEM_ID/finalize" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: finalize-$ITEM_ID-v1" \
  -d '{"content": "[00:00 - 00:08] [Judge]: Court is now in session."}'
```

---

## 6. Generate Proceeding & Translations

```bash
curl -X POST "http://localhost:8000/api/v1/transcripts/$ITEM_ID/post-process" \
  -H "Authorization: Bearer $FIREBASE_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: postproc-$ITEM_ID-si-ta" \
  -d '{"translation_languages": ["si", "ta"], "include_summary": true}'
```

---

## 7. Stream Audio & Download DOCX / SRT

```bash
# Range-supported audio stream
curl -H "Range: bytes=0-65535" \
  "http://localhost:8000/api/v1/transcripts/$ITEM_ID/stream?name=hearing.wav&token=$FIREBASE_TOKEN" \
  --output chunk.wav

# Download final DOCX or SRT
curl -L -H "Authorization: Bearer $FIREBASE_TOKEN" \
  "http://localhost:8000/api/v1/transcripts/$ITEM_ID/download/final" \
  --output final_transcript.docx

curl -L -H "Authorization: Bearer $FIREBASE_TOKEN" \
  "http://localhost:8000/api/v1/transcripts/$ITEM_ID/download/srt" \
  --output captions.srt
```

---

## 8. Python Client Example

```python
import uuid
import requests

BASE_URL = "https://api.intelliscribe.example.com/api/v1"
HEADERS = {"Authorization": f"Bearer {FIREBASE_TOKEN}"}

# Upload with idempotency
with open("hearing.wav", "rb") as f:
    resp = requests.post(
        f"{BASE_URL}/uploads",
        headers={**HEADERS, "Idempotency-Key": str(uuid.uuid4())},
        data={"case_number": "CASE-2026-001", "hearing_date": "2026-12-22"},
        files={"files": ("hearing.wav", f, "audio/wav")},
        timeout=120,
    )
resp.raise_for_status()
job = resp.json()
print("Job ID:", job["id"], "API Version:", resp.headers.get("X-API-Version"))
```

