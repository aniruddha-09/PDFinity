# PDFinity

PDFinity is a full-stack PDF tools app. You upload a document, a background job transforms it, and you download the result. The browser UI is a Next.js app. The API is FastAPI. Jobs run on Celery when Redis is up, and the API falls back to running the same task in the request when the broker is down.

The product name in the UI is **PDFinity**. Docker Compose service and volume names use the `pdfusion` prefix.

## Features

- Register, log in, and refresh a JWT session (access token + refresh token)
- Upload PDFs and images, then download or delete them
- Merge, split, compress, rotate, reorder, watermark, and number pages
- Convert images to PDF and PDF pages to PNG/JPEG
- OCR a PDF (ocrmypdf + Tesseract) and summarize one (OpenAI, with an offline extractive fallback)
- Per-user job history on the dashboard
- Expired uploads are deleted by a Celery beat task

## Architecture

```mermaid
flowchart LR
  subgraph client [Browser]
    UI["Next.js UI"]
  end
  subgraph services [Compose services]
    API["FastAPI"]
    Worker["Celery worker"]
    Beat["Celery beat"]
  end
  UI -->|"/api rewrite"| API
  API --> PG[(Postgres)]
  API --> Redis[(Redis)]
  API --> Disk["File storage"]
  API -->|enqueue| Redis
  Redis --> Worker
  Worker --> PG
  Worker --> Disk
  Worker -->|summaries| OpenAI["OpenAI"]
  Beat --> Redis
```

The browser calls same-origin `/api/...`. Next.js rewrites those requests to the API (`BACKEND_URL` inside Compose, `http://backend:8000`). Tool routes save the upload, insert a `processing_jobs` row, and dispatch a Celery task. The worker updates the row and writes the output file. The UI polls `GET /api/jobs/{id}` until the job is `completed` or `failed`.

If `send_task` cannot reach Redis, the API runs that same task function in the request process. Local API tests and the local Playwright run use this path on purpose. The Compose stack runs a real worker.

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | Next.js 14, React 18, Tailwind CSS |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Auth | JWT (python-jose), bcrypt via passlib |
| Jobs | Celery 5, Redis 7, Celery beat |
| Database | PostgreSQL 16 in Compose. SQLite works for tests and a broker-less local API |
| PDF | PyMuPDF, Pillow, Ghostscript, ocrmypdf, Tesseract |
| AI | OpenAI chat completions. A local extractive summary is used when the API call fails |

`bcrypt` is pinned to 4.0.1. passlib 1.7.4 does not hash passwords on bcrypt 4.1+.

## Project layout

```
backend/     FastAPI app, Alembic migrations, pytest suite
frontend/    Next.js app
e2e/         Playwright tests and a sample PDF
docker-compose.yml
```

## Setup

Requires Docker with Compose v2.

```bash
cp .env.example .env
docker compose up --build
```

- App: http://localhost:3000
- API docs: http://localhost:8000/docs
- Health: http://localhost:8000/health

The API creates tables on startup (`create_all`). Alembic is the migration history for the same schema:

```bash
docker compose exec backend alembic upgrade head
```

Compose starts six services: `postgres`, `redis`, `backend`, `celery_worker`, `celery_beat`, and `frontend`.

### Environment

Copy `.env.example`. Values that matter:

| Variable | Role |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Postgres container |
| `DATABASE_URL` | SQLAlchemy URL. Inside Compose the host is `postgres` |
| `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis. Inside Compose the host is `redis` |
| `SECRET_KEY` | JWT signing key. Change it before any shared deployment |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `ALGORITHM` | Token lifetime and algorithm |
| `UPLOAD_DIR`, `PROCESSED_DIR` | Where uploads and outputs are written |
| `FILE_EXPIRY_HOURS` | How long stored files live before beat deletes them |
| `MAX_FILE_SIZE_MB` | Upload limit enforced by `POST /api/files/upload` |
| `ALLOWED_ORIGINS` | CORS list. The UI normally avoids CORS by proxying `/api` |
| `OPENAI_API_KEY`, `AI_PROVIDER` | Summaries. Empty key still returns the offline summary |
| `BACKEND_URL` | URL the Next server uses for `/api` rewrites. Compose sets `http://backend:8000` |
| `NEXT_PUBLIC_API_URL` | Public API origin. The browser client uses relative `/api` URLs |
| `STORAGE_BACKEND` and `R2_*` | Optional Cloudflare R2 settings. The running code stores files on disk |

Do not commit `.env`.

### Run the API without Compose

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

With no env file this uses SQLite (`sqlite:///./pdfusion.db`) and tries Redis on `localhost:6379`. If Redis is down, tool requests still finish via the in-process fallback.

The frontend:

```bash
cd frontend
npm ci
BACKEND_URL=http://127.0.0.1:8000 npm run dev
```

## Tests

API tests call the FastAPI app in-process with pytest and httpx. They build real PDFs with PyMuPDF and assert on status codes, auth rules, and output bytes (page count, rotation, embedded text, ZIP contents, PNG magic). External edges are mocked:

- OpenAI: `chat_complete` is replaced. One test requires the mock summary text, so a silent fallback cannot pass it. Another test raises from the client and checks the offline summary still contains the document text.
- ocrmypdf: `subprocess.run` is replaced. The test checks the command (`ocrmypdf`, `--skip-text`) and a non-zero exit becomes a failed job whose `error_message` includes stderr.

Postgres and Redis are not required. The suite points `DATABASE_URL` at a temporary SQLite file and the broker at a closed port, which exercises the production fallback.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

Playwright covers sign-up, sign-in, a rejected login, the short-password browser check, the anonymous dashboard redirect, and upload → rotate → download → dashboard. Locally it starts the API and `next dev` itself:

```bash
cd frontend && npm ci
cd ../e2e
npm ci
npx playwright install chromium
npm test
```

The API virtualenv must exist at `backend/.venv` (or set `E2E_PYTHON` to another interpreter that can import the app).

Against a running Compose stack:

```bash
cd e2e
E2E_AGAINST_COMPOSE=1 PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000 npm test
```

## Continuous integration

`.github/workflows/ci.yml` runs on pull requests and pushes to `main`:

1. **Backend API tests** — Python 3.12, `pytest` on the runner. No Docker.
2. **Playwright** — `docker compose up --build --wait`, then the same e2e tests against `localhost:3000`. Jobs are processed by the Celery worker. A failed run uploads the Playwright HTML report and the Compose logs.
