# Phase 1 · Foundation
Created backend/app/{config,database,models,auth,businesses,main}.py, backend/tests/test_{api,mysql}.py, setup_db.py, requirements, environment template, Git exclusions and project docs. Updated Alembic's generated env.py to use settings and metadata. Applied 278e0383d814 to XAMPP MariaDB 10.11.20. Alembic check reported no drift.

Auth routes include register, login, refresh, logout, me, forgot-password, reset-password, request-verification and verify-email. Business routes support create, list, detail, edit, soft deletion and listing members. See API.md. Six pytest tests passed including XAMPP and OpenAPI. SMTP transport, MySQL 8 and Postman were not tested. No SMTP credentials configured. Account lifecycle and team management remain incomplete. Run commands are in README.md.

## Phase 2 · Browser dashboard
Created frontend/index.html, css/app.css, js/app.js, local vendor assets and backend/tests/dashboard.py. Auth forms, onboarding, business switching, profile, team, role-based navigation and session recovery use the Phase 1 endpoints. No migration was needed. Chrome passed at 1380, 820 and 390 pixels, including independent accounts, injected selection, permission, form and server errors, refresh and expiration. No external credentials required for these checks. See README.md for commands.

## Phase 3 · Knowledge base
Created frontend/js/knowledge.js and backend/app/{knowledge,knowledge_models,extraction,vectors,worker}.py. Added test_knowledge.py, test_vectors.py and knowledge_browser.py. Updated dashboard navigation, multipart handling, config, migrations, styles and documentation. Applied a6d6a7961705 and 1933a2672f62. See API.md for eight knowledge operations and README.md for commands.

12 pytest tests passed including the original nine, plus both standalone browser suites. Two Chrome sessions verified isolated business and source permissions. Actual browser uploads covered PDF, DOCX, TXT and CSV, duplicate, invalid, oversize, preview, reprocess and deletion. A worker process exited after chunk flush before commit. All four pending jobs recovered via the regular worker entry point on MariaDB. Three injected timeouts exhausted retries. Dashboard Retry fetched example.com over HTTPS. Temporary test tenants were removed. Alembic check passed.

Memory-only Qdrant with deterministic test vectors verified completion checks, tenant-filtered cleanup, disconnected deletion protection and partial batch cleanup. Gemini and an external Qdrant deployment were not tested. Configuration is listed in DEPLOYMENT.md. No production release or hosted deployment has been performed.

## Phase 4 · AI engine
Added backend/app/{ai,ai_models,gemini,rag}.py, frontend/js/assistant.js, tests/test_ai.py, tests/live_rag.py, start-qdrant.ps1 and AI.md. Updated API registration, settings, worker, vector operations, knowledge schema, environment template, dashboard navigation, styles, tests and migration metadata. Applied 84b862a55c4e and verified head.

19 pytest checks passed with TEST_MYSQL and TEST_QDRANT, including all 12 previous checks. Both standalone Chrome suites passed. Real Qdrant operations used numeric diagnostic points. Other tests include error and usage fixtures and in-memory vector tests. HTTP API-key warning applies to the loopback-only development endpoint. No live Gemini result was obtained. The opt-in acceptance command stopped because GEMINI_API_KEY, GENERATION_MODEL and EMBEDDING_MODEL were missing. See AI.md for commands and limitations.

## Phase 4 live follow-up
See [live integration results](LIVE_RESULTS.md) for the Cloud configuration, PDF and bilingual tests, earlier provider errors and cleanup. This supersedes the original missing-key status.

## Phase 5 · Website chatbot
Added website_widgets, conversations and messages in f7acf0fdfc51. Alembic check found no drift. Added backend/app/widget.py and widget_models.py, frontend/widget.js, frontend/js/website.js, the examples/store website, tests/test_widget.py and tests/live_widget.py. Updated API routing, shared AI authorization checks, frontend navigation, styling and documentation. Provider settings remain in the ignored environment files.

All 22 pytest tests passed. The dashboard, knowledge recovery, live bilingual playground and external storefront Chrome suites passed sequentially. On the separate localhost:8126 origin the widget loaded a dashboard-generated snippet, used an isolated visitor session and retrieved a PDF via Gemini and Qdrant Cloud. The two answers stated INR 749 and 18 months. The final run recorded generation and verification totals of 266 and 186 tokens for price, 311 and 211 for warranty. The embedding provider did not report totals. Reload preserved history and helpful feedback. A human request with optional contact details appeared in the dashboard and a manual reply reached the mobile-sized browser. The alternative 127.0.0.1 origin received 403. Temporary collections were removed and QA database writes rolled back. See WIDGET.md for launch commands and limits. Public DNS and public HTTPS deployment were outside the local verification.

## Phase 6 · Team Inbox
Verified and completed `backend/app/inbox.py`, `backend/app/inbox_models.py`, `backend/app/realtime.py`, `frontend/js/inbox.js`, `frontend/css/inbox.css`, `backend/tests/test_inbox.py`, and `backend/tests/live_inbox.py` with migrations `a902cc9fc789`, `53642cdb0065`, and `a6a91cced9d2` (`alembic check` clean). Added the `assigned` filter option in the inbox UI and fixed the mobile (`390px`) back-to-list navigation check in `live_inbox.py`.

All 27 pytest checks (`TEST_MYSQL=1` and `TEST_QDRANT=1`, including 5 Phase 6 tests covering inbox CRUD, agent permissions, mid-generation takeover cancellation, WebSockets, and one-time agent invitations/removal) passed. The live three-party Chrome suite (`backend.tests.live_inbox`) passed end-to-end across owner, invited agent, and storefront visitor (WebSocket live updates, typing indicators, assignment, contact updates, private notes, takeover pausing AI, manual reply, resume AI with Gemini/Qdrant RAG, close/reopen, contacts directory, and responsive `820px`/`390px` layouts). Temporary QA records and Qdrant collections were cleaned up.

## Phase 7 · WhatsApp Business Integration
Added `backend/app/crypto.py`, `backend/app/channel_models.py`, `backend/app/integrations/whatsapp.py`, `backend/app/channels.py`, `frontend/js/channels.js`, and `backend/tests/test_whatsapp.py` with migration `43810c651d31`. Updated `widget_models.py`, `inbox.py`, `widget.py`, `main.py`, `config.py`, `.env.example`, `frontend/js/app.js`, and `frontend/js/inbox.js`.

Implemented encrypted credential storage (Fernet), Meta Graph API phone verification & OAuth code exchange, cross-tenant phone number collision protection, `GET/POST /webhooks/whatsapp` handshake and HMAC-SHA256 signature verification, webhook deduplication (`webhook_events`), delivery status updates (`sent`, `delivered`, `read`, `failed`), 24-hour customer service window enforcement with approved template fallback, AI RAG replies, and human takeover. Live Meta Graph API / Cloud API delivery remains unverified until `META_APP_ID`, `META_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, and a Meta WhatsApp Business Account token are configured.

## Phase 8 · Instagram Messaging Integration
Added `backend/app/integrations/instagram.py` and `backend/tests/test_instagram.py`, and extended `backend/app/channels.py`, `backend/app/inbox.py`, `frontend/js/channels.js`, `frontend/js/inbox.js`, and `frontend/js/app.js`.

Implemented Instagram Professional account verification (rejecting personal accounts), Meta OAuth URL generation, encrypted credential storage, `GET/POST /webhooks/instagram` handshake and HMAC-SHA256 signature verification, echo filtering, webhook deduplication, read watermark status updates, 24-hour Instagram messaging window enforcement, AI RAG replies, and human takeover. Live Meta Instagram Messaging API delivery remains unverified until `META_APP_ID`, `META_APP_SECRET`, `INSTAGRAM_VERIFY_TOKEN`, and a Professional account token are configured.

Also improved `backend/app/extraction.py` to skip broken secondary crawled sub-links (`404`/non-HTML) without discarding valid homepage content, and updated `backend/app/vectors.py` with a 30s Qdrant timeout and one-shot client cache reset retry on transient Qdrant Cloud errors.

## Phase 9 · CRM, Analytics, Unanswered Questions & Notifications
Added `backend/app/crm_models.py`, `backend/app/crm.py`, `backend/app/analytics.py`, `backend/app/notifications.py`, `frontend/js/crm.js`, `frontend/js/analytics.js`, `frontend/js/notifications.js`, and `backend/tests/test_crm_analytics.py` with migration `a2767c899793`. Integrated lead extraction, unanswered question capture, and in-app notifications into `widget.py`, `channels.py`, `worker.py`, `inbox.js`, and `app.js`. All 32 pytest checks (`TEST_MYSQL=1`, 1 Qdrant Cloud test skipped without `TEST_QDRANT=1`) passed.

## Phase 10 · Subscription & Billing
Added `backend/app/billing_models.py`, `backend/app/integrations/payments.py`, `backend/app/billing.py`, `frontend/js/billing.js`, and `backend/tests/test_billing.py` with migration `5a468b3415e5`. Implemented configurable DB-backed plans (`free`, `growth`, `business`, `agency`), Razorpay & Cashfree order creation, HMAC signature verification on checkout and webhooks, webhook deduplication, 3-day grace period / expiry transitions, monthly AI reply quota enforcement across Website/WhatsApp/Instagram channels, printable invoices, and clear unconfigured gateway status when credentials are absent. Live Razorpay/Cashfree API order creation remains unverified until gateway keys are supplied. All 34 pytest checks (`TEST_MYSQL=1`, 1 skipped) passed.

## Phase 11 · Super Admin Panel
Added `backend/app/admin_models.py`, `backend/app/admin.py`, `backend/app/admin_cli.py`, `frontend/admin/index.html`, `frontend/js/admin.js`, and `backend/tests/test_admin.py` with migration `4afb0c961637`. Added `is_super_admin` on `users`, `suspended_at` on `businesses`, `support_tickets`, account profile edit/deactivation/deletion endpoints, business suspension enforcement across dashboard and public channels, configurable plan editing, AI/integration monitoring, audit log viewer, and separate `/admin/` interface. All 35 pytest checks (`TEST_MYSQL=1`, 1 skipped) passed.

## Phase 12 · Public Website, Support UI & Deployment
Added `frontend/js/public.js`, `backend/Dockerfile`, `docker-compose.yml`, `backend/tests/test_phase12_public.py`, `backend/tests/live_phase12.py`, and `#support` tickets UI in `frontend/js/app.js`. Implemented public pages (`#home`, `#features`, `#how`, `#pricing`, `#about`, `#contact`, `#faq`, `#privacy`, `#terms`) and `POST /api/v1/public/contact`. Updated `docs/DEPLOYMENT.md` and `README.md` with Docker Compose, XAMPP, webhook, and backup/restore instructions.

All 37 pytest checks passed (`TEST_MYSQL=1` and `TEST_QDRANT=1`), `alembic check` reported no drift, `live_inbox` passed end-to-end with Gemini + Qdrant Cloud + Chrome, and `live_phase12` passed across all public pages, dashboard modules, `/admin/`, and `390px` mobile layout with zero page errors.

## Phase 13 - Production hardening

Implemented subscription expiry based on the paid period plus three days, verified payment capture and amount checks, provider-specific webhook validation, Cashfree hosted checkout, renewal controls, and a final locked monthly quota check before AI delivery. Two requests can still start generation concurrently. Only one can use the final reply allowance.

Plan enforcement treats the highest eligible owned plan as the owner workspace ceiling. Each workspace has one assistant and one website widget. Billing and channel permissions remain per business. Existing workspaces survive downgrade. Team collaboration, social channels, custom date reports and custom widget logos require the corresponding plan flags. Basic analytics and human website handoff remain available.

Website-only conversation endpoints now exclude social channels. The shared inbox still dispatches to Meta. The worker skips suspended businesses. The inbox drops obsolete connection callbacks on navigation. New website enquiries are stored by migration ca102eab1391 and are available to Super Admin under Support Tickets. Previous email-only audit entries cannot reconstruct historical messages.

The Docker context excludes credentials and copies only required application directories. The worker and API use the same runtime environment and Qdrant addressing. See [deployment instructions](DEPLOYMENT.md) for required database passwords and release checks.

### Verification

- 51 tests passed with TEST_MYSQL and TEST_QDRANT enabled, including all 37 previous cases. Updated paid-feature fixtures and the captured payment payload reflect the new requirements. Alembic detected no drift.
- XAMPP MariaDB delivered and counted one reply when two simultaneous requests competed for one remaining allowance. Generation was synchronized by a test fixture for this check.
- XAMPP restore rehearsal reproduced 39 tables and a synthetic Unicode record. Both disposable databases were removed.
- The first live PDF/widget run encountered a Gemini read timeout. Added timeout handling for the installed SDK transport and a single retry. Subsequent real Gemini and Qdrant runs returned INR 749 and an 18-month warranty. Fixed an inbox navigation error exposed by the first successful conversation and reran with strict page-error assertions. The final desktop, tablet and mobile checks passed with zero browser errors.
- Signed fixture tests covered Razorpay and Cashfree. No gateway credentials or connected Meta channels were available. Docker Compose YAML and environment routing passed local checks. Docker execution, gateway sandbox payments, Meta delivery and production-data disaster recovery remain unverified.

## Phase 14 - Local staging and release readiness

The packaged application runs at http://localhost:8140, with an isolated XAMPP schema, background worker and authenticated Qdrant on loopback. See [staging runbook](STAGING.md). The 81-file release passed the private configuration scan and a fresh migration through ca102eab1391. The Linux Python 3.12 dependency dry run resolved 86 wheels. Docker execution is pending.

All 51 automated tests passed. Chrome checks passed for immediate login, two tenants, team permissions, desktop and mobile pages, account sessions, Super Admin, uploads, failure handling and real worker recovery. The deployed mobile widget returned the PDF price via Gemini, and the inbox received the conversation. A separate Qdrant Cloud and Gemini test verified tenant filtering, English and Tamil citations, fallback and source removal after one transient Gemini 503 retry. The older dashboard role test now selects an eligible team plan before testing non-owner roles.

Staging passed a stop and restart, 25 health requests at five-way concurrency, both local Meta verification challenges and rejection checks. The SQL drill restored 39 tables and a synthetic Unicode row. The separate local Qdrant drill restored a synthetic vector and metadata. Neither drill restored production data.

After the Gmail settings changed, SMTP login succeeded with TLS 1.3 and code 235. This verifies authentication. Public hosting, DNS, HTTPS, live Meta delivery and sandbox payments remain pending.

### Phase 14 public staging

The ngrok tunnel started and passed the live HTTPS tests for secure login cookies, authenticated WebSockets, public registration restrictions, callback URL generation and logout. The Chrome test handled the first-visit notice, signed in, opened the live inbox, uploaded a PDF, confirmed background indexing, verified a Gemini answer of INR 749 against the PDF source, checked the 390-pixel layout and removed the test data.

Both public Meta verification challenges passed with local test requests. Meta delivery remains unverified. Unsigned Meta deliveries returned 503 because the app secret is missing. The billing route rejected an unsigned request with 403. No gateway transaction or customer message was sent. The current endpoint is available in .local/staging/public-url.txt while the tunnel runs. See the staging runbook for stop and restart instructions.
