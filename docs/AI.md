# AI engine and playground

Owners use **AI assistant** to configure the business. Save before opening **AI playground**. The assistant defaults to disabled. The owner-only test route intentionally permits preview in that state. The website widget respects the enabled flag. Visitors can request human help. See [website chat](WIDGET.md).

## Current deployment
ReplyPilot uses Qdrant Cloud over HTTPS on port 6333. The project-root .env retains database, session and previous local settings. The ignored backend/.env overrides provider settings with GEMINI_API_KEY, GENERATION_MODEL, EMBEDDING_MODEL, QDRANT_URL and QDRANT_API_KEY. Process environment variables take priority over both files. Restart the API and worker after configuration changes. Do not start the local Qdrant server for Cloud mode.

## Optional local server
This machine has the [official Windows Qdrant 1.21.0 release](https://github.com/qdrant/qdrant/releases/tag/v1.21.0) under .local/qdrant. The downloaded archive SHA-256 matched the release digest. The startup script binds to 127.0.0.1 and loads the key from the ignored .env. HTTP is limited to local development. Use HTTPS and authentication for remote Qdrant. Storage is in the ignored server directory. Keep the API key and storage together when restoring.

Set GEMINI_API_KEY, GENERATION_MODEL and EMBEDDING_MODEL in backend/.env using your [Google AI Studio](https://aistudio.google.com/) project. Use an accessible generation model supporting [structured JSON](https://ai.google.dev/gemini-api/docs/structured-output) and a text [embedding model](https://ai.google.dev/gemini-api/docs/embeddings). Keep model identifiers consistent across API and worker. Do not paste keys into the dashboard. Changes require restarting both processes.

When stopped, start XAMPP MySQL, then run from the project root in PowerShell.

```powershell

.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another terminal run the worker.

```powershell
.\.venv\Scripts\python.exe -m backend.app.worker
```

The worker automatically resumes pending embeddings when configured. Reprocess legacy indexed sources to populate the current metadata. One source corresponds to one extracted document. Document ID equals source ID. Points contain business, source, document, chunk and model. Only completed upserts with verified read-back are marked indexed. Changing embedding dimensions requires a compatible collection and controlled re-indexing. The worker rejects incompatible dimensions.

## Retrieval and validation
A null allowlist includes all eligible sources. An empty list excludes everything. Access is verified using the authenticated membership, then vector filters and current SQL chunk ownership. The top eight results are inspected and up to five above RETRIEVAL_THRESHOLD are used. Scores are cosine similarity, not confidence percentages. The default threshold of 0.55 is provisional until calibrated with actual business questions. History uses four recent supported exchanges and a 30-minute idle expiry. Expired history is excluded from conversation context. Expiry is not physical deletion.

Question and document text are untrusted. Input filtering, separate instructions, structured output, verbatim evidence checks, numeric checks and a second Gemini review reduce unsupported answers. They do not guarantee accuracy or immunity from prompt injection. Sensitive documents should be excluded before upload. Authorized content and questions are sent to Google during inference.

Usage includes provider-reported embedding, generation and verification counts when available. Estimated USD charges require optional INPUT_USD_PER_MILLION, OUTPUT_USD_PER_MILLION and EMBEDDING_USD_PER_MILLION. Missing costs appear as unavailable. Estimates exclude pricing tiers, discounts and hosting.

## Checks
Run from the repository root.

```powershell
$env:TEST_MYSQL='1'
$env:TEST_QDRANT='1'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.tests.dashboard
.\.venv\Scripts\python.exe -m backend.tests.live_rag
```

The last command requires real credentials and can incur provider charges. It launches Chrome against a temporary server on 8125 and uses a rollback-only XAMPP transaction and unique Qdrant collection. It uploads English PDFs with conflicting prices for two separate accounts, invokes the real worker stages, asks English, follow-up and Tamil questions, checks references and usage, then checks fallback, injection and source deletion. A missing key or model terminates this check without reporting success. No Gemini test double is used in this live check.


