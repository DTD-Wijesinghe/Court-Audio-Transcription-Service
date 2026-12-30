from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from google.genai.types import CreateBatchJobConfig, HttpOptions, JobState

from .config import (
    AUDIT_MAX_OUTPUT_TOKENS,
    AUDIT_TOP_P, 
    BATCH_FALLBACK_MODEL,
    BATCH_MODEL_CANDIDATES,
    GEMINI_MODEL,
    LOCATION,
    PROJECT_ID,
    SPEAKER_ID_MODE,
    TRANSCRIPTION_MAX_OUTPUT_TOKENS,
    TRANSCRIPTION_TOP_P,
    TRANSCRIPTION_QUALITY,
    BATCH_JOB_POLL_INTERVAL_SECONDS,
    ONLINE_TRANSCRIPTION_MAX_WORKERS,
    ONLINE_POST_PROCESS_MAX_WORKERS,
)
from .gcs_utils import get_mime_type
from .chunking import inspect_audio_uri, is_skipped_audio_uri
from .prompts import (
    SUMMARY_PROMPT,
    TRANSCRIPTION_SYSTEM_INSTRUCTION,
    TRANSLATION_PROMPT,
    build_transcript_coverage_audit_prompt,
    build_transcript_repetition_repair_prompt,
    build_transcription_prompt,
)


def _literal_system_instruction() -> dict:
    return {"parts": [{"text": TRANSCRIPTION_SYSTEM_INSTRUCTION.strip()}]}


def _deterministic_audio_generation_config(
    max_output_tokens: int,
    top_p: float | None = None,
) -> dict:
    return {
        "temperature": 0.0,
        "topP": top_p if top_p is not None else TRANSCRIPTION_TOP_P,
        "maxOutputTokens": max_output_tokens,
    }


def is_frequency_penalty_validation_error(exc: Exception) -> bool:
    message = str(getattr(exc, "message", "")) or str(exc)
    message = message.lower()
    return (
        "frequencypenalty" in message
        or "frequency_penalty" in message
        or "frequency penalty" in message
    ) and ("invalid" in message or "unknown" in message or "unsupported" in message)


def normalize_usage_metadata(usage_obj: object) -> dict[str, int]:
    """Normalize online Gemini usage into the metadata shape used by reports."""
    if not usage_obj:
        return {}
    if hasattr(usage_obj, "model_dump"):
        usage = usage_obj.model_dump(exclude_none=True)
    elif hasattr(usage_obj, "to_dict"):
        usage = usage_obj.to_dict()
    elif isinstance(usage_obj, dict):
        usage = usage_obj
    else:
        return {}

    def value(*keys: str) -> int:
        for key in keys:
            raw = usage.get(key)
            if raw is not None:
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    return 0
        return 0

    def details(*keys: str) -> list[dict]:
        for key in keys:
            raw = usage.get(key)
            if isinstance(raw, list):
                return [item for item in raw if isinstance(item, dict)]
        return []

    def detail_value(item: dict, *keys: str) -> int:
        for key in keys:
            raw = item.get(key)
            if raw is not None:
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    return 0
        return 0

    prompt_details = details("promptTokensDetails", "prompt_tokens_details")
    candidate_details = details("candidatesTokensDetails", "candidates_tokens_details")
    audio_input = sum(
        detail_value(item, "tokenCount", "token_count")
        for item in prompt_details
        if str(item.get("modality", "")).upper().endswith("AUDIO")
    )
    text_input = sum(
        detail_value(item, "tokenCount", "token_count")
        for item in prompt_details
        if str(item.get("modality", "")).upper().endswith("TEXT")
    )
    text_output = sum(
        detail_value(item, "tokenCount", "token_count")
        for item in candidate_details
        if str(item.get("modality", "")).upper().endswith("TEXT")
    )
    prompt_total = value("promptTokenCount", "prompt_token_count")
    candidate_total = value("candidatesTokenCount", "candidates_token_count")
    if not text_input and not audio_input and prompt_total:
        text_input = prompt_total
    if not text_output and candidate_total:
        text_output = candidate_total

    thinking = value("thoughtsTokenCount", "thoughts_token_count")
    if not thinking:
        thinking = sum(
            detail_value(item, "tokenCount", "token_count")
            for item in candidate_details
            if str(item.get("modality", "")).upper().endswith("THINKING")
        )
    return {
        "audioInput": audio_input,
        "textInput": text_input,
        "textOutput": text_output,
        "thinkingTokens": thinking,
        "cachedTokens": value("cachedContentTokenCount", "cached_content_token_count"),
        "total": value("totalTokenCount", "total_token_count") or prompt_total + candidate_total,
    }


def _normalize_vertex_model_name(model: str) -> str:
    """
    Vertex AI publisher models are resource names like:
      publishers/google/models/gemini-2.0-flash-001

    The batches API can require the full resource name even when other calls
    accept the short model id (e.g. "gemini-2.0-flash-001").
    """
    model = (model or "").strip()
    if not model:
        return model
    if "/" in model:
        return model
    return f"publishers/google/models/{model}"


def build_transcription_jsonl(
    audio_uris: list,
    jsonl_local_path: str,
    quality: str | None = None,
    index_offset: int = 0,
    previous_transcripts: dict[str, str] | None = None,  # ← add this
) -> int:
    quality = (quality or TRANSCRIPTION_QUALITY or "fast").strip().lower()
    system_instruction = _literal_system_instruction()
    gen_config = _deterministic_audio_generation_config(
        TRANSCRIPTION_MAX_OUTPUT_TOKENS,
        top_p=TRANSCRIPTION_TOP_P,
    )

    # Build parent URI → last N lines map from previous results
    context_map: dict[str, str] = {}
    if previous_transcripts:
        for key, text in previous_transcripts.items():
            if text and text.strip():
                lines = [l for l in text.strip().splitlines() if l.strip()]
                context_map[key] = "\n".join(lines[-8:])  # last 8 lines

    entries_written = 0
    prev_context = ""  # carries context from previous URI in sequence

    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for local_idx, uri in enumerate(audio_uris):
            if is_skipped_audio_uri(uri):
                prev_context = ""
                continue
            idx = index_offset + local_idx
            audio_item = inspect_audio_uri(uri, idx)
            mime = get_mime_type(uri)
            filename_stem = audio_item.filename_stem
            file_part = {"fileData": {"fileUri": uri, "mimeType": mime}}
            prompt_text = build_transcription_prompt(
                SPEAKER_ID_MODE,
                quality,
                chunked=audio_item.is_chunk,
            ).strip()

            # Inject previous context if available
            if prev_context:
                context_injection = (
                    "\n\nCONTEXT FROM PREVIOUS AUDIO SEGMENT "
                    "(do NOT re-transcribe — use only to maintain "
                    "speaker label consistency and sentence continuity):\n"
                    f"{prev_context}\n"
                    "--- END OF CONTEXT. Begin transcribing the new audio now. ---\n"
                )
                prompt_text = prompt_text + context_injection

            request_id = f"{idx}|{filename_stem}|transcript"
            entry = {
                "id": request_id,
                "request": {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [file_part, {"text": prompt_text}],
                        }
                    ],
                    "systemInstruction": system_instruction,
                    "generationConfig": gen_config,
                },
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_written += 1

            # Store this URI's existing transcript as context for the next one
            existing_key = f"{idx}|{filename_stem}|transcript"
            if previous_transcripts and existing_key in context_map:
                prev_context = context_map[existing_key]
            # For first pass (no previous_transcripts), context builds up empty
            # and will be used in repair/audit passes

    print(f"  OK Transcription batch input created: {jsonl_local_path}")
    return entries_written


def transcribe_audio_online(
    audio_uris: list[str],
    quality: str | None = None,
    model_override: str | None = None,
) -> dict[str, str]:
    """Transcribe chunks concurrently with the online Gemini API.

    The Batch API is cost-efficient but can spend several minutes in a queue.
    Interactive uploads use this bounded parallel path instead; the caller can
    fall back to Batch if the online request is unavailable.
    """
    from google import genai
    from google.genai import types

    quality = (quality or TRANSCRIPTION_QUALITY or "fast").strip().lower()
    requested_model = (model_override or GEMINI_MODEL or BATCH_FALLBACK_MODEL).strip()
    prompt_base = build_transcription_prompt(SPEAKER_ID_MODE, quality, chunked=True).strip()

    def one(index_uri: tuple[int, str]) -> tuple[str, str, dict]:
        index, uri = index_uri
        item = inspect_audio_uri(uri, index)
        request_id = item.transcript_id
        mime = get_mime_type(uri)
        client = genai.Client(
            vertexai=True,
            project=PROJECT_ID,
            location=LOCATION,
            http_options=types.HttpOptions(api_version="v1beta1"),
        )
        response = client.models.generate_content(
            model=requested_model,
            contents=[types.Content(
                role="user",
                parts=[
                    types.Part.from_uri(file_uri=uri, mime_type=mime),
                    types.Part.from_text(text=prompt_base),
                ],
            )],
            config=types.GenerateContentConfig(
                temperature=0.0,
                top_p=TRANSCRIPTION_TOP_P,
                max_output_tokens=TRANSCRIPTION_MAX_OUTPUT_TOKENS,
            ),
        )
        text = (getattr(response, "text", "") or "").strip()
        if not text:
            raise RuntimeError(f"Online transcription returned no text for {request_id}")
        usage = normalize_usage_metadata(getattr(response, "usage_metadata", None))
        return request_id, text, usage

    results: dict[str, str] = {}
    indexed_uris = [(index, uri) for index, uri in enumerate(audio_uris) if not is_skipped_audio_uri(uri)]
    if not indexed_uris:
        return results
    worker_count = min(ONLINE_TRANSCRIPTION_MAX_WORKERS, len(indexed_uris))
    print(f"[online] Transcribing {len(indexed_uris)} audio chunk(s) with {worker_count} worker(s)")
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="online-transcription") as executor:
        futures = [executor.submit(one, item) for item in indexed_uris]
        for future in as_completed(futures):
            request_id, text, usage = future.result()
            results[request_id] = text
            if usage:
                results[f"{request_id}__usage"] = usage
    return results


def generate_text_requests_online(
    requests: list[tuple[str, str]],
    model_override: str | None = None,
) -> dict[str, str]:
    """Run proceeding/translation text requests concurrently."""
    from google import genai
    from google.genai import types

    requested_model = (model_override or GEMINI_MODEL or BATCH_FALLBACK_MODEL).strip()

    def one(item: tuple[str, str]) -> tuple[str, str, dict[str, int]]:
        request_id, prompt = item
        client = genai.Client(
            vertexai=True,
            project=PROJECT_ID,
            location=LOCATION,
            http_options=types.HttpOptions(api_version="v1beta1"),
        )
        response = client.models.generate_content(
            model=requested_model,
            contents=[types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            )],
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=65535,
            ),
        )
        text = (getattr(response, "text", "") or "").strip()
        if not text:
            raise RuntimeError(f"Online text generation returned no text for {request_id}")
        return request_id, text, normalize_usage_metadata(getattr(response, "usage_metadata", None))

    if not requests:
        return {}
    worker_count = min(ONLINE_POST_PROCESS_MAX_WORKERS, len(requests))
    print(f"[online] Generating {len(requests)} post-processing request(s) with {worker_count} worker(s)")
    results: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="online-post-process") as executor:
        futures = [executor.submit(one, item) for item in requests]
        for future in as_completed(futures):
            request_id, text, usage = future.result()
            results[request_id] = text
            if usage:
                results[f"{request_id}__usage"] = usage
    return results


def build_transcript_audit_jsonl(
    audio_uris: list,
    transcripts: dict,
    jsonl_local_path: str,
    quality: str | None = None,
) -> int:
    quality = (quality or TRANSCRIPTION_QUALITY or "accurate").strip().lower()
    system_instruction = _literal_system_instruction()
    gen_config = _deterministic_audio_generation_config(AUDIT_MAX_OUTPUT_TOKENS, top_p=AUDIT_TOP_P)
    entries_written = 0

    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for idx, uri in enumerate(audio_uris):
            if is_skipped_audio_uri(uri):
                continue
            mime = get_mime_type(uri)
            filename_stem = uri.split("/")[-1].rsplit(".", 1)[0]
            transcript_key = f"{idx}|{filename_stem}|transcript"
            draft_transcript = (transcripts.get(transcript_key, "") or "").strip()

            if not draft_transcript:
                print(f"  No draft transcript found for {filename_stem} - skipping coverage audit")
                continue

            file_part = {"fileData": {"fileUri": uri, "mimeType": mime}}
            prompt_text = build_transcript_coverage_audit_prompt(draft_transcript)
            entry = {
                "id": transcript_key,
                "request": {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [file_part, {"text": prompt_text}],
                        }
                    ],
                    "systemInstruction": system_instruction,
                    "generationConfig": gen_config,
                },
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_written += 1

    if entries_written:
        print(f"  OK Transcript coverage audit batch input created: {jsonl_local_path}")
    else:
        print("  No transcript coverage audit entries were created")
    return entries_written


def build_transcript_repair_jsonl(
    repair_items: list[tuple[int, str, str]],
    jsonl_local_path: str,
) -> int:
    system_instruction = _literal_system_instruction()
    gen_config = _deterministic_audio_generation_config(AUDIT_MAX_OUTPUT_TOKENS, top_p=AUDIT_TOP_P)
    entries_written = 0

    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for idx, uri, draft_transcript in repair_items:
            if is_skipped_audio_uri(uri):
                continue
            draft = (draft_transcript or "").strip()
            if not draft:
                continue

            mime = get_mime_type(uri)
            filename_stem = uri.split("/")[-1].rsplit(".", 1)[0]
            request_id = f"{idx}|{filename_stem}|transcript"
            file_part = {"fileData": {"fileUri": uri, "mimeType": mime}}
            prompt_text = build_transcript_repetition_repair_prompt(draft)
            entry = {
                "id": request_id,
                "request": {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [file_part, {"text": prompt_text}],
                        }
                    ],
                    "systemInstruction": system_instruction,
                    "generationConfig": gen_config,
                },
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_written += 1

    if entries_written:
        print(f"  OK Transcript repetition repair batch input created: {jsonl_local_path}")
    else:
        print("  No transcript repetition repair entries were created")
    return entries_written


def build_text_jsonl(
    audio_uris: list,
    transcripts: dict,
    translate_langs: list,
    include_summary: bool,
    jsonl_local_path: str,
):
    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for idx, uri in enumerate(audio_uris):
            filename_stem = uri.split("/")[-1].rsplit(".", 1)[0]
            transcript_key = f"{idx}|{filename_stem}|transcript"
            transcript_text = transcripts.get(transcript_key, "")
            gen_config = {"temperature": 0.1, "maxOutputTokens": 65535}

            if not transcript_text:
                print(f"  ⚠️  No transcript found for {filename_stem} — skipping text jobs")
                continue

            for lang in translate_langs:
                request_id = f"{idx}|{filename_stem}|translate_{lang}"
                prompt = TRANSLATION_PROMPT[lang].strip()
                full_text = f"{prompt}\n\n{transcript_text}"
                entry = {
                    "id": request_id,
                    "request": {
                        "contents": [{
                            "role": "user",
                            "parts": [{"text": full_text}]
                        }],
                        "generationConfig": gen_config
                    }
                }
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

            if include_summary:
                request_id = f"{idx}|{filename_stem}|summary"
                full_text = f"{SUMMARY_PROMPT.strip()}\n\n{transcript_text}"
                entry = {
                    "id": request_id,
                    "request": {
                        "contents": [{
                            "role": "user",
                            "parts": [{"text": full_text}]
                        }],
                        "generationConfig": gen_config
                    }
                }
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    print(f"  ✅ Translation/summary batch input created: {jsonl_local_path}")


def submit_batch_job(input_gcs_uri: str, output_gcs_prefix: str, model_override: str | None = None):
    from google import genai
    from google.genai import errors as genai_errors

    client = genai.Client(
        vertexai=True,
        project=PROJECT_ID,
        location=LOCATION,
        # v1beta1 is required for model listing in this project/region and has
        # the most complete publisher-model surface.
        http_options=HttpOptions(api_version="v1beta1"),
    )

    requested_model = (model_override or GEMINI_MODEL or "").strip()

    print("\n  Submitting batch job to Vertex AI...")
    print(f"  Model  : {requested_model}")
    print(f"  Input  : {input_gcs_uri}")
    print(f"  Output : {output_gcs_prefix}")

    model_candidates: list[str] = []

    def add_candidate(model_name: str) -> None:
        model_name = (model_name or "").strip()
        if not model_name:
            return
        if model_name not in model_candidates:
            model_candidates.append(model_name)
        normalized = _normalize_vertex_model_name(model_name)
        if normalized and normalized not in model_candidates:
            model_candidates.append(normalized)

    if model_override:
        # API requests choose their preferred model intentionally, then use the
        # configured list as a compatibility fallback for regional batch support.
        add_candidate(requested_model)
        for m in BATCH_MODEL_CANDIDATES:
            add_candidate(m)
    elif BATCH_MODEL_CANDIDATES:
        for m in BATCH_MODEL_CANDIDATES:
            add_candidate(m)
    else:
        add_candidate(requested_model)

    # Fallback model: used when a configured default isn't supported by batches.
    add_candidate(BATCH_FALLBACK_MODEL or "gemini-3.8-flash")

    job = None
    used_model: str | None = None
    last_err: Exception | None = None

    for m in model_candidates or [requested_model]:
        try:
            job = client.batches.create(
                model=m,
                src=input_gcs_uri,
                config=CreateBatchJobConfig(dest=output_gcs_prefix),
            )
            used_model = m
            break
        except genai_errors.ClientError as e:
            last_err = e
            msg = str(getattr(e, "message", "")) or str(e)
            if "does not exist" in msg.lower() or "not_found" in msg.lower():
                continue
            raise

    if job is None:
        print("\n  Failed to submit batch job with the configured model(s).")
        # Best-effort hint: list Gemini publisher models visible in this region.
        try:
            import itertools

            gemini_models: list[str] = []
            for model_obj in itertools.islice(client.models.list(), 5000):
                name = getattr(model_obj, "name", "")
                if "gemini" in name.lower():
                    gemini_models.append(name)
            if gemini_models:
                print("  Gemini models available in this project/region include:")
                for name in gemini_models[:30]:
                    print(f"   - {name}")
        except Exception:
            pass

        if last_err is not None:
            raise last_err
        raise RuntimeError("Batch job submission failed (unknown error).")

    if used_model and requested_model and used_model != requested_model:
        print(f"  Using model: {used_model} (requested: {requested_model})")

    print("\n  OK Job submitted!")
    print(f"  Job name  : {job.name}")
    print(f"  Job state : {job.state}")

    return job, client



def wait_for_batch_job(job, client) -> bool:
    print("\n  ⏳ Waiting for Google to process all files...")
    print(f"     (Checking every {BATCH_JOB_POLL_INTERVAL_SECONDS} seconds — this may take a while for long audio)\n")

    start_time = time.time()

    while job.state not in (JobState.JOB_STATE_SUCCEEDED, JobState.JOB_STATE_FAILED, JobState.JOB_STATE_CANCELLED):
        elapsed = int(time.time() - start_time)
        minutes = elapsed // 60
        seconds = elapsed % 60
        print(f"     [{minutes:02d}:{seconds:02d}] Status: {job.state.name} — still processing...")
        time.sleep(BATCH_JOB_POLL_INTERVAL_SECONDS)

        for attempt in range(5):
            try:
                job = client.batches.get(name=job.name)
                break
            except Exception as e:
                if attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"     ⚠️  Network error polling status (attempt {attempt+1}/5) — retrying in {wait}s...")
                    time.sleep(wait)
                else:
                    print(f"     ❌ Failed to get job status after 5 attempts: {e}")
                    print(f"     💡 Job name: {job.name}")
                    raise

    elapsed = int(time.time() - start_time)
    minutes = elapsed // 60
    seconds = elapsed % 60

    if job.state.name == "JOB_STATE_SUCCEEDED":
        print(f"\n  ✅ All done! Completed in {minutes}m {seconds}s")
        return True, job

    print(f"\n  ❌ Job failed after {minutes}m {seconds}s")
    print(f"  Error: {job.error}")
    return False, job

def build_proceeding_chunks_jsonl(
    transcript_chunks: list[str],
    jsonl_local_path: str,
) -> int:
    """
    One JSONL entry per transcript chunk.
    Vertex AI processes all chunks in parallel in one batch job.
    """
    from .prompts import SUMMARY_PROMPT

    gen_config = {"temperature": 0.1, "maxOutputTokens": 65535}
    entries_written = 0

    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for idx, chunk_text in enumerate(transcript_chunks):
            entry = {
                "id": f"proceeding_chunk_{idx}",
                "request": {
                    "contents": [{
                        "role": "user",
                        "parts": [{"text": f"{SUMMARY_PROMPT.strip()}\n\n{chunk_text}"}],
                    }],
                    "generationConfig": gen_config,
                },
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            entries_written += 1

    print(f"  OK Proceeding JSONL: {entries_written} chunk(s) → {jsonl_local_path}")
    return entries_written

def build_translation_chunks_jsonl(
    lang_chunks: dict[str, list[str]], 
    jsonl_local_path: str,
) -> int:
    """
    One JSONL entry per chunk per language.
    Each language gets its own chunk list (different sizes).
    """
    from .prompts import TRANSLATION_PROMPT

    gen_config = {"temperature": 0.1, "maxOutputTokens": 65535}
    entries_written = 0

    with open(jsonl_local_path, "w", encoding="utf-8") as f:
        for lang, chunks in lang_chunks.items():
            for chunk_idx, chunk_text in enumerate(chunks):
                prompt = TRANSLATION_PROMPT[lang].strip()
                full_text = f"{prompt}\n\n{chunk_text}"
                entry = {
                    "id": f"translation_chunk_{chunk_idx}_{lang}",
                    "request": {
                        "contents": [{
                            "role": "user",
                            "parts": [{"text": full_text}],
                        }],
                        "generationConfig": gen_config,
                    },
                }
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
                entries_written += 1

    total = sum(len(c) for c in lang_chunks.values())
    print(f"  OK Translation JSONL: {entries_written} entries "
          f"({len(lang_chunks)} languages · {total} total chunks) "
          f"→ {jsonl_local_path}")
    return entries_written
