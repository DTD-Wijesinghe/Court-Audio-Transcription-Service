from __future__ import annotations

import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH)

# Gemini 3.8 Flash is the production workhorse for audio understanding,
# proceedings, and multilingual translation. Keep every model role aligned so
# the batch fallback path cannot silently downgrade to an older model.
FLASH_MODEL = "gemini-3.8-flash"


def _csv_env(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
GOOGLE_APPLICATION_CREDENTIALS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip().strip('"')
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "").strip()
LOCATION = os.getenv("VERTEX_AI_LOCATION", "us-central1")
INPUT_BUCKET = os.getenv("GCS_INPUT_BUCKET")
OUTPUT_BUCKET = os.getenv("GCS_OUTPUT_BUCKET")
S3_BUCKET = (os.getenv("S3_BUCKET_NAME") or os.getenv("S3_BUCKET") or "").strip().strip('"')
AWS_REGION = os.getenv("AWS_REGION", "").strip().strip('"') or None
S3_NAMESPACE = os.getenv("S3_NAMESPACE", "court-files").strip().strip("/")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", FLASH_MODEL).strip()
BATCH_FALLBACK_MODEL = os.getenv("BATCH_FALLBACK_MODEL", FLASH_MODEL).strip()
BATCH_MODEL_CANDIDATES = [
    model.strip()
    for model in os.getenv("BATCH_MODEL_CANDIDATES", FLASH_MODEL).split(",")
    if model.strip()
]
SPEAKER_ID_MODE = os.getenv("SPEAKER_ID_MODE", "acoustic").strip().lower()
TRANSCRIPTION_QUALITY = os.getenv("TRANSCRIPTION_QUALITY", "accurate").strip().lower()  # fast | accurate
FAST_MODEL = os.getenv("FAST_MODEL", FLASH_MODEL).strip()
ACCURATE_MODEL = os.getenv("ACCURATE_MODEL", FLASH_MODEL).strip()
TRANSCRIPTION_TOP_P = float(os.getenv("TRANSCRIPTION_TOP_P", "0.9"))
TRANSCRIPTION_MAX_OUTPUT_TOKENS = int(os.getenv("TRANSCRIPTION_MAX_OUTPUT_TOKENS", "65535"))
AUDIT_TOP_P = float(os.getenv("AUDIT_TOP_P", str(TRANSCRIPTION_TOP_P)))
AUDIT_MAX_OUTPUT_TOKENS = int(os.getenv("AUDIT_MAX_OUTPUT_TOKENS", str(TRANSCRIPTION_MAX_OUTPUT_TOKENS)))
GCS_UPLOAD_TIMEOUT = int(os.getenv("GCS_UPLOAD_TIMEOUT", "900"))  # seconds
GCS_UPLOAD_CHUNK_SIZE_MB = int(os.getenv("GCS_UPLOAD_CHUNK_SIZE_MB", "16"))
FLAC_SAMPLE_RATE = int(os.getenv("FLAC_SAMPLE_RATE", "16000"))  # Hz
FLAC_CHANNELS = int(os.getenv("FLAC_CHANNELS", "1"))  # 1=mono, 2=stereo
FLAC_COMPRESSION_LEVEL = int(os.getenv("FLAC_COMPRESSION_LEVEL", "5"))  # 0-12
ENHANCE_AUDIO_ON_UPLOAD = os.getenv("ENHANCE_AUDIO_ON_UPLOAD", "true").strip().lower() in ("1", "true", "yes", "y")
CHUNK_AUDIO_ON_UPLOAD = os.getenv("CHUNK_AUDIO_ON_UPLOAD", "true").strip().lower() in ("1", "true", "yes", "y")
AUDIO_CHUNK_SECONDS = int(os.getenv("AUDIO_CHUNK_SECONDS", "300"))  # 5 minutes
# Online generation is lower-latency for interactive uploads. Batch remains the
# automatic fallback for quota, model, or transient online API failures.
TRANSCRIPTION_EXECUTION_MODE = os.getenv("TRANSCRIPTION_EXECUTION_MODE", "online").strip().lower()
ONLINE_TRANSCRIPTION_MAX_WORKERS = max(1, int(os.getenv("ONLINE_TRANSCRIPTION_MAX_WORKERS", "6")))
POST_PROCESS_EXECUTION_MODE = os.getenv("POST_PROCESS_EXECUTION_MODE", "online").strip().lower()
ONLINE_POST_PROCESS_MAX_WORKERS = max(1, int(os.getenv("ONLINE_POST_PROCESS_MAX_WORKERS", "6")))
MIN_TRAILING_CHUNK_SECONDS = float(os.getenv("MIN_TRAILING_CHUNK_SECONDS", "1.0"))
SKIP_SILENT_CHUNKS = os.getenv("SKIP_SILENT_CHUNKS", "false").strip().lower() in ("1", "true", "yes", "y")
SILENCE_DETECTION_NOISE_DB = int(os.getenv("SILENCE_DETECTION_NOISE_DB", "-35"))
SILENCE_DETECTION_MIN_DURATION = float(os.getenv("SILENCE_DETECTION_MIN_DURATION", "1.0"))
MIN_SPEECH_SECONDS_PER_CHUNK = float(os.getenv("MIN_SPEECH_SECONDS_PER_CHUNK", "4.0"))
MIN_SPEECH_RATIO_PER_CHUNK = float(os.getenv("MIN_SPEECH_RATIO_PER_CHUNK", "0.01"))
REMOVE_REPETITION_LOOPS = os.getenv("REMOVE_REPETITION_LOOPS", "true").strip().lower() in ("1", "true", "yes", "y")
ENABLE_TRANSCRIPT_COVERAGE_AUDIT = os.getenv("ENABLE_TRANSCRIPT_COVERAGE_AUDIT", "false").strip().lower() in ("1", "true", "yes", "y")
ENABLE_REPETITION_REPAIR = os.getenv("ENABLE_REPETITION_REPAIR", "true").strip().lower() in ("1", "true", "yes", "y")
REPETITION_REPAIR_MIN_REMOVED = int(os.getenv("REPETITION_REPAIR_MIN_REMOVED", "3"))
TIMEOUT = int(os.getenv("TRANSCRIPTION_TIMEOUT", 7200))
CREATE_MPEG = os.getenv("CREATE_MPEG", "false").strip().lower() in ("1", "true", "yes", "y")

# API security and request policy.
API_CORS_ORIGINS = _csv_env(
    "API_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
API_CORS_ALLOW_CREDENTIALS = os.getenv("API_CORS_ALLOW_CREDENTIALS", "false").strip().lower() in (
    "1", "true", "yes", "y"
)
ALLOWED_HOSTS = _csv_env("ALLOWED_HOSTS", "localhost,127.0.0.1")
REQUIRE_EMAIL_VERIFIED = os.getenv("REQUIRE_EMAIL_VERIFIED", "true").strip().lower() in (
    "1", "true", "yes", "y"
)
# External client authentication. Keep the JSON keyring in a secret manager in
# staging/production; the example value belongs only in local test settings.
SERVICE_AUTH_ENABLED = os.getenv("SERVICE_AUTH_ENABLED", "false").strip().lower() in (
    "1", "true", "yes", "y"
)
SERVICE_AUTH_KEYS_JSON = os.getenv("SERVICE_AUTH_KEYS_JSON", "{}").strip()
SERVICE_AUTH_AUDIENCE = os.getenv("SERVICE_AUTH_AUDIENCE", "intelliscribe-api").strip()
SERVICE_AUTH_CLOCK_SKEW_SECONDS = max(0, int(os.getenv("SERVICE_AUTH_CLOCK_SKEW_SECONDS", "60")))
# Keep authentication verification on every request, but avoid repeatedly
# fetching the same user's Firestore profile during a short-lived session.
FIRESTORE_PROFILE_CACHE_SECONDS = max(0, int(os.getenv("FIRESTORE_PROFILE_CACHE_SECONDS", "60")))
# Short polling keeps completed Vertex/batch stages from sitting idle while
# retaining environment-variable control for lower-cost deployments.
VERTEX_JOB_POLL_INTERVAL_SECONDS = max(2, int(os.getenv("VERTEX_JOB_POLL_INTERVAL_SECONDS", "10")))
BATCH_JOB_POLL_INTERVAL_SECONDS = max(2, int(os.getenv("BATCH_JOB_POLL_INTERVAL_SECONDS", "5")))
# Administrative endpoints require a recently authenticated Firebase session.
# This limits the impact of a stolen long-lived browser token while keeping
# ordinary upload/transcription sessions usable.
MAX_ADMIN_AUTH_AGE_SECONDS = max(60, int(os.getenv("MAX_ADMIN_AUTH_AGE_SECONDS", "900")))
RATE_LIMIT_WINDOW_SECONDS = max(1, int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")))
RATE_LIMIT_REQUESTS = max(1, int(os.getenv("RATE_LIMIT_REQUESTS", "120")))
RATE_LIMIT_UPLOADS = max(1, int(os.getenv("RATE_LIMIT_UPLOADS", "10")))
RATE_LIMIT_ADMIN_REQUESTS = max(1, int(os.getenv("RATE_LIMIT_ADMIN_REQUESTS", "60")))
MAX_UPLOAD_BYTES = max(1, int(os.getenv("MAX_UPLOAD_BYTES", str(2 * 1024 * 1024 * 1024))))
MAX_UPLOAD_FILES = max(1, int(os.getenv("MAX_UPLOAD_FILES", "16")))
MAX_FILENAME_LENGTH = max(32, int(os.getenv("MAX_FILENAME_LENGTH", "180")))
MAX_JSON_BODY_BYTES = max(1024, int(os.getenv("MAX_JSON_BODY_BYTES", str(5 * 1024 * 1024))))
MAX_TRANSCRIPT_CHARS = max(1000, int(os.getenv("MAX_TRANSCRIPT_CHARS", "5000000")))
IDEMPOTENCY_TTL_SECONDS = max(60, int(os.getenv("IDEMPOTENCY_TTL_SECONDS", "86400")))
IDEMPOTENCY_MAX_ENTRIES = max(100, int(os.getenv("IDEMPOTENCY_MAX_ENTRIES", "10000")))
S3_SERVER_SIDE_ENCRYPTION = (
    os.getenv("S3_SERVER_SIDE_ENCRYPTION", "AES256").strip().strip('"') or "AES256"
)

S3_KMS_KEY_ID = (
    os.getenv("S3_KMS_KEY_ID", "").strip().strip('"')
)

# Local temporary-storage safety. Permanent transcripts/audio remain in S3/GCS.
_default_temp_root = "/var/tmp/court-transcription" if os.name != "nt" else str(Path(tempfile.gettempdir()) / "court-transcription")
TEMP_STORAGE_ROOT = Path(os.getenv("TEMP_STORAGE_ROOT", _default_temp_root)).expanduser()
TEMP_STORAGE_STALE_HOURS = max(1, int(os.getenv("TEMP_STORAGE_STALE_HOURS", "24")))
TEMP_STORAGE_MIN_FREE_GB = max(1.0, float(os.getenv("TEMP_STORAGE_MIN_FREE_GB", "5")))
TEMP_STORAGE_WARNING_FREE_GB = max(TEMP_STORAGE_MIN_FREE_GB, float(os.getenv("TEMP_STORAGE_WARNING_FREE_GB", "8")))
TEMP_STORAGE_RESERVE_MULTIPLIER = max(1.0, float(os.getenv("TEMP_STORAGE_RESERVE_MULTIPLIER", "3")))

# Audio job concurrency control.
MAX_CONCURRENT_AUDIO_JOBS = max(1, int(os.getenv("MAX_CONCURRENT_AUDIO_JOBS", "8")))
MAX_JOBS_PER_COURT    = max(1, int(os.getenv("MAX_JOBS_PER_COURT", "2")))
MAX_QUEUED_AUDIO_JOBS = max(0, int(os.getenv("MAX_QUEUED_AUDIO_JOBS", "50")))
