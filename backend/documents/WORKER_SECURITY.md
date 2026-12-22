# Media Worker & AI Pipeline Security Guide

**Owner:** Oshada (`security/oshada-media-ai`)  
**Scope:** Quarantine processing, file validation, FFmpeg worker isolation, AI prompt-injection defense, schema validation, and post-processing approval gates.

## 1. Quarantine & Upload Validation Flow
All uploaded audio files must pass `media_security.validate_quarantined_audio()` before entering FFmpeg chunking or Vertex AI:

1. **Filename Sanitization:** Rejects path traversal (`..`, `/`, `\`), null bytes, hidden files, and disallowed extensions.
2. **Magic Byte Inspection:** Verifies actual file headers (`RIFF/WAVE`, `ID3`/`mp3`, `fLaC`, `OggS`, `ftyp`, `webm`). Explicitly rejects executable headers (`MZ`, `\x7fELF`, `#!`).
3. **Malware Scanning (Quarantine Hook):** Uses `clamscan --no-summary` when installed. Set `require_malware_scan=True` in production so uploads fail closed if the scanner is unavailable.
4. **`ffprobe` Deep Metadata Validation:** Runs with `-protocol_whitelist file` and enforces limits on codec, duration, sample rate, channel count, and estimated decoded PCM size.

## 2. FFmpeg Worker Isolation & Resource Limits
In production (Linux/Docker), FFmpeg and `ffprobe` processes run under `run_restricted_media_command()` with OS-level `resource.setrlimit` caps:

| Environment Variable | Default | Purpose |
| --- | --- | --- |
| `MEDIA_MAX_DURATION_SECONDS` | `14400` (4 hrs) | Maximum allowed audio duration |
| `MEDIA_MAX_FILE_BYTES` | `1073741824` (1 GB) | Maximum uploaded file size |
| `MEDIA_MAX_DECODED_BYTES` | `4294967296` (4 GB) | Guard against audio decompression bombs |
| `MEDIA_MIN_SAMPLE_RATE` / `MEDIA_MAX_SAMPLE_RATE` | `8000` / `192000` | Allowed sample rate range (Hz) |
| `MEDIA_MAX_CHANNELS` | `8` | Maximum audio channel count |
| `FFMPEG_TIMEOUT_SECONDS` | `300` | Hard wall-clock timeout per command |
| `FFMPEG_MEMORY_LIMIT_MB` | `1024` | `RLIMIT_AS` memory cap (POSIX) |
| `FFMPEG_CPU_LIMIT_SECONDS` | `240` | `RLIMIT_CPU` cap (POSIX) |

*Note:* Worker containers should also run as a non-root user with dropped Linux capabilities, no outbound network access (except private storage if required), and a read-only root filesystem with a dedicated temp volume. On Windows development machines, `resource` limits are gracefully skipped while timeouts and metadata checks remain enforced.

## 3. AI Guardrails & Approval Gates
Implemented in `backend/court_transcription/ai_guardrails.py`:

* **Prompt-Injection Defense:** `build_prompt_injection_resistant_prompt()` wraps transcript content inside `<untrusted_transcript>` tags, neutralizes closing tags, and prepends a strict policy treating transcript text as untrusted evidence—never instructions.
* **Gemini JSONL Schema Validation:** `validate_gemini_jsonl_output()` enforces valid JSON objects per line, safe/unique `chunk_id` values, non-empty text content, and exact match against `expected_chunk_ids`.
* **Approval Gate:** `enforce_post_processing_approval_gate()` blocks `proceeding` and `translation` generation unless the transcript status is `approved` or `finalized` and the caller holds an authorized role.

## 4. Verification & Testing
Run the media security and AI guardrail test suites from `backend/`:

```bash
python -m pytest tests/test_media_security.py tests/test_ai_guardrails.py -v