# Phase 14 staging

The local site is http://localhost:8140. Use localhost consistently for session cookies and WebSocket origin checks. The staging server binds only to this computer. Start XAMPP MariaDB before starting the staging supervisor. The supervisor runs until stopped or the Windows session ends. Use an ordinary new account to explore staging. The QA users are removed after a successful drill.

## Windows commands

Run from the repository root using PowerShell. The serve command packages the current release, migrates the isolated staging database, checks schema drift and starts Qdrant, the API and worker. Leave its terminal open when running interactively. Use a second terminal for status and stop.

~~~powershell
.\.venv\Scripts\python.exe deploy/stage.py serve
.\.venv\Scripts\python.exe deploy/status.py
.\.venv\Scripts\python.exe deploy/check_stage.py
.\.venv\Scripts\python.exe deploy/vector_drill.py
.\.venv\Scripts\python.exe deploy/stage.py stop
~~~

The browser check uses real Gemini calls, two disposable users, a generated PDF and a test storefront on port 8126. The snapshot check creates two standalone throwaway collections. The SQL drill in backend.tests.restore_drill copies schema only and uses a synthetic record. Keep actual encrypted backups separately. Local Qdrant uses a generated API key and HTTP on loopback. Use private networking and TLS for external vector services.

## Private configuration

The staging database, session key, encryption key and Qdrant credentials are generated once in .local/staging/private.json. Keep this file private and retain it across restarts. The staging supervisor reads the existing Gemini settings. External provider settings can be added to .local/staging/integrations.env and take effect on restart. Gmail settings in backend/.env are separate from the staging profile. Copy the four SMTP fields to the private staging file only if email should be enabled on staging. The integration file includes generated webhook verification tokens and a Razorpay webhook secret. Never publish this file, the staging directory, a cloud token, or a database dump.

## Remote deployment gate

- Choose the hosting account, organization, region, budget and HTTPS staging hostname. A managed VM with Docker Compose is one option. Fly.io requires a signed-in CLI, an organization and separate persistent database and vector services or volumes.
- Use the release archive in .local/staging/replypilot.zip. Its SHA-256 is in release.txt. Create a fresh environment on the host. Keep development and staging databases and vector stores separate. Do not share the development Qdrant collection.
- Follow DEPLOYMENT.md. Set ORIGIN to the exact HTTPS origin without a trailing slash. Provide a persistent SQL volume and a dedicated Qdrant instance. Set strong unique runtime secrets, including SECRET_KEY and CREDENTIAL_ENCRYPTION_KEY. Keep session and encryption keys stable across redeploys. Start one API instance and one worker. Real-time notifications currently use in-process listeners. Configure WebSocket upgrades and prevent direct public access to backend and database ports.
- Configure a test payment provider. Razorpay uses RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET. Cashfree uses CASHFREE_APP_ID and CASHFREE_SECRET_KEY with CASHFREE_ENV=sandbox. The callback path is /api/v1/billing/webhook. Verify a captured payment, a failed payment, duplicate notifications and invoice creation.
- Set META_APP_ID and META_APP_SECRET in the host secret store. Use the app's supported Graph version. Configure /webhooks/whatsapp and /webhooks/instagram with matching verification tokens. Use an eligible plan and enter each channel's account IDs and access token in the dashboard. WhatsApp uses a WABA ID and phone number ID. Instagram uses a professional account ID and the linked page ID for this Facebook Graph integration. Use test participants for delivery checks. Receive and reply on each channel, verify delivery receipts and test agent takeover.
- Before release, verify DNS and HTTPS, secure cookies, request size limits, WebSockets, worker recovery, real email delivery, monitoring, and an isolated restore of a matching SQL backup and Qdrant snapshot. Retain the previous release and matching database backup for rollback. Never roll a production schema backwards without a tested migration and recovery plan.


## Phase 14 ngrok testing

Save just the token value after NGROK_AUTHTOKEN= in .local/staging/ngrok.env. Keep it private. This file is excluded from Git and the release archive. The launcher passes the value to the ngrok process through its environment. Stop the tunnel before stopping local staging.

Run these commands from the workspace with the local staging supervisor already running. The serve command stays open. Run the checks and stop command in a second terminal.

    .\.venv\Scripts\python.exe deploy/check_tunnel.py
    .\.venv\Scripts\python.exe deploy/tunnel.py serve
    .\.venv\Scripts\python.exe deploy/check_tunnel.py --live
    .\.venv\Scripts\python.exe deploy/check_public.py
    .\.venv\Scripts\python.exe deploy/tunnel.py stop

The optional check_public.py test runs Chrome, creates a disposable staging user locally, signs in over HTTPS, uploads a synthetic PDF and uses Gemini to check the purchase price and citation. It cleans up the source and test records. The two serve commands keep the site available only while the PC, network, XAMPP and both supervisors are running.

The agent forwards HTTPS to a second API on 127.0.0.1 port 8142. Its local agent interface uses port 4042 with traffic inspection disabled. The public URL appears in .local/staging/public-url.txt while the service is running. The database and worker are shared with the local staging server. Create a test account at http://localhost:8140 and sign in through the public URL. Public signup and the API documentation routes are disabled. Use the public URL for both inbox and widget tests so real-time events reach the same API process. Use synthetic data only. A free ngrok account can show a first-visit browser notice.

Use the HTTPS origin followed by /webhooks/whatsapp, /webhooks/instagram or /api/v1/billing/webhook for the matching provider. Do not distribute localhost links or API tokens. Live provider verification requires the provider accounts and staging secrets described above.
