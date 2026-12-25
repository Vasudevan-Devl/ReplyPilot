# Website chat

## Try the local storefront

Run the API and worker as in README.md. In another terminal from the project root run the storefront when port 8126 is free.

```powershell
.\.venv\Scripts\python.exe examples/store/site.py
```

1. Sign in at http://127.0.0.1:8000/ and select your business. Open Knowledge base, add public-facing information and wait for Indexed.
2. In AI assistant select the sources customers may use, enable AI and save. A disabled assistant routes new messages to humans.
3. Open Website widget as an owner. Enable the launcher, select the local test store, customize it and save.
4. Click Open test store. The independent server on http://localhost:8126 serves only an HTML storefront with the generated script. The public bot ID in the link selects your widget.
5. Open chat and ask about the actual indexed information. The sample storefront supplies no business facts to the model. In Website chats, refresh to see new conversations and click a visitor to reply. A manual reply or help request pauses automatic answers in that thread. New chat starts a different visitor session.

## Install on a public website

Expose ReplyPilot on HTTPS and set ORIGIN to the exact public API origin without a trailing slash. Restart the API and worker. Add the exact HTTPS origin of each allowed website. Set the DNS TXT value at _replypilot.<hostname> to the public bot ID shown by the dashboard. Select Verify DNS and copy the installation script into the page before the closing body tag. A Content Security Policy must permit the script and connections to the API and the widget's inline styling. Test in a browser and refresh installation status. The last request records a configuration fetch, not evidence of a completed conversation.

Only explicitly listed loopback sites are automatically allowed in loopback development. Public DNS verification has not been tested on a customer domain. Origin restrictions guard browser access. They cannot authenticate an arbitrary HTTP client. Public chatbot knowledge should contain only information suitable for customers. Limit access and spending upstream before public deployment. Rate limits are per process, including 12 sends per minute per IP and widget and 120 sends per widget per minute.

## Data flow

The script uses a shadow root, no framework or dashboard cookies. The visitor token is random, stored in the embedding site's local storage when available, and hashed in MariaDB. Other scripts on the same site can access its storage. Tokens are scoped to the widget, website origin and business, expiring after seven days without a visitor message. Conversation records remain in MariaDB after expiry. The UI displays up to 80 recent messages. Team views list the latest 100 active or requested conversations. Human replies use polling, every four seconds after handoff. Storefront visitors never receive raw retrieval records or model credentials.

## Verification

Stop the example store before the test, which starts its own independent server on port 8126. Run browser suites sequentially. The live check requires Chrome, XAMPP, a migrated database, Gemini and Qdrant Cloud. It uses billable provider calls.

```powershell
.\.venv\Scripts\python.exe -m backend.tests.live_widget
```

This test runs the app on 127.0.0.1:8125, loads the dashboard-generated script on localhost:8126, uploads a test PDF and checks both the response and its generation, embedding and verification usage records. It rolls back test database records and removes its temporary vector collection.
