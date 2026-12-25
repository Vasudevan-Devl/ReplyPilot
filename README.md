# ReplyPilot

**Your Business. Your Knowledge. Your AI.**

Multi-tenant AI-powered omnichannel customer support SaaS built with FastAPI, MySQL 8 / MariaDB, Qdrant, Google Gemini, Redis, Bootstrap 5, Chart.js, and WebSockets.

## Startup on this machine (XAMPP MySQL)
Start MySQL in `D:\xampp\xampp-control.exe` if stopped. In PowerShell run from the repository root:

```powershell
Set-Location 'D:\Website Project\replypilot'

.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Run the background worker in a second terminal from the same directory:

```powershell
.\.venv\Scripts\python.exe -m backend.app.worker
```

Open [the application](http://127.0.0.1:8000/), [Platform Super Admin Login](http://127.0.0.1:8000/admin/login), [Super Admin panel](http://127.0.0.1:8000/admin/), or [Swagger API docs](http://127.0.0.1:8000/docs).

To provision an independent Platform Super Admin account:

```powershell
.\.venv\Scripts\python.exe -m backend.app.admin_cli create admin@example.com --name "Platform Owner" --password "your-strong-password" --role owner
```

## Fresh development setup
For a new installation use Python 3.12+ and Chrome. Run these once before startup with an empty MySQL/XAMPP server:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe setup_db.py
```

Configure `.env` (or `backend/.env`) from `.env.example` with `SECRET_KEY`, `DATABASE_URL`, `GEMINI_API_KEY`, `GENERATION_MODEL`, `EMBEDDING_MODEL`, `QDRANT_URL`, `QDRANT_API_KEY`, and optional Meta/Razorpay/Cashfree/SMTP credentials.

## Testing & verification
Run the full automated pytest suite:

```powershell
$env:TEST_MYSQL='1'
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

To also verify live Qdrant Cloud operations:

```powershell
$env:TEST_MYSQL='1'; $env:TEST_QDRANT='1'
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

Live end-to-end Chrome suites (require running MySQL, Gemini, Qdrant Cloud, and Chrome):
- `.\.venv\Scripts\python.exe -m backend.tests.knowledge_browser`
- `.\.venv\Scripts\python.exe -m backend.tests.live_rag`
- `.\.venv\Scripts\python.exe -m backend.tests.live_widget`
- `.\.venv\Scripts\python.exe -m backend.tests.live_inbox`

See [progress](docs/PROGRESS.md), [API](docs/API.md), [database](docs/DATABASE.md), [widget guide](docs/WIDGET.md), [AI setup](docs/AI.md), and [deployment guide](docs/DEPLOYMENT.md).
