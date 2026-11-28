# Phase 1 Setup & Verification Guide (Windows)

## 1. Environment Variables

From `d:\ai-platform`:

```powershell
Copy-Item .env.example .env
```

Edit `d:\ai-platform\.env` with:
- `DATABASE_URL` pointing to your `ai_workspace` PostgreSQL database
- `AWS_REGION` (e.g., `us-east-1` or `us-west-2`)
- `AWS_PROFILE=ai-workspace` (after configuring `aws configure --profile ai-workspace`)
- `SECRET_KEY` set to a random value

Never commit `.env` or `frontend/.env.local`. Never put AWS credentials in `frontend/`.

## 2. PostgreSQL 18 + pgvector Setup

Verify PostgreSQL is running (`Get-Service -Name "*postgres*"`), create the database, and apply `database/schema/001_init.sql`:

```powershell
psql -U postgres -c "CREATE DATABASE ai_workspace;"
psql -U postgres -d ai_workspace -f d:\ai-platform\database\schema\001_init.sql
```

If `CREATE EXTENSION IF NOT EXISTS vector;` fails because `pgvector` is not installed in `C:\Program Files\PostgreSQL\18`:
- Install/compile `pgvector` for PostgreSQL 18 on Windows (`vector.dll` in `lib/` and `vector.control` + `vector--*.sql` in `share/extension/`), **or**
- Run PostgreSQL 18 with `pgvector` via Docker (`pgvector/pgvector:pg18`).

## 3. AWS Credentials & Bedrock Verification

```powershell
aws configure --profile ai-workspace
aws sts get-caller-identity --profile ai-workspace
aws bedrock list-foundation-models --profile ai-workspace --region us-east-1 --query "modelSummaries[0:5].[providerName,modelId]" --output table
```

Attach the least-privilege policy from `docs/setup/iam-policy-example.json` to your IAM user or role.

## 4. Run Backend & Frontend

Terminal 1 (`d:\ai-platform\backend`):

```powershell
.\.venv\Scripts\Activate.ps1
python run.py
```

Terminal 2 (`d:\ai-platform\frontend`):

```powershell
npm run dev
```

Open `http://localhost:3000` to check `/api/health` diagnostics and run a real Amazon Bedrock test prompt.
