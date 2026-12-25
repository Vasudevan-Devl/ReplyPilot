# Deployment & Operations Guide

## 1. Local Development (XAMPP MariaDB / MySQL)
1. Start MySQL in `D:\xampp\xampp-control.exe`.
2. Copy `.env.example` to `.env` (or `backend/.env`) and set `DATABASE_URL`, `SECRET_KEY` (40+ chars), `ORIGIN`, `GEMINI_API_KEY`, `GENERATION_MODEL`, `EMBEDDING_MODEL`, `QDRANT_URL`, `QDRANT_API_KEY`.
3. Run migrations:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
4. Start the API and background worker in separate terminals:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
   .\.venv\Scripts\python.exe -m backend.app.worker
   ```

## 2. Docker Compose Production Stack
1. Populate `.env` from `.env.example` with production secrets (`SECRET_KEY`, `ORIGIN=https://your-domain`, `GEMINI_API_KEY`, `META_APP_ID`, `META_APP_SECRET`, `RAZORPAY_*` or `CASHFREE_*`).
2. Export distinct MYSQL_PASSWORD and MYSQL_ROOT_PASSWORD values in the deployment shell before running Compose. Use long random URL-safe passwords because the application password appears in a connection URL. Keep these two variables out of the application env files. For an existing MySQL volume, supply its current passwords.
3. Use Docker Compose with optional env file support. The API and worker read the root .env followed by backend/.env at runtime. Both containers map an empty or loopback Qdrant URL to the internal Qdrant service and retain a configured cloud URL. Keep the key and URL paired. Use separate staging and production databases and vector collections.
4. Launch MySQL 8, Redis, Qdrant, FastAPI API (with `alembic upgrade head`), and background worker:
   ```bash
   docker compose config --quiet
   docker compose up -d --build
   ```
5. Place a TLS-terminating reverse proxy (Nginx / Caddy / Cloudflare) in front of port `8000` with WebSocket upgrade support (`Upgrade` / `Connection` headers for `/api/v1/events`).

## 3. Super Admin Promotion
Promote an existing registered user to platform Super Admin via CLI (never exposed via HTTP):
```powershell
.\.venv\Scripts\python.exe -m backend.app.admin_cli promote admin@example.com
```
Open `/admin/` or `#admin` after signing in.

## 4. External Webhooks & Credentials
- **Meta WhatsApp Cloud API**: Set `META_APP_ID`, `META_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_CONFIG_ID` (optional for Embedded Signup). Point Meta webhook callback URL to `https://YOUR_DOMAIN/webhooks/whatsapp` and subscribe to `messages`.
- **Meta Instagram Messaging**: Set `META_APP_ID`, `META_APP_SECRET`, `INSTAGRAM_VERIFY_TOKEN`. Point Instagram webhook callback URL to `https://YOUR_DOMAIN/webhooks/instagram` and subscribe to `messages`. Requires an Instagram Professional (Business/Creator) account.
- **Billing (Razorpay or Cashfree)**: Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` (or `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_ENV`). Point gateway webhook to `https://YOUR_DOMAIN/api/v1/billing/webhook`.
- **SMTP Email**: Configure `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` for STARTTLS on port 587.

## 5. Backups & Restoration
Regularly back up `replypilot_db` and Qdrant snapshots:
```bash
mysqldump -u replypilot -p replypilot_db > replypilot_backup.sql
```
Test restoration into a staging database before relying on backups.

## 6. Phase 13 release checks

- Apply the additive migration ca102eab1391 before accepting new enquiries. Restart the API and worker after updating the code.
- Test both payment success and failure with sandbox credentials and a reachable HTTPS callback. Use a dedicated Razorpay webhook secret. Check that an authorization alone leaves the order unpaid. Confirm that signed capture activates the plan exactly once, the invoice amount is correct and duplicate events leave the period unchanged. Cashfree uses the owner's 10-digit billing phone and hosted checkout. Its signed successful payment webhook activates the plan.
- Validate each Meta channel on an eligible plan using authorized test recipients. Confirm inbound delivery, manual takeover, outbound receipt, AI resume and delivery status. A downgrade must block paid connections and replies. Keep disconnect available.
- Verify the public form appears in Super Admin under Support Tickets. Website enquiries contain customer contact details. Restrict administrative access and apply your retention policy.
- Run the XAMPP restore rehearsal with the project Python environment using python -m backend.tests.restore_drill. It reads only the local replypilot_db schema and uses two disposable databases plus one synthetic record. The script uses the local setup admin credentials and requires create and drop privileges on its temporary databases. It does not create a production backup. Restore a real encrypted backup and a corresponding Qdrant snapshot in isolated staging before production use.
- The live inbox check uses a disposable business, a test plan assignment, real Gemini calls and an isolated Qdrant collection. Run it on a development system with the ordinary worker paused so the test owns its queued job.
