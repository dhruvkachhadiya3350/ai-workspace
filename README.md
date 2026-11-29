# AI Workspace — Multi-Model Amazon Bedrock Platform

A full-stack, production-structured multi-model AI chat and document-RAG workspace powered by **Amazon Bedrock**, **Next.js (TypeScript)**, **Python Flask**, **PostgreSQL + pgvector**, **Amazon S3**, and **Amazon Textract**.

Designed as a unified workspace across multiple AI providers (Anthropic, Amazon, Meta, Mistral, DeepSeek, Qwen, Google, NVIDIA, Moonshot AI, MiniMax, Z.AI, xAI, TwelveLabs, Cohere, Writer, OpenAI, and more as available in your AWS region), with dynamic model discovery, capability gating, persistent conversations, document analysis, and vector retrieval.

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Environment Configuration](#environment-configuration)
- [Installation & Setup](#installation--setup)
- [Running Locally](#running-locally)
- [Database Schema](#database-schema)
- [API Endpoints](#api-endpoints)
- [Testing & Verification](#testing--verification)
- [Security & Cost Safeguards](#security--cost-safeguards)
- [Additional Documentation](#additional-documentation)

---

## Key Features

### Multi-Model Amazon Bedrock Integration
- **Dynamic Model & Profile Discovery:** Syncs live catalogs via Bedrock `ListFoundationModels` and `ListInferenceProfiles`.
- **Capability & Inference-Mode Classification:** Distinguishes `ON_DEMAND`, `INFERENCE_PROFILE` (cross-region/system profiles), `PROVISIONED`-only, `SPECIALIZED` (non-chat image/audio/video), `EMBEDDING`, and `LEGACY`/EOL models so unsupported models are never routed to the text-chat endpoint.
- **Adapter Architecture:**
  - `ConverseAdapter` (`Converse` / `ConverseStream`) for unified multi-provider chat and vision models.
  - `SpecializedInvokeAdapter` (`InvokeModel`) fallback for non-Converse text models.
  - `EmbeddingAdapter` (`InvokeModel`) dedicated to RAG vector generation.
- **Interactive Model Registry Modal:** Search by name/ID/provider, filter by provider or capabilities (`Vision`, `Streaming`), enable/disable models, set a default model, and inspect why non-chat or unavailable models are excluded.

### ChatGPT / Claude-Style Workspace UI
- **Persistent Conversations & Projects:** Organize threads under custom Projects, filter history, and search across conversation titles and message bodies.
- **Real-Time SSE Streaming:** Streams token deltas via `fetch` + `ReadableStream` + `AbortController` with instant **Stop Generation** (persisting partial responses cleanly).
- **Rich Message Controls:** Copy full responses, edit previous user messages and resend, regenerate assistant responses, switch models mid-conversation, and auto-generate conversation titles.
- **Markdown & Code Rendering:** Full GitHub Flavored Markdown (`remark-gfm`), tables, blockquotes, and syntax-highlighted code blocks (`rehype-highlight` / `highlight.js`) with one-click code copy.
- **Dark & Light Themes:** Responsive sidebar layout with mobile drawer support and persisted theme preferences.

### Document Management, Vision & RAG
- **Supported Uploads:** `.pdf`, `.docx`, `.txt`, `.csv`, `.xlsx`, `.json`, `.png`, `.jpg`/`.jpeg`, and allowlisted source code files (`.py`, `.js`, `.ts`, `.tsx`, `.jsx`, `.java`, `.go`, `.rs`, `.c`, `.cpp`, `.h`, `.cs`, `.rb`, `.php`, `.sh`, `.sql`, `.html`, `.css`, `.md`, `.yaml`, `.yml`, `.xml`, `.toml`).
- **Pre-Storage Security Validation:** Extension allowlists, configurable file size limits, magic-byte & Pillow image verification, and strict UTF-8 / binary NUL checks (uploaded code is never executed).
- **Private Amazon S3 Storage:** Stores files encrypted (`AES256`) under `{prefix}/{user_id}/{conversation_id}/{attachment_id}_{filename}` with ownership-checked downloads and cleanup on deletion.
- **Extraction & Optional OCR:** Native extraction (`pypdf`, `python-docx`, `openpyxl`, `csv`, `json`), vision image content blocks for vision-capable Bedrock models, and optional **Amazon Textract** (`DetectDocumentText`) OCR fallback for scanned PDFs/images.
- **pgvector Semantic Retrieval:** Overlapping text chunking, Bedrock embeddings, HNSW cosine similarity search scoped strictly to `(user_id, conversation_id)`, balanced multi-document comparison retrieval, and expandable inline source citations.

### Authentication, Security & Usage Tracking
- **Auth & User Isolation:** Argon2id password hashing, HS256 JWT tokens in HTTP-only `SameSite=Lax` cookies (plus `Authorization: Bearer` support), and strict `user_id` ownership checks across conversations, projects, attachments, RAG chunks, and logs.
- **Prompt Injection Defense:** Untrusted document snippets are enclosed in `<document_context>` delimiters with system-level data-only guardrails.
- **Rate Limiting & Validation:** `Flask-Limiter` rate limits across auth, chat, and upload routes, plus Pydantic v2 request validation.
- **Usage & Cost Tracking:** Records exact Bedrock `inputTokens` and `outputTokens`, operation types (`chat`, `title`, `embedding`, `ocr`), request status, and latency. Estimated cost is calculated only when pricing metadata is explicitly configured via `PRICING_CATALOG_PATH`—otherwise `Unavailable` is shown honestly.

---

## Architecture

```text
+-------------------------------------------------------------------+
|              Next.js Frontend (React, TypeScript, Tailwind)       |
|  - Workspace UI (/), Diagnostics (/diagnostics), Auth (/login)    |
|  - Model Selector, Markdown/Code Viewer, Attachment Uploader      |
|  - fetch() + ReadableStream + AbortController (SSE & Stop Gen)    |
+---------------------------------+---------------------------------+
                                  | REST + SSE (HTTP-only Cookie / JWT)
                                  v
+-------------------------------------------------------------------+
|                 Python Flask Backend (REST + Boto3)               |
|  - Auth (Argon2id, JWT), Pydantic Validation, Flask-Limiter       |
|  - Bedrock Discovery Service & Model Adapter Registry             |
|  - Storage Validator, Document Extractors, Chunker & Retriever    |
|  - Prompt-Injection Guard & Usage Logger                          |
+----+----------------------------+----------------------------+----+
     |                            |                            |
     v                            v                            v
+-------------------+   +-------------------+   +-------------------+
| PostgreSQL 18 +   |   | Amazon S3         |   | Amazon Bedrock    |
| pgvector          |   | (Private Bucket)  |   | & Textract        |
| - users, models   |   | - Encrypted files |   | - Control Plane   |
| - projects, chats |   |   scoped by user  |   | - ConverseStream  |
| - document_chunks |   |   & conversation  |   | - InvokeModel     |
| - usage_logs      |   +-------------------+   | - Textract OCR    |
+-------------------+                           +-------------------+
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, Lucide Icons, `react-markdown`, `remark-gfm`, `rehype-highlight`, `highlight.js` |
| **Backend** | Python Flask 3, `flask-cors`, `Flask-Limiter`, `boto3`, Pydantic v2, `argon2-cffi`, `PyJWT` |
| **Document & RAG** | `pypdf`, `python-docx`, `openpyxl`, `Pillow`, `filetype`, `pgvector`, `psycopg[binary]` |
| **Database** | PostgreSQL 18 + `pgvector` extension (`vector(1024)` + HNSW index) |
| **Cloud (AWS)** | Amazon Bedrock, Amazon S3, AWS IAM, Amazon Textract (optional OCR) |

---

## Project Structure

```text
ai-platform/
├── backend/
│   ├── app/
│   │   ├── config/
│   │   │   └── settings.py                 # Environment configuration
│   │   ├── routes/
│   │   │   ├── attachments.py              # Upload, reindex, S3 download, delete
│   │   │   ├── auth.py                     # Register, login, logout, me, settings
│   │   │   ├── chat.py                     # SSE send, regenerate, edit & resend
│   │   │   ├── conversations.py            # Conversation CRUD, search, title gen
│   │   │   ├── health.py                   # DB, pgvector & Bedrock diagnostics
│   │   │   ├── models.py                   # Model list, AWS sync, enable/default
│   │   │   ├── projects.py                 # Workspace project CRUD
│   │   │   └── usage.py                    # Token & cost summaries/logs
│   │   ├── services/
│   │   │   ├── bedrock/
│   │   │   │   ├── adapters/               # base, converse, invoke, embedding, registry
│   │   │   │   ├── client.py               # Boto3 session & Phase 1 smoke test
│   │   │   │   └── discovery.py            # Catalog classification & DB sync
│   │   │   ├── rag/                        # extractors, ocr_service, chunker, indexer, retriever
│   │   │   ├── storage/                    # validators, s3_service
│   │   │   ├── usage/                      # tracker
│   │   │   └── chat_service.py             # Shared SSE streaming & RAG orchestration
│   │   ├── utils/
│   │   │   ├── auth.py                     # Argon2id, JWT, @require_auth
│   │   │   ├── db.py                       # Psycopg pool/helpers & health probe
│   │   │   ├── migrations.py               # SQL migration CLI runner
│   │   │   ├── rate_limit.py               # Flask-Limiter instance
│   │   │   └── security.py                 # Prompt-injection delimiters & filename sanitizer
│   │   └── __init__.py                     # Flask app factory
│   ├── tests/                              # Pytest unit & route test suite
│   ├── uploads/                            # Local scratch dir (.gitkeep only)
│   ├── pytest.ini
│   ├── requirements.txt
│   └── run.py                              # Flask dev server entrypoint
├── database/
│   └── schema/
│       ├── 001_init.sql                    # Extensions, schema_migrations, users
│       └── 002_workspace_schema.sql        # Core workspace, RAG vector & usage tables
├── docs/
│   ├── architecture/
│   │   └── overview.md
│   └── setup/
│       ├── iam-policy-example.json         # Least-privilege IAM template
│       └── phase1-setup.md
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── diagnostics/page.tsx        # System health & Bedrock test console
│   │   │   ├── login/page.tsx              # Sign in route
│   │   │   ├── register/page.tsx           # Registration route
│   │   │   ├── globals.css
│   │   │   ├── layout.tsx
│   │   │   └── page.tsx                    # Main AI Workspace
│   │   ├── components/                     # WorkspaceApp, Sidebar, ModelSelectorModal, etc.
│   │   ├── hooks/useTheme.ts
│   │   ├── services/api.ts                 # Typed REST + SSE client
│   │   └── types/workspace.ts
│   ├── .env.local.example
│   ├── package.json
│   └── tailwind.config.ts
├── .env.example
├── .gitignore
└── README.md
```

---

## Prerequisites

1. **Node.js** `18+` (verified on `v25.8.1`) and **npm**
2. **Python** `3.11+` (verified on `3.14.3`)
3. **PostgreSQL 18** with the **`pgvector`** extension installed
4. **AWS CLI v2** and an AWS IAM User/Role with Amazon Bedrock and S3 permissions (see [docs/setup/iam-policy-example.json](docs/setup/iam-policy-example.json))
   - Ensure your AWS account has active **Bedrock model runtime access** (payment/billing verification complete and any required Marketplace agreements accepted).
   - Create a private **Amazon S3 bucket** (Block Public Access enabled) for document and image uploads.

---

## Environment Configuration

### 1. Root `.env` (Backend Only)

Copy `.env.example` to `.env` in `d:\ai-platform` and configure your values:

```powershell
Copy-Item .env.example .env
```

Key variables in `.env.example`:

| Variable | Description | Default / Example |
|---|---|---|
| `APP_ENV` | Runtime environment (`development` \| `production`) | `development` |
| `AUTH_ENABLED` | Require user registration & login (`true` recommended) | `true` |
| `SECRET_KEY` | Long random secret used to sign JWT tokens | *(change this)* |
| `CORS_ORIGINS` | Allowed frontend origins | `http://localhost:3000` |
| `DATABASE_URL` | PostgreSQL DSN (update port if using `4444` or `5432`) | `postgresql://postgres:PASS@localhost:4444/ai_workspace` |
| `AWS_REGION` | Target Bedrock/S3 AWS region | `us-east-1` |
| `AWS_PROFILE` | Local AWS CLI named profile | `ai-workspace` |
| `BEDROCK_EMBEDDING_MODEL_ID` | Bedrock embedding model for RAG | `amazon.titan-embed-text-v2:0` |
| `EMBEDDING_DIMENSION` | Must match `document_chunks.embedding` dimension | `1024` |
| `S3_BUCKET_NAME` | Private S3 bucket for uploaded documents/images | *(required for uploads)* |
| `MAX_UPLOAD_MB` | Maximum single upload size in MB | `20` |
| `ENABLE_TEXTRACT` | Enable Textract OCR fallback for scanned PDFs/images | `false` |
| `PRICING_CATALOG_PATH` | Optional JSON file with per-1k token pricing | *(empty -> `Unavailable`)* |

> **Security Note:** Never put AWS credentials in `frontend/.env.local` or commit `.env` files or `*accessKeys*.csv` files to Git.

### 2. Frontend `frontend/.env.local`

```powershell
Copy-Item frontend\.env.local.example frontend\.env.local
```

Contains only the backend URL (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:5000`).

---

## Installation & Setup

### 1. Configure AWS CLI Profile

```powershell
aws configure --profile ai-workspace
aws sts get-caller-identity --profile ai-workspace
aws bedrock list-foundation-models --profile ai-workspace --region us-east-1 --query "modelSummaries[0:5].[providerName,modelId]" --output table
```

Attach a least-privilege policy based on [docs/setup/iam-policy-example.json](docs/setup/iam-policy-example.json) (replace `REPLACE_WITH_YOUR_BUCKET_NAME` with your S3 bucket name).

### 2. Install `pgvector` (if not already installed on Windows PostgreSQL 18)

In an **Administrator Command Prompt** (with Visual Studio C++ Build Tools installed):

```bat
call "C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
set "PGROOT=C:\Program Files\PostgreSQL\18"
cd /d %TEMP%
git clone --branch v0.8.0 https://github.com/pgvector/pgvector.git
cd pgvector
nmake /F Makefile.win
nmake /F Makefile.win install
```

### 3. Create Database & Apply Schemas

Replace `-p 4444` with `-p 5432` if your PostgreSQL server runs on the default port:

```powershell
psql -U postgres -p 4444 -c "CREATE DATABASE ai_workspace;"
psql -U postgres -p 4444 -v ON_ERROR_STOP=1 -d ai_workspace -f database\schema\001_init.sql
psql -U postgres -p 4444 -v ON_ERROR_STOP=1 -d ai_workspace -f database\schema\002_workspace_schema.sql
```

*(Alternatively, after installing backend dependencies and setting `DATABASE_URL` in `.env`, run `.\backend\.venv\Scripts\python.exe -m app.utils.migrations` from `backend/`.)*

### 4. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Frontend Setup

```powershell
cd frontend
npm install
```

---

## Running Locally

Open two terminals from `d:\ai-platform`:

**Terminal 1 — Flask Backend (`http://127.0.0.1:5000`):**
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python run.py
```

**Terminal 2 — Next.js Frontend (`http://localhost:3000`):**
```powershell
cd frontend
npm run dev
```

### Application Routes
- **`http://localhost:3000`** — Main AI Workspace (auth gate if `AUTH_ENABLED=true`, sidebar, model selector, chat, document uploads & RAG citations, settings, usage)
- **`http://localhost:3000/diagnostics`** — System Diagnostics (PostgreSQL, `pgvector`, migrations, AWS STS & live Bedrock Converse smoke test)
- **`http://localhost:3000/login`** & **`/register`** — Account sign-in and registration

---

## Database Schema

Defined in [database/schema/001_init.sql](database/schema/001_init.sql) and [database/schema/002_workspace_schema.sql](database/schema/002_workspace_schema.sql):

| Table | Purpose |
|---|---|
| `schema_migrations` | Tracks applied SQL schema versions |
| `users` | User accounts, Argon2id password hashes, default model, UI preferences |
| `models` | Cached Bedrock foundation models & inference profiles with capability flags |
| `projects` | User-scoped workspace folders and optional project system prompts |
| `conversations` | Persistent chat threads scoped by `user_id` and active model |
| `messages` | Turn-by-turn history, token usage, attachment IDs, RAG citations, edit/stop status |
| `attachments` | Uploaded file metadata, S3 bucket/key, SHA-256, extracted text & indexing status |
| `document_chunks` | Chunked document text with `vector(1024)` embeddings and HNSW cosine index |
| `usage_logs` | Per-request Bedrock operation, token counts, status, latency & optional USD cost |

---

## API Endpoints

| Group | Endpoints |
|---|---|
| **Health** | `GET /api/health`, `GET /api/health/models-preview`, `POST /api/health/bedrock-test` |
| **Auth** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `PATCH /api/auth/settings` |
| **Models** | `GET /api/models`, `POST /api/models/sync`, `PATCH /api/models/<model_id>` |
| **Projects** | `GET /api/projects`, `POST /api/projects`, `PATCH /api/projects/<id>`, `DELETE /api/projects/<id>` |
| **Conversations** | `GET /api/conversations`, `POST /api/conversations`, `GET /api/conversations/<id>`, `PATCH /api/conversations/<id>`, `DELETE /api/conversations/<id>`, `POST /api/conversations/<id>/title` |
| **Chat (SSE)** | `POST /api/conversations/<id>/messages`, `POST /api/conversations/<id>/messages/<msg_id>/regenerate`, `PATCH /api/conversations/<id>/messages/<msg_id>` |
| **Attachments & RAG** | `GET /api/conversations/<id>/attachments`, `POST /api/conversations/<id>/attachments`, `POST /api/attachments/<id>/reindex`, `GET /api/attachments/<id>/download`, `DELETE /api/attachments/<id>` |
| **Usage** | `GET /api/usage/summary`, `GET /api/usage/logs` |

---

## Testing & Verification

Run from the repository root (`d:\ai-platform`):

```powershell
# Backend unit tests
.\backend\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -v

# Frontend TypeScript check & production build
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

---

## Security & Cost Safeguards

- **Credentials Isolation:** AWS keys/profiles live solely on the Flask backend; `frontend/` never receives AWS secrets.
- **No Code Execution:** Uploaded source files are validated as UTF-8 text and inspected as data only.
- **Prompt Injection Defense:** Document excerpts are wrapped in `<document_context>` tags with system-level instructions treating them strictly as passive data.
- **Cost Control:** Avoids Provisioned Throughput models during on-demand chat, triggers Textract only when enabled as a scanned-document fallback, and never fabricates pricing where no pricing table is configured.

---

## Additional Documentation

- [docs/architecture/overview.md](docs/architecture/overview.md) — Component & pipeline architecture notes
- [docs/setup/phase1-setup.md](docs/setup/phase1-setup.md) — Windows PostgreSQL, `pgvector`, and AWS CLI setup steps
- [docs/setup/iam-policy-example.json](docs/setup/iam-policy-example.json) — Least-privilege IAM policy template
